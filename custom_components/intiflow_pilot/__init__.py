"""IntiFlow Pilot integration setup."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import shutil
import uuid
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    PLATFORMS,
    SERVICE_APPLY_SCHEDULE_PRESET,
    SERVICE_SET_MANUAL_OVERRIDE,
    SERVICE_SET_SCHEDULE_SLOTS,
)
from .coordinator import IntiFlowCoordinator
from .models import SlotAction

_LOGGER = logging.getLogger(__name__)
CARD_REL_PATH = "intiflow-schedule-card/intiflow-schedule-card.js"
CARD_VERSION = "1.1.17"
CARD_URL = f"/local/{CARD_REL_PATH}?v={CARD_VERSION}"
CARD_BASE_URL = f"/local/{CARD_REL_PATH}"

SERVICE_MANUAL_SCHEMA = vol.Schema(
    {
        vol.Required("load_id"): cv.string,
        vol.Required("mode"): vol.In(["none", "on", "off"]),
        vol.Optional("duration_minutes", default=0): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=1440)
        ),
    }
)

SERVICE_SLOTS_SCHEMA = vol.Schema(
    {
        vol.Required("load_id"): cv.string,
        vol.Required("day"): vol.All(vol.Coerce(int), vol.Range(min=0, max=6)),
        vol.Required("start_slot"): vol.All(vol.Coerce(int), vol.Range(min=0, max=95)),
        vol.Required("end_slot"): vol.All(vol.Coerce(int), vol.Range(min=0, max=95)),
        vol.Required("action"): vol.In([a.value for a in SlotAction]),
    }
)

SERVICE_PRESET_SCHEMA = vol.Schema(
    {
        vol.Required("load_id"): cv.string,
        vol.Required("preset"): vol.In(["all_surplus", "offpeak_night_surplus_day", "all_blocked"]),
    }
)


async def _async_ensure_lovelace_resource(hass: HomeAssistant) -> None:
    """Copy Lovelace card JS to <config>/www and force /local/... ?v=1.1.9."""
    src_js = Path(__file__).resolve().parent.parent.parent / "www" / CARD_REL_PATH
    dst_js = Path(hass.config.path("www", CARD_REL_PATH))

    def _copy_card() -> None:
        if src_js.exists():
            dst_js.parent.mkdir(parents=True, exist_ok=True)
            if src_js.resolve() != dst_js.resolve():
                shutil.copy2(src_js, dst_js)

    await hass.async_add_executor_job(_copy_card)

    # 1. Try via Lovelace resources collection when in storage mode
    lovelace_data = hass.data.get("lovelace")
    resources = getattr(lovelace_data, "resources", None)
    updated_via_collection = False
    if resources is not None:
        try:
            if hasattr(resources, "async_load") and not getattr(resources, "loaded", False):
                await resources.async_load()
            if hasattr(resources, "async_items"):
                matching = [
                    item
                    for item in resources.async_items()
                    if str(item.get("url", "")).split("?")[0] == CARD_BASE_URL
                ]
                if matching and hasattr(resources, "async_update_item"):
                    first_id = matching[0].get("id")
                    if first_id is not None:
                        await resources.async_update_item(
                            first_id, {"res_type": "module", "url": CARD_URL}
                        )
                        updated_via_collection = True
                    # Remove any extra duplicate entries for the same card JS
                    if hasattr(resources, "async_delete_item"):
                        for extra in matching[1:]:
                            extra_id = extra.get("id")
                            if extra_id is not None:
                                await resources.async_delete_item(extra_id)
                elif not matching and hasattr(resources, "async_create_item"):
                    await resources.async_create_item({"res_type": "module", "url": CARD_URL})
                    updated_via_collection = True
        except Exception as err:
            _LOGGER.debug("Lovelace resources collection update skipped: %s", err)

    # 2. Ensure .storage/lovelace_resources is updated/overwritten with ?v=1.1.9
    storage_file = Path(hass.config.path(".storage", "lovelace_resources"))

    def _update_storage() -> None:
        if not storage_file.exists():
            return
        try:
            raw = json.loads(storage_file.read_text(encoding="utf-8"))
            items = raw.get("data", {}).get("items", [])
            kept = []
            replaced = False
            for it in items:
                url_base = str(it.get("url", "")).split("?")[0]
                if url_base == CARD_BASE_URL:
                    if not replaced:
                        it["url"] = CARD_URL
                        it["res_type"] = "module"
                        kept.append(it)
                        replaced = True
                else:
                    kept.append(it)
            if not replaced:
                kept.append(
                    {
                        "id": uuid.uuid4().hex,
                        "res_type": "module",
                        "url": CARD_URL,
                    }
                )
            raw.setdefault("data", {})["items"] = kept
            storage_file.write_text(
                json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as err:
            _LOGGER.debug("Could not update lovelace_resources storage file: %s", err)

    await hass.async_add_executor_job(_update_storage)
    if updated_via_collection and hasattr(resources, "async_load"):
        try:
            await resources.async_load()
        except Exception:
            pass


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up IntiFlow Pilot from a config entry."""
    coordinator = IntiFlowCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_register_services(hass)
    await _async_ensure_lovelace_resource(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _async_register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_OVERRIDE):
        return

    async def handle_manual_override(call: ServiceCall) -> None:
        load_id = call.data["load_id"]
        mode = call.data["mode"]
        duration = call.data.get("duration_minutes", 0)
        for coord in list(hass.data.get(DOMAIN, {}).values()):
            if coord.get_load(load_id):
                coord.set_manual_override(load_id, mode, duration)
                await coord.async_request_refresh()

    async def handle_set_slots(call: ServiceCall) -> None:
        load_id = call.data["load_id"]
        for coord in list(hass.data.get(DOMAIN, {}).values()):
            if coord.get_load(load_id):
                await coord.async_update_load_schedule(
                    load_id=load_id,
                    day=call.data["day"],
                    start_slot=call.data["start_slot"],
                    end_slot=call.data["end_slot"],
                    action=SlotAction(call.data["action"]),
                )

    async def handle_apply_preset(call: ServiceCall) -> None:
        load_id = call.data["load_id"]
        preset = call.data["preset"]
        for coord in list(hass.data.get(DOMAIN, {}).values()):
            if coord.get_load(load_id):
                for day in range(7):
                    if preset == "all_surplus":
                        await coord.async_update_load_schedule(
                            load_id, day, 0, 95, SlotAction.AUTO_SURPLUS
                        )
                    elif preset == "all_blocked":
                        await coord.async_update_load_schedule(
                            load_id, day, 0, 95, SlotAction.BLOCKED
                        )
                    elif preset == "offpeak_night_surplus_day":
                        await coord.async_update_load_schedule(
                            load_id, day, 0, 23, SlotAction.FORCE_ON
                        )
                        await coord.async_update_load_schedule(
                            load_id, day, 24, 87, SlotAction.AUTO_SURPLUS
                        )
                        await coord.async_update_load_schedule(
                            load_id, day, 88, 95, SlotAction.FORCE_ON
                        )

    hass.services.async_register(
        DOMAIN, SERVICE_SET_MANUAL_OVERRIDE, handle_manual_override, schema=SERVICE_MANUAL_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_SCHEDULE_SLOTS, handle_set_slots, schema=SERVICE_SLOTS_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_APPLY_SCHEDULE_PRESET, handle_apply_preset, schema=SERVICE_PRESET_SCHEMA
    )
