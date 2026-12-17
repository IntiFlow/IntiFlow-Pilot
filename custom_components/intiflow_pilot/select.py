"""Select platform for quick manual/auto mode control per load."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import IntiFlowCoordinator
from .models import LoadConfig, PilotMode


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up mode selector entities for each managed load."""
    coordinator: IntiFlowCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [IntiFlowLoadModeSelect(coordinator, entry, load) for load in coordinator.loads]
    )


class IntiFlowLoadModeSelect(
    CoordinatorEntity[IntiFlowCoordinator], SelectEntity
):
    """Allows switching a load between Auto, Manual ON, and Manual OFF."""

    _attr_has_entity_name = True
    _attr_translation_key = "load_pilot_mode"
    _attr_icon = "mdi:tune-variant"
    _attr_options = [PilotMode.AUTO.value, PilotMode.MANUAL_ON.value, PilotMode.MANUAL_OFF.value]

    def __init__(
        self,
        coordinator: IntiFlowCoordinator,
        entry: ConfigEntry,
        load: LoadConfig,
    ) -> None:
        super().__init__(coordinator)
        self._load = load
        self._attr_name = f"{load.name} — Mode de pilotage"
        self._attr_unique_id = f"{entry.entry_id}_{load.load_id}_mode"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="IntiFlow",
            model="IntiFlow Pilot",
        )

    @property
    def current_option(self) -> str:
        state = self.coordinator.runtime_states.get(self._load.load_id)
        if not state or state.manual_mode == "none":
            return PilotMode.AUTO.value
        if state.manual_mode == "on":
            return PilotMode.MANUAL_ON.value
        return PilotMode.MANUAL_OFF.value

    async def async_select_option(self, option: str) -> None:
        if option == PilotMode.MANUAL_ON.value:
            self.coordinator.set_manual_override(self._load.load_id, "on")
        elif option == PilotMode.MANUAL_OFF.value:
            self.coordinator.set_manual_override(self._load.load_id, "off")
        else:
            self.coordinator.set_manual_override(self._load.load_id, "none")
        await self.coordinator.async_request_refresh()
