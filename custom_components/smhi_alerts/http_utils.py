"""HTTP boundaries shared by the SMHI services."""

import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
import json
import logging
import math
from typing import Any
from weakref import WeakKeyDictionary

from aiohttp import ClientResponse, ClientSession
from homeassistant.helpers.update_coordinator import UpdateFailed

_LOGGER = logging.getLogger(__name__)
# A Home Assistant session is shared by the entries of one running instance.
# The values contain neither a reference to the session nor any location.
_LIMITS: WeakKeyDictionary[ClientSession, dict[str, datetime]] = WeakKeyDictionary()
_MAX_RETRY_SECONDS = 86400


def retry_after_seconds(value: str | None, now: datetime, fallback: float) -> float:
    """Parse a delta or an HTTP date. Never loop on a bad or expired header."""
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=UTC)
            seconds = (when - now).total_seconds()
        except (TypeError, ValueError, OverflowError, AttributeError):
            return fallback
    if not math.isfinite(seconds) or seconds <= 0:
        return fallback
    if seconds > _MAX_RETRY_SECONDS:
        _LOGGER.warning("SMHI Retry-After exceeds one day, retrying in 24 hours")
        return _MAX_RETRY_SECONDS
    return max(1, seconds)


def check_limit(session: ClientSession, service: str, now: datetime) -> None:
    """Apply a known service-wide limit to all points, stations and metadata."""
    until = _LIMITS.get(session, {}).get(service)
    if until is not None and until > now:
        raise UpdateFailed(
            f"{service} API rate limit is still active",
            retry_after=(until - now).total_seconds(),
        )


def check_response(
    session: ClientSession,
    service: str,
    response: ClientResponse,
    now: datetime,
    fallback: float,
) -> None:
    """Keep the longest active delay, including concurrent in-flight replies."""
    if response.status == 429 or (
        response.status == 503 and getattr(response, "headers", {}).get("Retry-After")
    ):
        seconds = retry_after_seconds(
            getattr(response, "headers", {}).get("Retry-After"), now, fallback
        )
        limits = _LIMITS.setdefault(session, {})
        until = max(limits.get(service, now), now + timedelta(seconds=seconds))
        limits[service] = until
        reason = (
            "rate limit exceeded" if response.status == 429 else "returned HTTP 503"
        )
        raise UpdateFailed(
            f"{service} API {reason}", retry_after=(until - now).total_seconds()
        )
    if response.status != 200:
        raise UpdateFailed(f"{service} API returned HTTP {response.status}")


async def async_read_json(
    response: ClientResponse, *, max_bytes: int = 4 * 1024 * 1024
) -> Any:
    """Bound decompressed data even for chunked responses. Never parse a prefix."""
    # Also support clients that provide a pre-decoded in-memory response.
    if not hasattr(response, "content"):
        return await response.json()
    if (
        response.content_type != "application/json"
        and not response.content_type.endswith("+json")
    ):
        raise ValueError("Unexpected SMHI response type")
    body = bytearray()
    async for chunk in response.content.iter_chunked(65536):
        if len(body) + len(chunk) > max_bytes:
            raise ValueError("SMHI response exceeds size limit")
        body.extend(chunk)
    try:
        if len(body) >= 128 * 1024:
            return await asyncio.to_thread(json.loads, body)
        return json.loads(body)
    except (RecursionError, UnicodeError, ValueError):
        raise ValueError("Invalid SMHI JSON") from None
