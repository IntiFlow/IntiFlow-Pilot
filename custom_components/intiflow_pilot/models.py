"""Data models for IntiFlow Pilot decision engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal


class PilotMode(StrEnum):
    """Operating mode of a managed load."""

    AUTO = "auto"
    MANUAL_ON = "manual_on"
    MANUAL_OFF = "manual_off"


class SlotAction(StrEnum):
    """Action assigned to a 15-minute schedule slot (96 slots/day)."""

    FORCE_ON = "force_on"
    AUTO_SURPLUS = "auto_surplus"
    BLOCKED = "blocked"


class TariffStatus(StrEnum):
    """Normalized tariff status evaluated from HP/HC or Tempo entities."""

    STANDARD = "standard"
    OFF_PEAK = "off_peak"
    TEMPO_BLUE = "tempo_blue"
    TEMPO_WHITE = "tempo_white"
    TEMPO_RED = "tempo_red"


class DecisionReason(StrEnum):
    """Explicit cause behind the current state of a load."""

    SAFETY_OR_UNAVAILABLE = "safety_or_unavailable"
    MANUAL_OVERRIDE = "manual_override"
    TARIFF_RED_BLOCKED = "tariff_red_blocked"
    TARIFF_HC_FORCE_ON = "tariff_hc_force_on"
    SCHEDULE_FORCE_ON = "schedule_force_on"
    SCHEDULE_BLOCKED = "schedule_blocked"
    SURPLUS_MIN_ON_HOLD = "surplus_min_on_hold"
    SURPLUS_MIN_OFF_HOLD = "surplus_min_off_hold"
    SURPLUS_CONFIRM_ON_WAIT = "surplus_confirm_on_wait"
    SURPLUS_CONFIRM_OFF_WAIT = "surplus_confirm_off_wait"
    SURPLUS_ALLOCATED = "surplus_allocated"
    SURPLUS_INSUFFICIENT = "surplus_insufficient"


def default_weekly_schedule(
    default_action: SlotAction = SlotAction.AUTO_SURPLUS,
) -> dict[int, list[SlotAction]]:
    """Build a 7x96 weekly grid filled with a default action."""
    return {day: [default_action] * 96 for day in range(7)}


def serialize_weekly_schedule(
    schedule: dict[int, list[SlotAction]],
) -> dict[str, list[str]]:
    """Serialize weekly schedule to JSON-safe dictionary."""
    return {
        str(day): [slot.value for slot in slots]
        for day, slots in sorted(schedule.items())
    }


def _normalize_entity_list(
    single_val: str | None, multi_val: list[str] | tuple[str, ...] | None
) -> list[str]:
    """Merge legacy single entity and multi-entity list without duplicates."""
    result: list[str] = []
    if multi_val:
        for item in multi_val:
            if item and item not in result:
                result.append(item)
    if single_val and single_val not in result:
        result.append(single_val)
    return result


@dataclass(slots=True)
class HysteresisConfig:
    """Power thresholds and anti-chattering timers."""

    p_start_w: float
    p_stop_w: float
    p_nominal_w: float
    t_confirm_on_s: int = 120
    t_confirm_off_s: int = 180
    t_min_on_s: int = 900
    t_min_off_s: int = 600


@dataclass(slots=True)
class LoadConfig:
    """Static configuration for a single managed load (single or multi-phase/actuator)."""

    load_id: str
    name: str
    actuator_entity_ids: list[str]
    power_entity_ids: list[str] = field(default_factory=list)
    safety_binary_entity_id: str | None = None
    priority: int = 1
    allow_lower_priority_bypass: bool = False
    allow_battery_discharge_share: bool = False
    battery_min_soc_pct: float = 80.0
    hysteresis: HysteresisConfig = field(
        default_factory=lambda: HysteresisConfig(
            p_start_w=1500.0,
            p_stop_w=-200.0,
            p_nominal_w=1500.0,
        )
    )
    weekly_schedule: dict[int, list[SlotAction]] = field(
        default_factory=default_weekly_schedule
    )

    @property
    def actuator_entity_id(self) -> str:
        """Primary actuator entity ID for backward compatibility."""
        return self.actuator_entity_ids[0] if self.actuator_entity_ids else ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LoadConfig:
        """Deserialize a load configuration dictionary."""
        raw_schedule = data.get("weekly_schedule")
        schedule = default_weekly_schedule()
        if isinstance(raw_schedule, dict):
            for day_key, slots in raw_schedule.items():
                day_idx = int(day_key)
                if 0 <= day_idx <= 6 and isinstance(slots, list) and len(slots) == 96:
                    schedule[day_idx] = [SlotAction(slot) for slot in slots]

        actuators = _normalize_entity_list(
            data.get("actuator_entity_id"), data.get("actuator_entity_ids")
        )
        powers = _normalize_entity_list(
            data.get("power_entity_id"), data.get("power_entity_ids")
        )

        return cls(
            load_id=data["load_id"],
            name=data["name"],
            actuator_entity_ids=actuators,
            power_entity_ids=powers,
            safety_binary_entity_id=data.get("safety_binary_entity_id") or None,
            priority=int(data.get("priority", 1)),
            allow_lower_priority_bypass=bool(
                data.get("allow_lower_priority_bypass", False)
            ),
            allow_battery_discharge_share=bool(
                data.get("allow_battery_discharge_share", False)
            ),
            battery_min_soc_pct=float(data.get("battery_min_soc_pct", 80.0)),
            hysteresis=HysteresisConfig(
                p_start_w=float(data.get("p_start_w", 1500.0)),
                p_stop_w=float(data.get("p_stop_w", -200.0)),
                p_nominal_w=float(data.get("p_nominal_w", 1500.0)),
                t_confirm_on_s=int(data.get("t_confirm_on_s", 120)),
                t_confirm_off_s=int(data.get("t_confirm_off_s", 180)),
                t_min_on_s=int(data.get("t_min_on_s", 900)),
                t_min_off_s=int(data.get("t_min_off_s", 600)),
            ),
            weekly_schedule=schedule,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize a load configuration dictionary."""
        return {
            "load_id": self.load_id,
            "name": self.name,
            "actuator_entity_id": self.actuator_entity_id,
            "actuator_entity_ids": list(self.actuator_entity_ids),
            "power_entity_id": self.power_entity_ids[0] if self.power_entity_ids else None,
            "power_entity_ids": list(self.power_entity_ids),
            "safety_binary_entity_id": self.safety_binary_entity_id,
            "priority": self.priority,
            "allow_lower_priority_bypass": self.allow_lower_priority_bypass,
            "allow_battery_discharge_share": self.allow_battery_discharge_share,
            "battery_min_soc_pct": self.battery_min_soc_pct,
            "p_start_w": self.hysteresis.p_start_w,
            "p_stop_w": self.hysteresis.p_stop_w,
            "p_nominal_w": self.hysteresis.p_nominal_w,
            "t_confirm_on_s": self.hysteresis.t_confirm_on_s,
            "t_confirm_off_s": self.hysteresis.t_confirm_off_s,
            "t_min_on_s": self.hysteresis.t_min_on_s,
            "t_min_off_s": self.hysteresis.t_min_off_s,
            "weekly_schedule": serialize_weekly_schedule(self.weekly_schedule),
        }


