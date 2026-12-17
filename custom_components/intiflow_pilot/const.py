"""Constants for IntiFlow Pilot."""

from __future__ import annotations

DOMAIN = "intiflow_pilot"
PLATFORMS = ["sensor", "binary_sensor", "switch", "select"]

# Global configuration keys
CONF_GRID_POWER_ENTITY = "grid_power_entity"
CONF_GRID_POWER_ENTITIES = "grid_power_entities"
CONF_INVERT_GRID_SIGN = "invert_grid_sign"
CONF_PV_POWER_ENTITY = "pv_power_entity"
CONF_PV_POWER_ENTITIES = "pv_power_entities"
CONF_BATTERY_POWER_ENTITY = "battery_power_entity"
CONF_BATTERY_SOC_ENTITY = "battery_soc_entity"
CONF_TARIFF_MODE = "tariff_mode"
CONF_TARIFF_ENTITY = "tariff_entity_id"
CONF_TARIFF_HC_VALUES = "tariff_hc_values"
CONF_TARIFF_BLOCK_SURPLUS_ON_RED = "tariff_block_surplus_on_red"
CONF_TARIFF_FORCE_ON_HC = "tariff_force_on_hc"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SMOOTHING_WINDOW_S = "smoothing_window_s"
CONF_LOADS = "loads"

# Load configuration keys
CONF_LOAD_ID = "load_id"
CONF_LOAD_NAME = "name"
CONF_ACTUATOR_ENTITY = "actuator_entity_id"
CONF_ACTUATOR_ENTITIES = "actuator_entity_ids"
CONF_POWER_ENTITY = "power_entity_id"
CONF_POWER_ENTITIES = "power_entity_ids"
CONF_SAFETY_ENTITY = "safety_binary_entity_id"
CONF_PRIORITY = "priority"
CONF_BYPASS_LOWER_PRIORITY = "allow_lower_priority_bypass"
CONF_BATTERY_SHARE = "allow_battery_discharge_share"
CONF_BATTERY_MIN_SOC = "battery_min_soc_pct"
CONF_P_START = "p_start_w"
CONF_P_STOP = "p_stop_w"
CONF_P_NOMINAL = "p_nominal_w"
CONF_T_CONFIRM_ON = "t_confirm_on_s"
CONF_T_CONFIRM_OFF = "t_confirm_off_s"
CONF_T_MIN_ON = "t_min_on_s"
CONF_T_MIN_OFF = "t_min_off_s"
CONF_WEEKLY_SCHEDULE = "weekly_schedule"

# Tariff modes
TARIFF_MODE_NONE = "none"
TARIFF_MODE_HP_HC = "hp_hc"
TARIFF_MODE_TEMPO = "tempo"

# Defaults
DEFAULT_SCAN_INTERVAL = 15
DEFAULT_SMOOTHING_WINDOW_S = 30
DEFAULT_BATTERY_MIN_SOC = 80.0
DEFAULT_P_START_W = 1500.0
DEFAULT_P_STOP_W = -200.0
DEFAULT_P_NOMINAL_W = 1500.0
DEFAULT_T_CONFIRM_ON_S = 120
DEFAULT_T_CONFIRM_OFF_S = 180
DEFAULT_T_MIN_ON_S = 900
DEFAULT_T_MIN_OFF_S = 600
DEFAULT_TARIFF_HC_VALUES = "hc,offpeak,creuses,bleu"

# Services
SERVICE_SET_MANUAL_OVERRIDE = "set_manual_override"
SERVICE_SET_SCHEDULE_SLOTS = "set_schedule_slots"
SERVICE_APPLY_SCHEDULE_PRESET = "apply_schedule_preset"
