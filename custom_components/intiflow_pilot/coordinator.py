"""DataUpdateCoordinator for IntiFlow Pilot."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any, Literal

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ACTUATOR_ENTITIES,
    CONF_ACTUATOR_ENTITY,
    CONF_BATTERY_POWER_ENTITY,
    CONF_BATTERY_SOC_ENTITY,
    CONF_GRID_POWER_ENTITIES,
    CONF_GRID_POWER_ENTITY,
    CONF_INVERT_GRID_SIGN,
    CONF_LOADS,
    CONF_POWER_ENTITIES,
    CONF_POWER_ENTITY,
    CONF_PV_POWER_ENTITIES,
    CONF_PV_POWER_ENTITY,
    CONF_SCAN_INTERVAL,
    CONF_SMOOTHING_WINDOW_S,
    CONF_TARIFF_BLOCK_SURPLUS_ON_RED,
    CONF_TARIFF_ENTITY,
    CONF_TARIFF_FORCE_ON_HC,
    CONF_TARIFF_HC_VALUES,
    CONF_TARIFF_MODE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SMOOTHING_WINDOW_S,
    DEFAULT_TARIFF_HC_VALUES,
    DOMAIN,
    TARIFF_MODE_HP_HC,
    TARIFF_MODE_NONE,
    TARIFF_MODE_TEMPO,
)
from .engine import IntiFlowEngine
from .models import (
    EngineOutput,
    GridTelemetry,
    LoadConfig,
    LoadObservation,
    LoadRuntimeState,
    SlotAction,
    TariffStatus,
    _normalize_entity_list,
)

_LOGGER = logging.getLogger(__name__)


class IntiFlowCoordinator(DataUpdateCoordinator[EngineOutput]):
    """Coordinates telemetry reading, engine evaluation, and actuator switching."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        merged = {**entry.data, **entry.options}
        scan_interval = int(merged.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        smoothing_s = int(merged.get(CONF_SMOOTHING_WINDOW_S, DEFAULT_SMOOTHING_WINDOW_S))

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=scan_interval),
        )

        self.engine = IntiFlowEngine(smoothing_window_s=smoothing_s)
        self.loads: list[LoadConfig] = [
            LoadConfig.from_dict(item) for item in merged.get(CONF_LOADS, [])
        ]
        self.runtime_states: dict[str, LoadRuntimeState] = {
            load.load_id: LoadRuntimeState() for load in self.loads
        }

    @property
    def _config(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    def get_load(self, load_id: str) -> LoadConfig | None:
        """Retrieve a load configuration by its ID."""
        for load in self.loads:
            if load.load_id == load_id:
                return load
        return None

    def set_manual_override(
        self,
        load_id: str,
        mode: Literal["none", "on", "off"],
        duration_minutes: int | None = None,
    ) -> None:
        """Set or clear manual override on a managed load."""
        state = self.runtime_states.setdefault(load_id, LoadRuntimeState())
        state.manual_mode = mode
        if mode == "none" or not duration_minutes or duration_minutes <= 0:
            state.manual_expires_at = None
        else:
            state.manual_expires_at = dt_util.now() + timedelta(minutes=duration_minutes)

    def _read_float(self, entity_id: str | None) -> tuple[float | None, bool]:
        """Read numeric state from Home Assistant entity."""
        if not entity_id:
            return None, False
        st = self.hass.states.get(entity_id)
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
            return None, False
        try:
            return float(st.state), True
        except (ValueError, TypeError):
            return None, False

    def _sum_floats(self, entity_ids: list[str]) -> tuple[float | None, bool]:
        """Sum numeric values across single or multi-phase entities."""
        total = 0.0
        any_valid = False
        for eid in entity_ids:
            val, ok = self._read_float(eid)
            if ok and val is not None:
                total += val
                any_valid = True
        return (total if any_valid else None), any_valid

    def _read_bool(self, entity_id: str | None) -> tuple[bool, bool]:
        """Read boolean state from Home Assistant entity."""
        if not entity_id:
            return False, False
        st = self.hass.states.get(entity_id)
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
            return False, False
        return st.state == STATE_ON, True

    def _resolve_tariff_status(self, cfg: dict[str, Any]) -> TariffStatus:
        """Resolve normalized HP/HC or Tempo tariff status from HA state."""
        mode = cfg.get(CONF_TARIFF_MODE, TARIFF_MODE_NONE)
        entity_id = cfg.get(CONF_TARIFF_ENTITY)
        if mode == TARIFF_MODE_NONE or not entity_id:
            return TariffStatus.STANDARD

        st = self.hass.states.get(entity_id)
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
            return TariffStatus.STANDARD

        raw_val = str(st.state).strip().lower()
        hc_tokens = [
            token.strip().lower()
            for token in str(cfg.get(CONF_TARIFF_HC_VALUES, DEFAULT_TARIFF_HC_VALUES)).split(",")
            if token.strip()
        ]

        if mode == TARIFF_MODE_TEMPO:
            if "rouge" in raw_val or "red" in raw_val:
                return TariffStatus.TEMPO_RED
            if "blanc" in raw_val or "white" in raw_val:
                return TariffStatus.TEMPO_WHITE
            if "bleu" in raw_val or "blue" in raw_val:
                return TariffStatus.TEMPO_BLUE
            return TariffStatus.STANDARD

        # HP / HC mode (binary_sensor or text sensor)
        if raw_val == STATE_ON or any(tok in raw_val for tok in hc_tokens):
            return TariffStatus.OFF_PEAK
        return TariffStatus.STANDARD

    async def _async_update_data(self) -> EngineOutput:
        """Fetch sensor values, run decision engine, and apply actuator changes."""
        cfg = self._config
        now = dt_util.now()

        grid_entities = _normalize_entity_list(
            cfg.get(CONF_GRID_POWER_ENTITY), cfg.get(CONF_GRID_POWER_ENTITIES)
        )
        grid_w, grid_ok = self._sum_floats(grid_entities)
        if grid_w is None:
            grid_w = 0.0
        elif cfg.get(CONF_INVERT_GRID_SIGN, False):
            grid_w = -grid_w

        pv_entities = _normalize_entity_list(
            cfg.get(CONF_PV_POWER_ENTITY), cfg.get(CONF_PV_POWER_ENTITIES)
        )
        pv_w, _ = self._sum_floats(pv_entities)

        batt_w, _ = self._read_float(cfg.get(CONF_BATTERY_POWER_ENTITY))
        batt_soc, _ = self._read_float(cfg.get(CONF_BATTERY_SOC_ENTITY))
        tariff_status = self._resolve_tariff_status(cfg)

        telemetry = GridTelemetry(
            now=now,
            grid_power_w=grid_w,
            grid_available=grid_ok,
            pv_power_w=pv_w,
            battery_power_w=batt_w,
            battery_soc_pct=batt_soc,
            tariff_status=tariff_status,
            tariff_block_surplus_on_red=bool(
                cfg.get(CONF_TARIFF_BLOCK_SURPLUS_ON_RED, True)
            ),
            tariff_force_on_hc=bool(cfg.get(CONF_TARIFF_FORCE_ON_HC, False)),
        )

        observations: dict[str, LoadObservation] = {}
        for load in self.loads:
            act_states: list[bool] = []
            act_any_ok = False
            for act_eid in load.actuator_entity_ids:
                on_state, ok = self._read_bool(act_eid)
                if ok:
                    act_any_ok = True
                    act_states.append(on_state)

            act_on = any(act_states) if act_states else False
            meas_w, _ = self._sum_floats(load.power_entity_ids)
            safety_on, safety_ok = self._read_bool(load.safety_binary_entity_id)

            observations[load.load_id] = LoadObservation(
                actuator_is_on=act_on,
                actuator_available=act_any_ok,
                measured_power_w=meas_w,
                safety_tripped=safety_on if safety_ok else False,
            )

        output = self.engine.evaluate(
            telemetry=telemetry,
            loads=self.loads,
            observations=observations,
            states=self.runtime_states,
        )

        for load in self.loads:
            target_on = output.load_targets.get(load.load_id, False)
            obs = observations[load.load_id]
            if not obs.actuator_available:
                continue

            for act_eid in load.actuator_entity_ids:
                cur_on, ok = self._read_bool(act_eid)
                if ok and target_on != cur_on:
                    domain = act_eid.split(".", 1)[0]
                    service = SERVICE_TURN_ON if target_on else SERVICE_TURN_OFF
                    await self.hass.services.async_call(
                        domain,
                        service,
                        {ATTR_ENTITY_ID: act_eid},
                        blocking=False,
                    )

        return output

    async def async_update_load_schedule(
        self,
        load_id: str,
        day: int,
        start_slot: int,
        end_slot: int,
        action: SlotAction,
    ) -> None:
        """Persist updated 15-minute schedule slots in config entry options."""
        s_idx = max(0, min(95, int(start_slot)))
        e_idx = max(0, min(95, int(end_slot)))
        if s_idx > e_idx:
            s_idx, e_idx = e_idx, s_idx

        for load_obj in self.loads:
            if load_obj.load_id == load_id:
                day_slots = list(load_obj.weekly_schedule.get(day, [SlotAction.AUTO_SURPLUS] * 96))
                for idx in range(s_idx, e_idx + 1):
                    day_slots[idx] = action
                load_obj.weekly_schedule[day] = day_slots
                break

        loads_raw = [dict(item) for item in list(self._config.get(CONF_LOADS, []))]
        updated_loads: list[dict[str, Any]] = []
        for item in loads_raw:
            if item.get("load_id") == load_id:
                cfg_obj = LoadConfig.from_dict(item)
                day_slots = list(cfg_obj.weekly_schedule.get(day, [SlotAction.AUTO_SURPLUS] * 96))
                for idx in range(s_idx, e_idx + 1):
                    day_slots[idx] = action
                cfg_obj.weekly_schedule[day] = day_slots
                updated_loads.append(cfg_obj.to_dict())
            else:
                updated_loads.append(item)

        new_options = {**dict(self.entry.options), CONF_LOADS: updated_loads}
        self.hass.config_entries.async_update_entry(self.entry, options=new_options)
        await self.async_request_refresh()
