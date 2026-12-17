"""Config and Options flow for IntiFlow Pilot."""

from __future__ import annotations

from typing import Any
import uuid
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ACTUATOR_ENTITIES,
    CONF_ACTUATOR_ENTITY,
    CONF_BATTERY_MIN_SOC,
    CONF_BATTERY_POWER_ENTITY,
    CONF_BATTERY_SHARE,
    CONF_BATTERY_SOC_ENTITY,
    CONF_BYPASS_LOWER_PRIORITY,
    CONF_GRID_POWER_ENTITIES,
    CONF_GRID_POWER_ENTITY,
    CONF_INVERT_GRID_SIGN,
    CONF_LOAD_ID,
    CONF_LOAD_NAME,
    CONF_LOADS,
    CONF_P_NOMINAL,
    CONF_P_START,
    CONF_P_STOP,
    CONF_POWER_ENTITIES,
    CONF_POWER_ENTITY,
    CONF_PRIORITY,
    CONF_PV_POWER_ENTITIES,
    CONF_PV_POWER_ENTITY,
    CONF_SAFETY_ENTITY,
    CONF_SCAN_INTERVAL,
    CONF_SMOOTHING_WINDOW_S,
    CONF_T_CONFIRM_OFF,
    CONF_T_CONFIRM_ON,
    CONF_T_MIN_OFF,
    CONF_T_MIN_ON,
    CONF_TARIFF_BLOCK_SURPLUS_ON_RED,
    CONF_TARIFF_ENTITY,
    CONF_TARIFF_FORCE_ON_HC,
    CONF_TARIFF_HC_VALUES,
    CONF_TARIFF_MODE,
    DEFAULT_BATTERY_MIN_SOC,
    DEFAULT_P_NOMINAL_W,
    DEFAULT_P_START_W,
    DEFAULT_P_STOP_W,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SMOOTHING_WINDOW_S,
    DEFAULT_T_CONFIRM_OFF_S,
    DEFAULT_T_CONFIRM_ON_S,
    DEFAULT_T_MIN_OFF_S,
    DEFAULT_T_MIN_ON_S,
    DEFAULT_TARIFF_HC_VALUES,
    DOMAIN,
    TARIFF_MODE_HP_HC,
    TARIFF_MODE_NONE,
    TARIFF_MODE_TEMPO,
)
from .models import LoadConfig, _normalize_entity_list, default_weekly_schedule, serialize_weekly_schedule


def _global_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    schema_dict: dict[Any, Any] = {}
    if CONF_NAME not in defaults:
        schema_dict[vol.Required(CONF_NAME, default="IntiFlow Pilot")] = TextSelector()

    grid_default = _normalize_entity_list(
        defaults.get(CONF_GRID_POWER_ENTITY), defaults.get(CONF_GRID_POWER_ENTITIES)
    )
    pv_default = _normalize_entity_list(
        defaults.get(CONF_PV_POWER_ENTITY), defaults.get(CONF_PV_POWER_ENTITIES)
    )

    schema_dict.update(
        {
            vol.Required(
                CONF_GRID_POWER_ENTITIES,
                default=grid_default or [],
            ): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="power", multiple=True)
            ),
            vol.Optional(
                CONF_INVERT_GRID_SIGN,
                default=defaults.get(CONF_INVERT_GRID_SIGN, False),
            ): BooleanSelector(),
            vol.Optional(
                CONF_PV_POWER_ENTITIES,
                default=pv_default or [],
            ): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="power", multiple=True)
            ),
            vol.Optional(
                CONF_BATTERY_POWER_ENTITY,
                description={"suggested_value": defaults.get(CONF_BATTERY_POWER_ENTITY)},
            ): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="power")
            ),
            vol.Optional(
                CONF_BATTERY_SOC_ENTITY,
                description={"suggested_value": defaults.get(CONF_BATTERY_SOC_ENTITY)},
            ): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="battery")
            ),
            vol.Optional(
                CONF_TARIFF_MODE,
                default=defaults.get(CONF_TARIFF_MODE, TARIFF_MODE_NONE),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        {"value": TARIFF_MODE_NONE, "label": "Aucun (standard)"},
                        {"value": TARIFF_MODE_HP_HC, "label": "Heures Pleines / Heures Creuses (HP/HC)"},
                        {"value": TARIFF_MODE_TEMPO, "label": "EDF Tempo (Bleu / Blanc / Rouge)"},
                    ],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                CONF_TARIFF_ENTITY,
                description={"suggested_value": defaults.get(CONF_TARIFF_ENTITY)},
            ): EntitySelector(
                EntitySelectorConfig(domain=["binary_sensor", "sensor", "input_select", "input_text"])
            ),
            vol.Optional(
                CONF_TARIFF_HC_VALUES,
                default=defaults.get(CONF_TARIFF_HC_VALUES, DEFAULT_TARIFF_HC_VALUES),
            ): TextSelector(),
            vol.Optional(
                CONF_TARIFF_BLOCK_SURPLUS_ON_RED,
                default=defaults.get(CONF_TARIFF_BLOCK_SURPLUS_ON_RED, True),
            ): BooleanSelector(),
            vol.Optional(
                CONF_TARIFF_FORCE_ON_HC,
                default=defaults.get(CONF_TARIFF_FORCE_ON_HC, False),
            ): BooleanSelector(),
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5, max=60, step=1, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_SMOOTHING_WINDOW_S,
                default=defaults.get(CONF_SMOOTHING_WINDOW_S, DEFAULT_SMOOTHING_WINDOW_S),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=300, step=5, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
        }
    )
    return vol.Schema(schema_dict)