@dataclass(slots=True)
class GridTelemetry:
    """Normalized power and tariff telemetry at evaluation time (grid > 0 = import, < 0 = export)."""

    now: datetime
    grid_power_w: float
    grid_available: bool = True
    pv_power_w: float | None = None
    battery_power_w: float | None = None
    battery_soc_pct: float | None = None
    tariff_status: TariffStatus = TariffStatus.STANDARD
    tariff_block_surplus_on_red: bool = True
    tariff_force_on_hc: bool = False


@dataclass(slots=True)
class LoadObservation:
    """Current live state of a load read from Home Assistant."""

    actuator_is_on: bool
    actuator_available: bool = True
    measured_power_w: float | None = None
    safety_tripped: bool = False


@dataclass(slots=True)
class LoadRuntimeState:
    """Mutable state tracked across evaluation ticks."""

    is_on: bool = False
    last_state_change_at: datetime | None = None
    confirm_on_since: datetime | None = None
    confirm_off_since: datetime | None = None
    manual_mode: Literal["none", "on", "off"] = "none"
    manual_expires_at: datetime | None = None
    last_reason: DecisionReason = DecisionReason.SURPLUS_INSUFFICIENT
    allocated_power_w: float = 0.0
    current_slot_action: SlotAction = SlotAction.AUTO_SURPLUS


@dataclass(slots=True)
class EngineOutput:
    """Output snapshot produced at each engine evaluation."""

    smoothed_grid_power_w: float
    net_export_w: float
    reclaimed_load_power_w: float
    virtual_surplus_w: float
    remaining_surplus_w: float
    tariff_status: str
    load_targets: dict[str, bool]
