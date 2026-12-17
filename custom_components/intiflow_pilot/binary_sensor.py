"""Binary sensor platform for IntiFlow Pilot."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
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
    """Set up binary sensors for managed loads."""
    coordinator: IntiFlowCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [IntiFlowLoadActiveBinarySensor(coordinator, entry, load) for load in coordinator.loads]
    )


class IntiFlowLoadActiveBinarySensor(
    CoordinatorEntity[IntiFlowCoordinator], BinarySensorEntity
):
    """Indicates whether the engine currently commands the load ON."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IntiFlowCoordinator,
        entry: ConfigEntry,
        load: LoadConfig,
    ) -> None:
        super().__init__(coordinator)
        self._load = load
        self._attr_name = f"{load.name} — Pilote actif"
        self._attr_unique_id = f"{entry.entry_id}_{load.load_id}_active"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="IntiFlow",
            model="IntiFlow Pilot",
        )

    @property
    def is_on(self) -> bool:
        state = self.coordinator.runtime_states.get(self._load.load_id)
        return state.is_on if state else False
