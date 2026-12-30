"""Handle the old, position-based config entry metadata without renaming entities."""

from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import (
    CONF_DISTRICT,
    CONF_LANGUAGE,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_MODE,
    CONF_RADIUS_KM,
    DEFAULT_LANGUAGE,
    DEFAULT_RADIUS_KM,
    DISTRICTS,
)


def point_key(data: Mapping[str, Any]) -> tuple | None:
    """Compare configured filters locally with the original precision."""
    if data.get(CONF_MODE) != "coordinate":
        return None
    try:
        return (
            round(float(data[CONF_LATITUDE]), 4),
            round(float(data[CONF_LONGITUDE]), 4),
            float(data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)),
            data.get(CONF_LANGUAGE, DEFAULT_LANGUAGE),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def default_title(data: Mapping[str, Any]) -> str:
    """Give the entry an editable label unrelated to the selected coordinates."""
    if data.get(CONF_MODE) == "coordinate":
        return f"SMHI Alert ({data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)} km)"
    district = data.get(CONF_DISTRICT, "all")
    return f"SMHI Alert ({DISTRICTS.get(district, district)})"


def generated_title(entry: ConfigEntry) -> bool:
    """Replace only known defaults. A user-provided alias always wins."""
    for data in (entry.data, {**entry.data, **entry.options}):
        if entry.title == default_title(data):
            return True
        if key := point_key(data):
            if (
                entry.title
                == f"SMHI Alert ({key[0]},{key[1]} @ {data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)}km)"
            ):
                return True
    # In early entries data and options can describe different filters.
    if (uid := entry.unique_id) and uid.startswith("coord:"):
        parts = uid.split(":")
        return (
            len(parts) == 4 and entry.title == f"SMHI Alert ({parts[1]} @ {parts[2]}km)"
        )
    return False


@callback
def async_protect_metadata(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Only update integration-owned metadata. Keep registry and entry IDs."""
    updates = {}
    if (entry.unique_id or "").startswith("coord:"):
        updates["unique_id"] = uuid4().hex
    if " @ " in entry.title and generated_title(entry):
        updates["title"] = default_title({**entry.data, **entry.options})
    if updates:
        hass.config_entries.async_update_entry(entry, **updates)
