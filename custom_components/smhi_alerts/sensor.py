import asyncio
from datetime import UTC, datetime, timedelta
import logging
import random
from time import monotonic
from typing import Any
import unicodedata

from aiohttp import ClientError, ClientTimeout
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DISTRICT,
    CONF_EXCLUDE_SEA,
    CONF_EXCLUDED_MESSAGE_TYPES,
    CONF_EXPOSE_COORDINATES,
    CONF_INCLUDE_GEOMETRY,
    CONF_INCLUDE_MESSAGES,
    CONF_LANGUAGE,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_MESSAGE_TYPES,
    CONF_MODE,
    CONF_RADIUS_KM,
    DEFAULT_EXCLUDED_MESSAGE_TYPES,
    DEFAULT_INCLUDE_GEOMETRY,
    DEFAULT_INCLUDE_MESSAGES,
    DEFAULT_LANGUAGE,
    DEFAULT_MESSAGE_TYPES,
    DEFAULT_MODE,
    DEFAULT_NAME,
    DEFAULT_RADIUS_KM,
    DISTRICTS,
    DOMAIN,
    MARINE_AREA_IDS,
    MARINE_EVENT_CODES,
    MESSAGE_EVENT_DEFINITIONS,
    SCAN_INTERVAL,
    SEVERITY_ORDER,
    WARNINGS_URL,
)
from .fire_sensor import FIRE_RISK_SENSORS, SmhiFireRiskSensor
from .http_utils import async_read_json, retry_after_seconds
from .mesan_sensor import SmhiMesanPrecipitationSensor, SmhiMesanSnowChangeSensor
from .precipitation_sensor import (
    SmhiPrecipitationAmountSensor,
    SmhiPrecipitationProbabilitySensor,
)
from .snow_depth_sensor import SmhiSnowDepthSensor
from .thunder_sensor import SmhiThunderSensor
from .warning_payload import WarningPayload, parse_warnings
from .wind_sensor import SmhiWindGustSensor, SmhiWindMaxSensor
from .winter_sensor import (
    SmhiWinterPrecipitationSensor,
    SmhiWinterProbabilitySensor,
    SmhiWinterTemperatureSensor,
)

_LOGGER = logging.getLogger(__name__)

# Platform should not parallelize updates since coordinator handles all fetching
PARALLEL_UPDATES = 0

API_CACHE_REUSE_SECONDS = 60
MAX_WARNING_BYTES = 8 * 1024 * 1024


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
):
    """Set up the sensor platform."""
    setup_start = monotonic()
    _LOGGER.debug("Starting sensor setup")
    # Reuse coordinator created in __init__
    try:
        coordinator: SmhiAlertCoordinator = hass.data[DOMAIN][entry.entry_id][
            "coordinator"
        ]
    except KeyError:
        _LOGGER.error("Failed to fetch initial data: coordinator not initialized")
        return False

    sensor = SMHIAlertSensor(coordinator, entry)
    entities: list[SensorEntity] = [sensor]
    if fire_coordinator := entry.runtime_data.fire_risk:
        entities.extend(
            SmhiFireRiskSensor(fire_coordinator, entry, description)
            for description in FIRE_RISK_SENSORS
        )
    if thunder_coordinator := entry.runtime_data.thunder:
        entities.append(SmhiThunderSensor(thunder_coordinator, entry))
    if winter_coordinator := entry.runtime_data.winter:
        entities.extend(
            sensor_class(winter_coordinator, entry)
            for sensor_class in (
                SmhiWinterPrecipitationSensor,
                SmhiWinterProbabilitySensor,
                SmhiWinterTemperatureSensor,
            )
        )
    if snow_depth_coordinator := entry.runtime_data.snow_depth:
        entities.append(SmhiSnowDepthSensor(snow_depth_coordinator, entry))
    for optional, sensor_classes in (
        (entry.runtime_data.wind, (SmhiWindGustSensor, SmhiWindMaxSensor)),
        (
            entry.runtime_data.precipitation,
            (SmhiPrecipitationProbabilitySensor, SmhiPrecipitationAmountSensor),
        ),
        (
            entry.runtime_data.analysis,
            (SmhiMesanPrecipitationSensor, SmhiMesanSnowChangeSensor),
        ),
    ):
        if optional is not None:
            entities.extend(
                sensor_class(optional, entry) for sensor_class in sensor_classes
            )
    async_add_entities(entities)

    _LOGGER.debug(
        "Sensor setup done in %.3fs",
        monotonic() - setup_start,
    )
    return True


