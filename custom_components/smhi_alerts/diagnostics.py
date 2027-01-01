"""Allowlisted support data. Never copy raw settings, responses or errors."""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import DOMAIN


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Report source status without identifiers, names, URLs or location."""
    integration = await async_get_integration(hass, DOMAIN)
    coord = entry.runtime_data.warnings
    data = (coord.data or {}).get("attributes", {})
    checked = data.get("last_checked")
    when = dt_util.parse_datetime(checked) if isinstance(checked, str) else None
    quality = data.get("data_quality")
    result = {
        "version": integration.version,
        "filter_mode": coord.mode if coord.mode in ("coordinate", "district") else None,
        "available": coord.last_update_success,
        "data_quality": quality if quality in ("complete", "partial") else None,
        "checked_seconds_ago": max(0, int((dt_util.utcnow() - when).total_seconds()))
        if when and when.tzinfo
        else None,
        "error_class": type(coord.last_exception).__name__
        if coord.last_exception
        else None,
    }
    for field in ("warnings_count", "messages_count", "alerts_count"):
        value = data.get(field)
        result[field] = (
            value if isinstance(value, int) and not isinstance(value, bool) else None
        )
    return result
