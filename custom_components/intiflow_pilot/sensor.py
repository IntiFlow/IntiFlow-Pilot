"""Sensor platform for IntiFlow Pilot."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import IntiFlowCoordinator
from .models import LoadConfig


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up IntiFlow Pilot sensors."""
    coordinator: IntiFlowCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        IntiFlowGlobalPowerSensor(
            coordinator,
            entry,
            key="smoothed_grid_power_w",
            name="Puissance réseau lissée",
            icon="mdi:transmission-tower",
        ),
        IntiFlowGlobalPowerSensor(
            coordinator,
            entry,
            key="virtual_surplus_w",
            name="Surplus solaire virtuel disponible",
            icon="mdi:solar-power-variant",
        ),
        IntiFlowGlobalPowerSensor(
            coordinator,
            entry,
            key="remaining_surplus_w",
            name="Surplus solaire résiduel",
            icon="mdi:flash-outline",
        ),
        IntiFlowTariffStatusSensor(coordinator, entry),
    ]

    for load in coordinator.loads:
        entities.append(IntiFlowLoadReasonSensor(coordinator, entry, load))
        entities.append(IntiFlowLoadAllocatedPowerSensor(coordinator, entry, load))

    async_add_entities(entities)


class IntiFlowGlobalPowerSensor(
    CoordinatorEntity[IntiFlowCoordinator], SensorEntity
):
    """Global power telemetry sensor exposed by the engine."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IntiFlowCoordinator,
        entry: ConfigEntry,
        key: str,
        name: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="IntiFlow",
            model="IntiFlow Pilot",
        )

    @property
    def native_value(self) -> float | None:
        if self.coordinator.data is None:
            return None
        return getattr(self.coordinator.data, self._key, None)


class IntiFlowTariffStatusSensor(
    CoordinatorEntity[IntiFlowCoordinator], SensorEntity
):
    """Exposes normalized HP/HC or EDF Tempo tariff status."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:currency-eur"

    def __init__(self, coordinator: IntiFlowCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_name = "État tarifaire actif"
        self._attr_unique_id = f"{entry.entry_id}_tariff_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="IntiFlow",
            model="IntiFlow Pilot",
        )

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.tariff_status


class IntiFlowLoadReasonSensor(
    CoordinatorEntity[IntiFlowCoordinator], SensorEntity
):
    """Diagnostic sensor showing the exact decision reason for a load."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_translation_key = "decision_reason"
    _attr_options = [
        "safety_or_unavailable",
        "manual_override",
        "tariff_red_blocked",
        "tariff_hc_force_on",
        "schedule_force_on",
        "schedule_blocked",
        "surplus_min_on_hold",
        "surplus_min_off_hold",
        "surplus_confirm_on_wait",
        "surplus_confirm_off_wait",
        "surplus_allocated",
        "surplus_insufficient",
    ]
    _attr_has_entity_name = True
    _attr_icon = "mdi:state-machine"

    def __init__(
        self,
        coordinator: IntiFlowCoordinator,
        entry: ConfigEntry,
        load: LoadConfig,
    ) -> None:
        super().__init__(coordinator)
        self._load = load
        self._attr_name = f"{load.name} — Décision"
        self._attr_unique_id = f"{entry.entry_id}_{load.load_id}_reason"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="IntiFlow",
            model="IntiFlow Pilot",
        )

    @property
    def native_value(self) -> str | None:
        state = self.coordinator.runtime_states.get(self._load.load_id)
        return state.last_reason.value if state else None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        state = self.coordinator.runtime_states.get(self._load.load_id)
        if not state:
            return {}
        from .models import serialize_weekly_schedule

        return {
            "load_id": self._load.load_id,
            "reason_code": state.last_reason.value,
            "priority": self._load.priority,
            "current_slot_action": state.current_slot_action.value,
            "weekly_schedule": serialize_weekly_schedule(self._load.weekly_schedule),
            "manual_mode": state.manual_mode,
            "manual_expires_at": state.manual_expires_at.isoformat()
            if state.manual_expires_at
            else None,
            "p_start_w": self._load.hysteresis.p_start_w,
            "p_stop_w": self._load.hysteresis.p_stop_w,
            "actuators": self._load.actuator_entity_ids,
            "power_sensors": self._load.power_entity_ids,
        }


class IntiFlowLoadAllocatedPowerSensor(
    CoordinatorEntity[IntiFlowCoordinator], SensorEntity
):
    """Sensor exposing the power currently allocated to a managed load."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_has_entity_name = True
    _attr_icon = "mdi:lightning-bolt"

    def __init__(
        self,
        coordinator: IntiFlowCoordinator,
        entry: ConfigEntry,
        load: LoadConfig,
    ) -> None:
        super().__init__(coordinator)
        self._load = load
        self._attr_name = f"{load.name} — Puissance allouée"
        self._attr_unique_id = f"{entry.entry_id}_{load.load_id}_allocated_power"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="IntiFlow",
            model="IntiFlow Pilot",
        )

    @property
    def native_value(self) -> float | None:
        state = self.coordinator.runtime_states.get(self._load.load_id)
        return state.allocated_power_w if state else 0.0