async def async_options_updated(hass: HomeAssistant, entry: ConfigEntry):
    """Handle options update."""
    _LOGGER.debug("Options updated, refreshing coordinator")
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    # Update coordinator configuration
    coordinator.mode = entry.options.get(
        CONF_MODE, entry.data.get(CONF_MODE, DEFAULT_MODE)
    )
    coordinator.district = entry.options.get(
        CONF_DISTRICT, entry.data.get(CONF_DISTRICT, "all")
    )
    coordinator.language = entry.options.get(
        CONF_LANGUAGE, entry.data.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
    )
    coordinator.include_messages = entry.options.get(
        CONF_INCLUDE_MESSAGES,
        entry.data.get(CONF_INCLUDE_MESSAGES, DEFAULT_INCLUDE_MESSAGES),
    )
    coordinator.include_geometry = entry.options.get(
        CONF_INCLUDE_GEOMETRY,
        entry.data.get(CONF_INCLUDE_GEOMETRY, DEFAULT_INCLUDE_GEOMETRY),
    )
    coordinator.expose_coordinates = (
        entry.options.get(
            CONF_EXPOSE_COORDINATES, entry.data.get(CONF_EXPOSE_COORDINATES, False)
        )
        is True
    )
    coordinator.set_message_types(
        entry.options.get(
            CONF_MESSAGE_TYPES,
            entry.data.get(CONF_MESSAGE_TYPES, DEFAULT_MESSAGE_TYPES),
        ),
        entry.options.get(
            CONF_EXCLUDED_MESSAGE_TYPES,
            entry.data.get(CONF_EXCLUDED_MESSAGE_TYPES, DEFAULT_EXCLUDED_MESSAGE_TYPES),
        ),
    )
    coordinator.exclude_sea = entry.options.get(
        CONF_EXCLUDE_SEA,
        entry.data.get(CONF_EXCLUDE_SEA, False),
    )
    coordinator.latitude = float(
        entry.options.get(
            CONF_LATITUDE, entry.data.get(CONF_LATITUDE, hass.config.latitude)
        )
    )
    coordinator.longitude = float(
        entry.options.get(
            CONF_LONGITUDE, entry.data.get(CONF_LONGITUDE, hass.config.longitude)
        )
    )
    coordinator.radius_km = float(
        entry.options.get(
            CONF_RADIUS_KM, entry.data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)
        )
    )
    await coordinator.async_request_refresh()


