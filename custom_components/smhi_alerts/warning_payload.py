"""Validate the national warning feed independently of each entry's filters."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import SEVERITY_ORDER


@dataclass(slots=True)
class WarningPayload:
    """Usable records and coverage of the two independent location filters."""

    alerts: list[dict[str, Any]] = field(default_factory=list)
    complete: bool = True
    districts_complete: bool = True
    geometry_complete: bool = True

    @property
    def cacheable(self) -> bool:
        """A conditional response can be reused by *any* config entry."""
        return self.complete and self.districts_complete and self.geometry_complete


def _identifier(value: Any) -> int | str | None:
    if type(value) is int and 0 < value < 2**63:
        return value
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdecimal()
        and len(value) <= 19
        and value[0] != "0"
    ):
        return value
    return None


def _label(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {
        key: value[key]
        for key in ("sv", "en", "code")
        if isinstance(value.get(key), str) and value[key].strip()
    }


def _descriptions(record: dict, result: WarningPayload) -> list:
    descriptions = record.get("descriptions", [])
    if not isinstance(descriptions, list):
        result.complete = False
        return []
    items = []
    for item in descriptions:
        if not isinstance(item, dict):
            result.complete = False
            continue
        title, text = _label(item.get("title")), _label(item.get("text"))
        if not title.get("code") or not text:
            result.complete = False
        if title or text:
            items.append({"title": title, "text": text})
    return items


def _valid_line(points: Any, *, ring: bool = False) -> bool:
    if not isinstance(points, list) or len(points) < (4 if ring else 2):
        return False
    if ring and points[0] != points[-1]:
        return False
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            return False
        lon, lat = point
        if not (
            type(lon) in (float, int)
            and -180 <= lon <= 180
            and type(lat) in (float, int)
            and -90 <= lat <= 90
        ):
            return False
    return True


def _valid_polygon(rings: Any) -> bool:
    return (
        isinstance(rings, list)
        and bool(rings)
        and all(_valid_line(ring, ring=True) for ring in rings)
    )


def _geometry(value: Any, result: WarningPayload) -> dict | None:
    """Retain valid parts of multipart geometries. Never discard an individual hole."""
    if not isinstance(value, dict):
        result.geometry_complete = False
        return None
    kind = value.get("type")
    coordinates = value.get("coordinates")
    if kind == "FeatureCollection":
        features = value.get("features")
        if isinstance(features, list):
            usable = []
            for feature in features:
                if isinstance(feature, dict) and feature.get("type") == "Feature":
                    if (part := _feature(feature, result)) is not None:
                        usable.append(part)
                else:
                    result.geometry_complete = False
            if usable:
                return {**value, "features": usable}
    elif kind == "Feature":
        return _feature(value, result)
    elif kind == "Polygon" and _valid_polygon(coordinates):
        return value
    elif kind == "LineString" and _valid_line(coordinates):
        return value
    elif kind in ("MultiLineString", "MultiPolygon") and isinstance(coordinates, list):
        validate = _valid_line if kind == "MultiLineString" else _valid_polygon
        usable = [part for part in coordinates if validate(part)]
        if len(usable) != len(coordinates):
            result.geometry_complete = False
        if usable:
            return {**value, "coordinates": usable}
    result.geometry_complete = False
    return None


def _feature(value: dict, result: WarningPayload) -> dict | None:
    geom = value.get("geometry")
    if not isinstance(geom, dict) or geom.get("type") in (
        "Feature",
        "FeatureCollection",
    ):
        result.geometry_complete = False
        return None
    if (valid := _geometry(geom, result)) is None:
        return None
    return {**value, "geometry": valid}


def _parse_area(area: dict, result: WarningPayload) -> dict:
    item = {
        "id": _identifier(area.get("id")),
        "areaName": _label(area.get("areaName")),
        "end_is_open_ended": area.get("approximateEnd") is None,
        "eventDescription": _label(area.get("eventDescription")),
        "warningLevel": _label(area.get("warningLevel")),
        "affectedAreas": [],
        "area": _geometry(area.get("area"), result),
        "descriptions": _descriptions(area, result),
    }
    level = item["warningLevel"].get("code", "").upper()
    if (
        not item["id"]
        or not isinstance(area.get("normalProbability"), bool)
        or level not in SEVERITY_ORDER[1:]
        or not item["eventDescription"].get("code")
    ):
        result.complete = False
    for flag in ("normalProbability", "pushNotice"):
        if isinstance(area.get(flag), bool):
            item[flag] = area[flag]
    for key in ("approximateStart", "published", "approximateEnd", "created"):
        value = area.get(key)
        if value is None and key in ("approximateEnd", "created"):
            continue
        try:
            valid = (
                isinstance(value, str)
                and datetime.fromisoformat(value).tzinfo is not None
            )
        except ValueError:
            valid = False
        if not valid:
            result.complete = False
        if isinstance(value, str):
            item[key] = value
    affected = area.get("affectedAreas")
    if not isinstance(affected, list) or not affected:
        result.districts_complete = False
        return item
    for district in affected:
        if (
            not isinstance(district, dict)
            or (key := _identifier(district.get("id"))) is None
        ):
            result.districts_complete = False
            continue
        item["affectedAreas"].append({"id": key, **_label(district)})
    return item


def parse_warnings(raw: Any) -> WarningPayload:
    """Only [] is a confirmed empty feed. Keep usable areas from a mixed response."""
    if not isinstance(raw, list):
        raise ValueError("Expected a warning list")
    result = WarningPayload()
    for alert in raw:
        if not isinstance(alert, dict) or not isinstance(
            alert.get("warningAreas"), list
        ):
            result.complete = False
            continue
        areas = [
            _parse_area(area, result)
            for area in alert["warningAreas"]
            if isinstance(area, dict) and area
        ]
        if not areas or len(areas) != len(alert["warningAreas"]):
            result.complete = False
        if not areas:
            continue
        event: dict[str, Any] = _label(alert.get("event"))
        identifier = _identifier(alert.get("id"))
        if isinstance(alert.get("event"), dict):
            event["mhoClassification"] = _label(alert["event"].get("mhoClassification"))
        if (
            not identifier
            or not isinstance(alert.get("normalProbability"), bool)
            or not event.get("code")
            or not event.get("mhoClassification", {}).get("code")
        ):
            result.complete = False
        result.alerts.append(
            {
                "id": identifier,
                "event": event,
                "areaName": _label(alert.get("areaName")),
                "normalProbability": alert["normalProbability"]
                if isinstance(alert.get("normalProbability"), bool)
                else None,
                "descriptions": _descriptions(alert, result),
                "warningAreas": areas,
            }
        )
    if raw and not result.alerts:
        raise ValueError("No usable warning records")
    return result