def _load_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    act_default = _normalize_entity_list(
        defaults.get(CONF_ACTUATOR_ENTITY), defaults.get(CONF_ACTUATOR_ENTITIES)
    )
    pwr_default = _normalize_entity_list(
        defaults.get(CONF_POWER_ENTITY), defaults.get(CONF_POWER_ENTITIES)
    )

    return vol.Schema(
        {
            vol.Required(
                CONF_LOAD_NAME, default=defaults.get(CONF_LOAD_NAME, "")
            ): TextSelector(),
            vol.Required(
                CONF_ACTUATOR_ENTITIES,
                default=act_default or [],
            ): EntitySelector(
                EntitySelectorConfig(
                    domain=["switch", "input_boolean", "light"], multiple=True
                )
            ),
            vol.Optional(
                CONF_POWER_ENTITIES,
                default=pwr_default or [],
            ): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="power", multiple=True)
            ),
            vol.Optional(
                CONF_SAFETY_ENTITY,
                description={"suggested_value": defaults.get(CONF_SAFETY_ENTITY)},
            ): EntitySelector(
                EntitySelectorConfig(domain=["binary_sensor", "input_boolean"])
            ),
            vol.Required(
                CONF_PRIORITY, default=defaults.get(CONF_PRIORITY, 1)
            ): NumberSelector(
                NumberSelectorConfig(min=1, max=20, step=1, mode=NumberSelectorMode.BOX)
            ),
            vol.Required(
                CONF_P_START, default=defaults.get(CONF_P_START, DEFAULT_P_START_W)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=50, max=25000, step=50, unit_of_measurement="W", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_P_STOP, default=defaults.get(CONF_P_STOP, DEFAULT_P_STOP_W)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=-10000, max=10000, step=50, unit_of_measurement="W", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_P_NOMINAL, default=defaults.get(CONF_P_NOMINAL, DEFAULT_P_NOMINAL_W)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=50, max=25000, step=50, unit_of_measurement="W", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_T_CONFIRM_ON,
                default=defaults.get(CONF_T_CONFIRM_ON, DEFAULT_T_CONFIRM_ON_S),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=3600, step=10, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_T_CONFIRM_OFF,
                default=defaults.get(CONF_T_CONFIRM_OFF, DEFAULT_T_CONFIRM_OFF_S),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=3600, step=10, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_T_MIN_ON, default=defaults.get(CONF_T_MIN_ON, DEFAULT_T_MIN_ON_S)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=14400, step=60, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_T_MIN_OFF,
                default=defaults.get(CONF_T_MIN_OFF, DEFAULT_T_MIN_OFF_S),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=14400, step=60, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                CONF_BYPASS_LOWER_PRIORITY,
                default=defaults.get(CONF_BYPASS_LOWER_PRIORITY, False),
            ): BooleanSelector(),
            vol.Optional(
                CONF_BATTERY_SHARE,
                default=defaults.get(CONF_BATTERY_SHARE, False),
            ): BooleanSelector(),
            vol.Optional(
                CONF_BATTERY_MIN_SOC,
                default=defaults.get(CONF_BATTERY_MIN_SOC, DEFAULT_BATTERY_MIN_SOC),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=10, max=100, step=5, unit_of_measurement="%", mode=NumberSelectorMode.SLIDER
                )
            ),
        }
    )


class IntiFlowConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle initial setup flow for IntiFlow Pilot."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            grid_list = user_input.get(CONF_GRID_POWER_ENTITIES) or []
            if not grid_list:
                errors["base"] = "missing_grid_sensor"
            else:
                title = user_input.pop(CONF_NAME, "IntiFlow Pilot")
                data = {**user_input, CONF_LOADS: []}
                return self.async_create_entry(title=title, data=data)

        return self.async_show_form(
            step_id="user", data_schema=_global_schema(), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> IntiFlowOptionsFlow:
        return IntiFlowOptionsFlow(config_entry)


class IntiFlowOptionsFlow(OptionsFlow):
    """Handle options flow: global settings and managed loads CRUD."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry
        self._selected_load_id: str | None = None

    @property
    def _merged(self) -> dict[str, Any]:
        return {**self._entry.data, **self._entry.options}

    def _get_loads(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._merged.get(CONF_LOADS, [])]

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        menu_options = ["add_load", "global_settings"]
        if self._get_loads():
            menu_options.insert(1, "select_load")
        return self.async_show_menu(step_id="init", menu_options=menu_options)

    async def async_step_global_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            grid_list = user_input.get(CONF_GRID_POWER_ENTITIES) or []
            if not grid_list:
                errors["base"] = "missing_grid_sensor"
            else:
                new_options = {**self._entry.options, **user_input}
                return self.async_create_entry(title="", data=new_options)

        defaults = {**self._merged, CONF_NAME: self._entry.title}
        return self.async_show_form(
            step_id="global_settings", data_schema=_global_schema(defaults), errors=errors
        )

    async def async_step_add_load(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (user_input.get(CONF_ACTUATOR_ENTITIES) or []):
                errors["base"] = "missing_actuator"
            elif float(user_input[CONF_P_STOP]) >= float(user_input[CONF_P_START]):
                errors["base"] = "invalid_thresholds"
            else:
                loads = self._get_loads()
                new_load = {
                    CONF_LOAD_ID: uuid.uuid4().hex[:8],
                    **user_input,
                    "weekly_schedule": serialize_weekly_schedule(default_weekly_schedule()),
                }
                loads.append(new_load)
                new_options = {**self._entry.options, CONF_LOADS: loads}
                return self.async_create_entry(title="", data=new_options)

        return self.async_show_form(
            step_id="add_load", data_schema=_load_schema(), errors=errors
        )

    async def async_step_select_load(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        loads = self._get_loads()
        if not loads:
            return await self.async_step_init()

        if user_input is not None:
            self._selected_load_id = user_input[CONF_LOAD_ID]
            if user_input.get("action") == "delete":
                updated = [l for l in loads if l[CONF_LOAD_ID] != self._selected_load_id]
                new_options = {**self._entry.options, CONF_LOADS: updated}
                return self.async_create_entry(title="", data=new_options)
            return await self.async_step_edit_load()

        options = [
            {"value": l[CONF_LOAD_ID], "label": f"#{l.get(CONF_PRIORITY, 1)} — {l[CONF_LOAD_NAME]}"}
            for l in loads
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_LOAD_ID): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                ),
                vol.Required("action", default="edit"): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            {"value": "edit", "label": "Modifier l'équipement"},
                            {"value": "delete", "label": "Supprimer l'équipement"},
                        ],
                        mode=SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="select_load", data_schema=schema)

    async def async_step_edit_load(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        loads = self._get_loads()
        target = next((l for l in loads if l[CONF_LOAD_ID] == self._selected_load_id), None)
        if target is None:
            return await self.async_step_init()

        errors: dict[str, str] = {}
        if user_input is not None:
            if not (user_input.get(CONF_ACTUATOR_ENTITIES) or []):
                errors["base"] = "missing_actuator"
            elif float(user_input[CONF_P_STOP]) >= float(user_input[CONF_P_START]):
                errors["base"] = "invalid_thresholds"
            else:
                target.update(user_input)
                LoadConfig.from_dict(target)
                new_options = {**self._entry.options, CONF_LOADS: loads}
                return self.async_create_entry(title="", data=new_options)

        return self.async_show_form(
            step_id="edit_load", data_schema=_load_schema(target), errors=errors
        )