class SmhiWarningsApiClient:
    """Shared SMHI warnings API client and validated response cache."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.session = aiohttp_client.async_get_clientsession(hass)
        self.last_checked: str | None = None
        self.last_received: str | None = None
        self._retry_until = 0.0
        self._require_full_response = False
        self._etag: str | None = None
        self._last_modified: str | None = None
        self._raw_warnings_data: WarningPayload | None = None
        self._last_fetch_monotonic: float = 0.0
        self._lock = asyncio.Lock()

    def _headers(self, *, conditional: bool) -> dict[str, str]:
        headers: dict[str, str] = {
            "User-Agent": f"HomeAssistant/{HA_VERSION} (custom_components.smhi_alerts)",
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }
        if conditional and self._etag:
            headers["If-None-Match"] = self._etag
        if conditional and self._last_modified:
            headers["If-Modified-Since"] = self._last_modified
        return headers

    def _retry_after_seconds(self, value: str | None) -> float:
        return retry_after_seconds(
            value, datetime.now(UTC), SCAN_INTERVAL.total_seconds()
        )

    async def async_get_warnings(self) -> WarningPayload:
        """Share a validated feed, HTTP validators and upstream cooldown across entries."""
        async with self._lock:
            now = monotonic()
            if now < self._retry_until:
                raise UpdateFailed(
                    "Warning service retry pending", retry_after=self._retry_until - now
                )
            if (
                not self._require_full_response
                and self._raw_warnings_data is not None
                and now - self._last_fetch_monotonic < API_CACHE_REUSE_SECONDS
            ):
                return self._raw_warnings_data

            try:
                return await self._async_fetch()
            except (TimeoutError, ClientError, ValueError):
                # Prevent concurrent entries from repeating the same failed attempt.
                self._retry_until = monotonic() + API_CACHE_REUSE_SECONDS
                raise

    async def _async_fetch(self) -> WarningPayload:
        timeout = ClientTimeout(total=15)
        for conditional in (True, False):
            headers = self._headers(
                conditional=conditional and not self._require_full_response
            )
            async with self.session.get(
                WARNINGS_URL, headers=headers, timeout=timeout
            ) as response:
                _LOGGER.debug("Warning service returned HTTP %s", response.status)
                if response.status in (429, 503):
                    delay = self._retry_after_seconds(
                        response.headers.get("Retry-After")
                    )
                    self._retry_until = monotonic() + delay
                    raise UpdateFailed(
                        f"Warning service returned HTTP {response.status}",
                        retry_after=delay,
                    )
                if response.status == 304:
                    if self._raw_warnings_data is not None and (
                        "If-None-Match" in headers or "If-Modified-Since" in headers
                    ):
                        self._last_fetch_monotonic = monotonic()
                        self.last_checked = dt_util.utcnow().isoformat()
                        return self._raw_warnings_data
                    continue
                if response.status != 200:
                    self._retry_until = monotonic() + API_CACHE_REUSE_SECONDS
                    raise UpdateFailed(
                        f"Warning service returned HTTP {response.status}"
                    )

                # Preserve the last known good representation on bad or partial 200s.
                # A subsequent 304 must never turn incomplete data into an all-clear.
                self._require_full_response = True
                raw = await async_read_json(response, max_bytes=MAX_WARNING_BYTES)
                payload = await self.hass.async_add_executor_job(parse_warnings, raw)
                self.last_received = self.last_checked = dt_util.utcnow().isoformat()
                if payload.cacheable:
                    self._etag = response.headers.get("ETag")
                    self._last_modified = response.headers.get("Last-Modified")
                    self._raw_warnings_data = payload
                    self._last_fetch_monotonic = monotonic()
                    self._require_full_response = False
                return payload

        raise UpdateFailed("Warning service returned 304 without validated data")


class SMHIAlertSensor(CoordinatorEntity, SensorEntity):
    """Representation of the SMHI Alert sensor."""

    # Keep large payload attributes available in state for UI/automations,
    # but exclude them from recorder to avoid oversized attribute rows.
    _unrecorded_attributes = frozenset(
        {"messages", "notice", "filter_latitude", "filter_longitude"}
    )

    def __init__(self, coordinator: "SmhiAlertCoordinator", entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self.district = coordinator.district
        self.language = coordinator.language
        self._attr_name = self._derive_name()
        self._attr_icon = "mdi:alert"
        self._attr_unique_id = self._derive_unique_id()
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": self._attr_name,
            "manufacturer": "Nicxe",
            "entry_type": DeviceEntryType.SERVICE,
        }

    @property
    def native_value(self):
        return self.coordinator.data.get("state")

    @property
    def extra_state_attributes(self):
        attributes = self.coordinator.data.get("attributes", {})
        # A failed refresh can leave old data after the user withdrew consent.
        if (
            self.coordinator.mode != "coordinate"
            or not self.coordinator.expose_coordinates
        ):
            if "filter_latitude" in attributes or "filter_longitude" in attributes:
                return {
                    key: value
                    for key, value in attributes.items()
                    if key not in ("filter_latitude", "filter_longitude")
                }
        return attributes

    @property
    def name(self) -> str:
        return self._derive_name()

    def _derive_name(self) -> str:
        if getattr(self.coordinator, "mode", DEFAULT_MODE) == "coordinate":
            r = int(round(getattr(self.coordinator, "radius_km", DEFAULT_RADIUS_KM)))
            return f"{DEFAULT_NAME} ({r} km)"
        else:
            district = getattr(self.coordinator, "district", "all")
            return f"{DEFAULT_NAME} ({DISTRICTS.get(district, district)})"

    def _derive_unique_id(self) -> str:
        # IMPORTANT: unique_id must be stable for the lifetime of the config entry.
        # Do NOT include user-configurable settings (district/coordinates/radius/language/geometry),
        # otherwise HA will create new entities when those settings change.
        return f"{self.entry.entry_id}_smhi_alert_sensor"


class SmhiAlertCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from SMHI."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self.mode = entry.options.get(
            CONF_MODE, entry.data.get(CONF_MODE, DEFAULT_MODE)
        )
        self.district = entry.options.get(
            CONF_DISTRICT, entry.data.get(CONF_DISTRICT, "all")
        )
        self.language = entry.options.get(
            CONF_LANGUAGE, entry.data.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
        )
        self.include_messages = entry.options.get(
            CONF_INCLUDE_MESSAGES,
            entry.data.get(CONF_INCLUDE_MESSAGES, DEFAULT_INCLUDE_MESSAGES),
        )
        self.include_geometry = entry.options.get(
            CONF_INCLUDE_GEOMETRY,
            entry.data.get(CONF_INCLUDE_GEOMETRY, DEFAULT_INCLUDE_GEOMETRY),
        )
        self.expose_coordinates = (
            entry.options.get(
                CONF_EXPOSE_COORDINATES, entry.data.get(CONF_EXPOSE_COORDINATES, False)
            )
            is True
        )
        self.exclude_sea = entry.options.get(
            CONF_EXCLUDE_SEA,
            entry.data.get(CONF_EXCLUDE_SEA, False),
        )
        self.latitude = float(
            entry.options.get(
                CONF_LATITUDE, entry.data.get(CONF_LATITUDE, hass.config.latitude)
            )
        )
        self.longitude = float(
            entry.options.get(
                CONF_LONGITUDE, entry.data.get(CONF_LONGITUDE, hass.config.longitude)
            )
        )
        self.radius_km = float(
            entry.options.get(
                CONF_RADIUS_KM, entry.data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)
            )
        )
        domain_data = hass.data.setdefault(DOMAIN, {})
        api_client = domain_data.get("api_client")
        if not isinstance(api_client, SmhiWarningsApiClient):
            api_client = SmhiWarningsApiClient(hass)
            domain_data["api_client"] = api_client
        self.api_client = api_client
        self.message_types: list[str] = []
        self._allowed_message_tokens: set[str] = set()
        self.set_message_types(
            entry.options.get(
                CONF_MESSAGE_TYPES,
                entry.data.get(CONF_MESSAGE_TYPES, DEFAULT_MESSAGE_TYPES),
            ),
            entry.options.get(
                CONF_EXCLUDED_MESSAGE_TYPES,
                entry.data.get(
                    CONF_EXCLUDED_MESSAGE_TYPES, DEFAULT_EXCLUDED_MESSAGE_TYPES
                ),
            ),
        )
        self._last_success: str | None = None
        self._failure_count: int = 0
        self._base_interval = SCAN_INTERVAL

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DEFAULT_NAME} ({DISTRICTS.get(self.district, self.district)})",
            update_interval=SCAN_INTERVAL,
            config_entry=entry,
        )

    def set_message_types(
        self,
        values: list[str] | None,
        legacy_excluded: list[str] | None = None,
    ) -> None:
        """Update allowed message categories."""
        allowed = self._normalize_message_types(values, legacy_excluded)
        self.message_types = allowed
        self._rebuild_allowed_message_tokens()

    def _normalize_message_types(
        self,
        values: list[str] | None,
        legacy_excluded: list[str] | None,
    ) -> list[str]:
        if isinstance(values, list) and values:
            selected = [v for v in values if v in MESSAGE_EVENT_DEFINITIONS]
        else:
            selected = []
        if not selected and legacy_excluded:
            selected = [
                code
                for code in DEFAULT_MESSAGE_TYPES
                if code not in set(legacy_excluded)
            ]
        if not selected:
            selected = list(DEFAULT_MESSAGE_TYPES)
        # Preserve order defined in DEFAULT_MESSAGE_TYPES
        order = {code: idx for idx, code in enumerate(DEFAULT_MESSAGE_TYPES)}
        return sorted(set(selected), key=lambda code: order.get(code, 0))

    def _normalize_message_token(self, value: str | None) -> str:
        if not isinstance(value, str):
            return ""
        decomposed = unicodedata.normalize("NFKD", value)
        stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
        return "".join(ch for ch in stripped.upper() if ch.isalnum())

    def _rebuild_allowed_message_tokens(self) -> None:
        tokens: set[str] = set()
        for code in self.message_types or []:
            definition = MESSAGE_EVENT_DEFINITIONS.get(code)
            if not definition:
                continue
            for candidate in [definition["value"], *definition.get("aliases", [])]:
                token = self._normalize_message_token(candidate)
                if token:
                    tokens.add(token)
        self._allowed_message_tokens = tokens

    def _should_include_message(
        self,
        event_obj: dict[str, Any],
        event_description_obj: dict[str, Any] | None = None,
    ) -> bool:
        if not self._allowed_message_tokens:
            return False
        candidates: list[str] = []
        for source in (event_obj, event_description_obj or {}):
            code = source.get("code")
            if isinstance(code, str):
                candidates.append(code)
            for key in ("sv", "en"):
                value = source.get(key)
                if isinstance(value, str):
                    candidates.append(value)
        mho_code = (event_obj.get("mhoClassification") or {}).get("code")
        if isinstance(mho_code, str):
            candidates.append(mho_code)
        for candidate in candidates:
            if self._normalize_message_token(candidate) in self._allowed_message_tokens:
                return True
        return False

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from SMHI with conditional requests and build derived metrics."""
        try:
            payload = await self.api_client.async_get_warnings()
            checked, received = (
                self.api_client.last_checked,
                self.api_client.last_received,
            )
            if self.mode == "coordinate":
                # Large GeoJSON polygons can involve many thousands of edges.
                messages, notice, derived = await self.hass.async_add_executor_job(
                    self._process_data, payload
                )
            else:
                messages, notice, derived = self._process_data(payload)
        except (TimeoutError, ClientError) as err:
            self._failure_count += 1
            self._apply_backoff()
            raise UpdateFailed(
                f"Warning service communication error ({type(err).__name__})"
            ) from None
        except ValueError:
            self._failure_count += 1
            self._apply_backoff()
            raise UpdateFailed("Invalid or oversized warning response") from None

        self._failure_count = 0
        self.update_interval = self._base_interval
        updated = dt_util.utcnow()
        self._last_success = updated.isoformat()
        attributes = {
            **derived,
            "messages": messages,
            "notice": notice,
            "attribution": "Data from SMHI",
            "source_kind": "issued_warnings",
            "last_checked": checked,
            "last_received": received,
            "last_update": self._last_success,
            "last_update_local": dt_util.as_local(updated).isoformat(),
            "data_source_url": WARNINGS_URL,
            "filter_mode": self.mode,
            "filter_radius_km": self.radius_km,
            "filter_exclude_sea": self.exclude_sea,
            "filter_include_geometry": self.include_geometry,
            "filter_message_types": list(self.message_types or DEFAULT_MESSAGE_TYPES),
        }
        if self.mode == "coordinate" and self.expose_coordinates:
            attributes.update(
                filter_latitude=self.latitude, filter_longitude=self.longitude
            )
        state = None
        if derived["alerts_count"]:
            state = "Alert" if self.language == "en" else "Varning"
        elif derived["data_quality"] == "complete":
            state = "No Alerts" if self.language == "en" else "Inga varningar"
        return {"state": state, "attributes": attributes}

    def _apply_backoff(self) -> None:
        # Cap backoff to 60 minutes
        factor = min(self._failure_count, 5)
        seconds = self._base_interval.total_seconds() * (2**factor)
        max_seconds = 60 * 60
        capped_seconds = min(seconds, max_seconds)
        # Add a little jitter so multiple instances don't retry in lock-step.
        jitter = random.uniform(0, min(5.0, capped_seconds * 0.05))
        new_interval = timedelta(seconds=capped_seconds + jitter)
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug(
                "Backoff update_interval: base=%s failure_count=%s seconds=%.3f jitter=%.3f -> %s",
                self._base_interval,
                self._failure_count,
                capped_seconds,
                jitter,
                new_interval,
            )
        self.update_interval = new_interval

    def _localized(self, label: dict) -> str | None:
        return label.get(self.language) or label.get("en") or label.get("sv")

    def _descriptions(self, record: dict) -> tuple[list[dict[str, Any]], str]:
        items = []
        lines = []
        for desc in record["descriptions"]:
            title_obj, text_obj = desc["title"], desc["text"]
            title = self._localized(title_obj) or ""
            text = self._localized(text_obj) or ""
            if title or text:
                lines.append(": ".join(part for part in (title, text) if part))
            items.append(
                {
                    "code": title_obj.get("code"),
                    "title": title,
                    "text": text,
                    "title_sv": title_obj.get("sv"),
                    "title_en": title_obj.get("en"),
                    "text_sv": text_obj.get("sv"),
                    "text_en": text_obj.get("en"),
                }
            )
        return items, "\n".join(lines)

    def _process_data(
        self, data: WarningPayload | list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
        """Compute confirmed positives and only report zero for a complete match."""
        payload = data if isinstance(data, WarningPayload) else parse_warnings(data)
        complete = payload.complete
        if self.mode == "coordinate":
            complete &= payload.geometry_complete
            if self.exclude_sea:
                complete &= payload.districts_complete
        else:
            complete &= payload.districts_complete
        messages: list[dict[str, Any]] = []
        highest_severity = "NONE"
        warnings_count = messages_count = 0

        for alert in payload.alerts:
            alert_items, alert_details = self._descriptions(alert)
            alert_area_name = self._localized(alert["areaName"])
            event_obj = alert.get("event", {}) or {}
            event = self._localized(event_obj) or ""
            event_code = str(event_obj.get("code", "")).upper()
            mho_obj = event_obj.get("mhoClassification", {}) or {}
            mho_class = mho_obj.get("code")
            mho_class = str(mho_class).upper() if mho_class else None
            warning_areas = alert.get("warningAreas", [])
            for area in warning_areas:
                valid_areas: list[str] = []
                area_name_obj = area.get("areaName", {}) or {}
                affected_area_items: list[dict[str, Any]] = []
                affected_areas = area.get("affectedAreas", []) or []
                for affected_area in affected_areas:
                    area_id = str(affected_area.get("id"))
                    area_name = self._localized(affected_area) or DISTRICTS.get(
                        area_id, area_id
                    )
                    affected_area_items.append(
                        {
                            "id": area_id,
                            "name": area_name,
                            "sv": affected_area.get("sv"),
                            "en": affected_area.get("en"),
                        }
                    )

                if getattr(self, "mode", DEFAULT_MODE) == "coordinate":
                    if self.exclude_sea and self._is_marine_area(
                        area, event_code, mho_class
                    ):
                        continue
                    if self._area_matches_coordinate_filter(area):
                        valid_areas.append(
                            self._localized(area_name_obj)
                            or ("Area" if self.language == "en" else "Område")
                        )
                    else:
                        continue
                else:
                    for affected_area in affected_area_items:
                        area_id = affected_area["id"]
                        area_name = affected_area["name"]
                        if self.exclude_sea and (
                            area_id in MARINE_AREA_IDS
                            or event_code in MARINE_EVENT_CODES
                            or mho_class == "OCE"
                            or event_code.endswith("_SEA")
                        ):
                            continue
                        if area_id == self.district or self.district == "all":
                            if area_name:
                                valid_areas.append(area_name)
                    if not valid_areas:
                        continue

                severity_info = area.get("warningLevel", {})
                code = str(severity_info.get("code", "")).upper()
                severity = (
                    severity_info.get(self.language)
                    or code.title()
                    or ("Unknown" if self.language == "en" else "Okänt")
                )
                event_description_obj = area.get("eventDescription", {}) or {}

                if code == "MESSAGE":
                    if not self.include_messages:
                        continue
                    if not self._should_include_message(
                        event_obj, event_description_obj
                    ):
                        if event_code not in MESSAGE_EVENT_DEFINITIONS:
                            complete = False
                        continue
                    messages_count += 1
                elif code in ("YELLOW", "ORANGE", "RED"):
                    warnings_count += 1

                if SEVERITY_ORDER.index(
                    code if code in SEVERITY_ORDER else "NONE"
                ) > SEVERITY_ORDER.index(highest_severity):
                    highest_severity = code

                descr = self._localized(event_description_obj) or ""
                start_time = area.get("approximateStart", "")
                raw_end_time = area.get("approximateEnd")
                end_time = raw_end_time or (
                    "Unknown" if self.language == "en" else "Okänt"
                )
                published = area.get("published", "")
                created = area.get("created")

                # Local time conversions
                def to_local_iso(value: Any) -> Any:
                    if not isinstance(value, str):
                        return None
                    try:
                        dt_utc = dt_util.parse_datetime(value)
                        if dt_utc is None:
                            return None
                        return dt_util.as_local(dt_utc).isoformat()
                    except (OverflowError, OSError, ValueError):
                        return None

                start_local = to_local_iso(start_time)
                end_local = to_local_iso(raw_end_time)
                published_local = to_local_iso(published)
                created_local = to_local_iso(created)

                description_items, details = self._descriptions(area)
                localized_area_name = self._localized(area_name_obj)

                msg = {
                    "alert_id": alert.get("id"),
                    "warning_area_id": area.get("id"),
                    "event": event,
                    "event_code": event_code or None,
                    "event_sv": event_obj.get("sv"),
                    "event_en": event_obj.get("en"),
                    "mho_code": mho_class,
                    "mho_sv": mho_obj.get("sv"),
                    "mho_en": mho_obj.get("en"),
                    "start": start_time,
                    "start_raw": start_time,
                    "start_local": start_local,
                    "end": end_time,
                    "end_raw": raw_end_time,
                    "end_local": end_local,
                    "end_is_open_ended": area["end_is_open_ended"],
                    "published": published,
                    "published_raw": published,
                    "published_local": published_local,
                    "created": created,
                    "created_local": created_local,
                    "code": code,
                    "severity": severity,
                    "level": severity,
                    "descr": descr,
                    "event_description_code": event_description_obj.get("code"),
                    "event_description_sv": event_description_obj.get("sv"),
                    "event_description_en": event_description_obj.get("en"),
                    "alert_description_items": alert_items,
                    "alert_details": alert_details,
                    "alert_area_name": alert_area_name,
                    "alert_area_name_sv": alert["areaName"].get("sv"),
                    "alert_area_name_en": alert["areaName"].get("en"),
                    "details": details,
                    "description_items": description_items,
                    "area": ", ".join(valid_areas),
                    "area_name": localized_area_name,
                    "area_name_sv": area_name_obj.get("sv"),
                    "area_name_en": area_name_obj.get("en"),
                    "affected_areas": affected_area_items,
                    "normal_probability": alert.get("normalProbability"),
                    "warning_area_normal_probability": area.get("normalProbability"),
                    "push_notice": area.get("pushNotice"),
                    "event_color": self._get_event_color(code),
                }
                # Optional: include geometry (GeoJSON) for the warning area so UI cards can render a map.
                # This can be large, so it's opt-in via config/options.
                if getattr(self, "include_geometry", False):
                    geom = area.get("area")
                    if geom:
                        msg["geometry"] = geom

                messages.append(msg)

        # Positive counts remain usable as lower bounds. Null and unknown avoid
        # turning incomplete coverage into an apparent all-clear for automations.
        alerts_count = warnings_count + messages_count
        derived = {
            "warnings_count": warnings_count if complete or warnings_count else None,
            "messages_count": messages_count
            if complete or messages_count or not self.include_messages
            else None,
            "alerts_count": alerts_count if complete or alerts_count else None,
            "highest_severity": highest_severity if complete or alerts_count else None,
            "data_quality": "complete" if complete else "partial",
        }

        # Sort messages by severity (most severe first): RED > ORANGE > YELLOW > MESSAGE
        def _rank(code: str) -> int:
            return SEVERITY_ORDER.index(code if code in SEVERITY_ORDER else "NONE")

        def _time_key(msg: dict[str, Any]) -> float:
            value = msg.get("start_raw") or msg.get("published_raw")
            try:
                parsed = (
                    dt_util.parse_datetime(value) if isinstance(value, str) else None
                )
                return parsed.timestamp() if parsed else 0.0
            except (OverflowError, OSError, ValueError):
                return 0.0

        messages_sorted = sorted(
            messages,
            key=lambda m: (_rank(m.get("code", "NONE")), -_time_key(m)),
            reverse=True,
        )
        # Rebuild notice to reflect sorted order
        notice_sorted = "".join(self._format_notice(m) for m in messages_sorted)
        return messages_sorted, notice_sorted, derived

    # --- Geometry helpers for coordinate filtering ---
    def _area_matches_coordinate_filter(self, area: dict[str, Any]) -> bool:
        geometry_container = area.get("area")
        if not geometry_container:
            return False

        center_lon = float(getattr(self, "longitude", 0.0))
        center_lat = float(getattr(self, "latitude", 0.0))
        radius_m = float(getattr(self, "radius_km", DEFAULT_RADIUS_KM)) * 1000.0

        def feature_matches(feature: dict[str, Any]) -> bool:
            geom = feature.get("geometry", feature)  # feature or raw geometry
            if not isinstance(geom, dict):
                return False
            gtype = geom.get("type")
            coords = geom.get("coordinates")
            if not gtype or coords is None:
                return False
            if gtype == "Polygon":
                return self._polygon_within_radius(
                    center_lon, center_lat, radius_m, coords
                )
            if gtype == "LineString":
                return self._linestring_within_radius(
                    center_lon, center_lat, radius_m, coords
                )
            if gtype == "MultiPolygon":
                for poly in coords or []:
                    if self._polygon_within_radius(
                        center_lon, center_lat, radius_m, poly
                    ):
                        return True
                return False
            if gtype == "MultiLineString":
                for line in coords or []:
                    if self._linestring_within_radius(
                        center_lon, center_lat, radius_m, line
                    ):
                        return True
                return False
            return False

        gtype = geometry_container.get("type")
        if gtype == "FeatureCollection":
            for feat in geometry_container.get("features", []) or []:
                if feature_matches(feat):
                    return True
            return False
        if gtype == "Feature":
            return feature_matches(geometry_container)
        # Some payloads embed raw geometry directly
        return feature_matches(geometry_container)

    def _is_marine_area(
        self, area: dict[str, Any], event_code: str, mho_class: str | None
    ) -> bool:
        # Marine by event classification
        if event_code in MARINE_EVENT_CODES or (
            event_code and event_code.endswith("_SEA")
        ):
            return True
        if mho_class == "OCE":
            return True
        # Marine by affectedAreas IDs
        for affected in area.get("affectedAreas", []) or []:
            if str(affected.get("id")) in MARINE_AREA_IDS:
                return True
        return False

    def _project(
        self, lon: float, lat: float, lon0: float, lat0: float
    ) -> tuple[float, float]:
        # Equirectangular projection around (lon0, lat0) in meters
        from math import cos, radians

        R = 6371000.0
        lat_r = radians(lat)
        lon_r = radians(lon)
        lat0_r = radians(lat0)
        lon0_r = radians(lon0)
        x = (lon_r - lon0_r) * cos(lat0_r) * R
        y = (lat_r - lat0_r) * R
        return x, y

    @staticmethod
    def _inside_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
        """Ray casting. The local projection preserves inside/outside."""
        inside = False
        x1, y1 = ring[-1]
        for x2, y2 in ring:
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (
                y2 - y1
            ) + x1:
                inside = not inside
            x1, y1 = x2, y2
        return inside

    def _distance_point_to_segment(
        self, px: float, py: float, ax: float, ay: float, bx: float, by: float
    ) -> float:
        # Return min distance from point P to segment AB in meters
        from math import hypot

        abx = bx - ax
        aby = by - ay
        apx = px - ax
        apy = py - ay
        denom = abx * abx + aby * aby
        if denom <= 0:
            return hypot(px - ax, py - ay)
        t = max(0.0, min(1.0, (apx * abx + apy * aby) / denom))
        cx = ax + t * abx
        cy = ay + t * aby
        return hypot(px - cx, py - cy)

    def _polygon_within_radius(
        self,
        center_lon: float,
        center_lat: float,
        radius_m: float,
        poly_coords: list[list[list[float]]],
    ) -> bool:
        if not poly_coords:
            return False
        if self._inside_ring(center_lon, center_lat, poly_coords[0]) and not any(
            self._inside_ring(center_lon, center_lat, hole) for hole in poly_coords[1:]
        ):
            return True
        # A disk centered in a hole can still reach the warning area.
        return any(
            self._linestring_within_radius(center_lon, center_lat, radius_m, ring)
            for ring in poly_coords
        )

    def _linestring_within_radius(
        self,
        center_lon: float,
        center_lat: float,
        radius_m: float,
        line_coords: list[list[float]],
    ) -> bool:
        if not line_coords or len(line_coords) < 2:
            return False
        ax, ay = self._project(*line_coords[0], center_lon, center_lat)
        for point in line_coords[1:]:
            bx, by = self._project(*point, center_lon, center_lat)
            if (
                self._distance_point_to_segment(0.0, 0.0, ax, ay, bx, by)
                <= radius_m + 1e-8
            ):
                return True
            ax, ay = bx, by
        return False

    def _get_event_color(self, code):
        """Return color code based on severity code."""
        code_map = {
            "RED": "#FF0000",
            "ORANGE": "#FF7F00",
            "YELLOW": "#FFFF00",
            "MESSAGE": "#FFFFFF",
        }
        return code_map.get(code)

    def _format_notice(self, msg):
        """Format the notice string."""
        if self.language == "en":
            return f"""[{msg["severity"]}] ({msg["published"]})
District: {msg["area"]}
Level: {msg["level"]}
Type: {msg["event"]}
Start: {msg["start"]}
End: {msg["end"]}
{msg["details"]}\n"""
        else:
            return f"""[{msg["severity"]}] ({msg["published"]})
Område: {msg["area"]}
Nivå: {msg["level"]}
Typ: {msg["event"]}
Start: {msg["start"]}
Slut: {msg["end"]}
Beskrivning:
{msg["details"]}\n"""
