import logging
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_MODE, DEFAULT_NAME, DEFAULT_RADIUS_KM, DISTRICTS, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Platform should not parallelize updates since coordinator handles all fetching
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
):
    try:
        coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    except KeyError:
        _LOGGER.error("Coordinator not available during binary_sensor setup")
        return
    async_add_entities([SMHIAlertBinarySensor(coordinator, entry)], True)


class SMHIAlertBinarySensor(CoordinatorEntity, BinarySensorEntity):
    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self.district = coordinator.district
        self.language = coordinator.language
        self._attr_name = self._derive_name()
        self._attr_device_class = "problem"
        self._attr_icon = "mdi:alert-circle"
        self._attr_unique_id = self._derive_unique_id()
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": self._attr_name,
            "manufacturer": "Nicxe",
            "entry_type": DeviceEntryType.SERVICE,
        }

    @property
    def is_on(self) -> bool | None:
        attributes: dict[str, Any] = self.coordinator.data.get("attributes", {})
        count = attributes.get("alerts_count")
        if count is None or (not count and attributes.get("data_quality") == "partial"):
            return None
        return count > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        src = self.coordinator.data.get("attributes", {})
        # Keep binary sensor attributes minimal; avoid heavy message payloads
        return {
            "warnings_count": src.get("warnings_count"),
            "messages_count": src.get("messages_count"),
            "alerts_count": src.get("alerts_count"),
            "highest_severity": src.get("highest_severity"),
            "source_kind": src.get("source_kind"),
            "data_quality": src.get("data_quality"),
            "last_checked": src.get("last_checked"),
            "last_received": src.get("last_received"),
            "last_update": src.get("last_update"),
            "attribution": src.get("attribution"),
        }

    def _derive_name(self) -> str:
        if getattr(self.coordinator, "mode", DEFAULT_MODE) == "coordinate":
            r = int(round(getattr(self.coordinator, "radius_km", DEFAULT_RADIUS_KM)))
            return f"{DEFAULT_NAME} active ({r} km)"
        else:
            return (
                f"{DEFAULT_NAME} active ({DISTRICTS.get(self.district, self.district)})"
            )

    def _derive_unique_id(self) -> str:
        # IMPORTANT: unique_id must be stable for the lifetime of the config entry.
        # Do NOT include user-configurable settings (district/coordinates/radius/language/geometry),
        # otherwise HA will create new entities when those settings change.
        return f"{self.entry.entry_id}_smhi_alert_active"
