from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.smhi_alerts.config_flow import _build_entry_data
from custom_components.smhi_alerts.const import (
    AREAS_URL,
    CONF_EXPOSE_COORDINATES,
    CONF_INCLUDE_GEOMETRY,
    CONF_INCLUDE_MESSAGES,
    CONF_LANGUAGE,
    CONF_LATITUDE,
    CONF_LOCATION,
    CONF_LONGITUDE,
    CONF_MESSAGE_TYPES,
    CONF_MODE,
    CONF_RADIUS_KM,
    DEFAULT_MESSAGE_TYPES,
    DOMAIN,
)
from custom_components.smhi_alerts.sensor import (
    SmhiAlertCoordinator,
    SmhiWarningsApiClient,
)
from custom_components.smhi_alerts.warning_payload import parse_warnings


def _coordinator(
    *,
    language="sv",
    district="12",
    include_messages=True,
    message_types=None,
):
    coordinator = object.__new__(SmhiAlertCoordinator)
    coordinator.language = language
    coordinator.mode = "district"
    coordinator.district = district
    coordinator.include_messages = include_messages
    coordinator.include_geometry = False
    coordinator.exclude_sea = False
    coordinator.message_types = []
    coordinator._allowed_message_tokens = set()
    coordinator.set_message_types(message_types or DEFAULT_MESSAGE_TYPES)
    return coordinator


def _warning_payload():
    return [
        {
            "id": 3122,
            "normalProbability": True,
            "event": {
                "sv": "Risk för vattenbrist",
                "en": "Risk for water shortage",
                "code": "WATER_SHORTAGE",
                "mhoClassification": {
                    "sv": "Hydrologi",
                    "en": "Hydrology",
                    "code": "HYD",
                },
            },
            "warningAreas": [
                {
                    "id": 9873,
                    "created": "2026-04-21T09:08:24.221Z",
                    "approximateStart": "2026-04-21T09:02:43.328Z",
                    "published": "2026-06-30T14:05:11.376Z",
                    "normalProbability": False,
                    "pushNotice": True,
                    "areaName": {"sv": "Skåne län", "en": "Skåne County"},
                    "warningLevel": {
                        "sv": "Meddelande",
                        "en": "Message",
                        "code": "MESSAGE",
                    },
                    "eventDescription": {
                        "sv": "Risk för vattenbrist - Grundvatten och vattendrag",
                        "en": "Risk for water shortage - Groundwater and watercourses",
                        "code": "WATERCOURSES_GROUNDWATER_MINOR_MAJOR",
                    },
                    "affectedAreas": [
                        {"id": 12, "sv": "Skåne län", "en": "Skåne County"}
                    ],
                    "descriptions": [
                        {
                            "title": {
                                "sv": "Händelsebeskrivning",
                                "en": "Description of incident",
                                "code": "INCIDENT",
                            },
                            "text": {
                                "sv": "Låga grundvattennivåer",
                                "en": "Low groundwater levels",
                            },
                        }
                    ],
                    "area": {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": []},
                    },
                }
            ],
        }
    ]


def test_areas_url_uses_smhi_metadata_endpoint() -> None:
    assert AREAS_URL.endswith("/metadata/area.json")


def test_coordinate_entry_data_persists_latitude_and_longitude() -> None:
    data = _build_entry_data(
        {
            CONF_MODE: "coordinate",
            CONF_LANGUAGE: "sv",
            CONF_LOCATION: {"latitude": 55.61, "longitude": 13.0},
            CONF_RADIUS_KM: 25,
            CONF_INCLUDE_MESSAGES: True,
            CONF_INCLUDE_GEOMETRY: True,
            CONF_MESSAGE_TYPES: ["WATER_SHORTAGE"],
        },
        59.0,
        18.0,
    )

    assert data[CONF_LATITUDE] == 55.61
    assert data[CONF_LONGITUDE] == 13.0
    assert data[CONF_LOCATION] == {"latitude": 55.61, "longitude": 13.0}
    assert data[CONF_RADIUS_KM] == 25
    assert data[CONF_MESSAGE_TYPES] == ["WATER_SHORTAGE"]


def test_process_data_exposes_structured_smhi_fields() -> None:
    messages, notice, derived = _coordinator()._process_data(_warning_payload())

    assert derived == {
        "warnings_count": 0,
        "messages_count": 1,
        "alerts_count": 1,
        "highest_severity": "MESSAGE",
        "data_quality": "complete",
    }
    assert "Händelsebeskrivning" in notice

    message = messages[0]
    assert message["alert_id"] == 3122
    assert message["warning_area_id"] == 9873
    assert message["event_code"] == "WATER_SHORTAGE"
    assert message["mho_code"] == "HYD"
    assert message["event_description_code"] == "WATERCOURSES_GROUNDWATER_MINOR_MAJOR"
    assert message["area_name"] == "Skåne län"
    assert message["affected_areas"] == [
        {"id": "12", "name": "Skåne län", "sv": "Skåne län", "en": "Skåne County"}
    ]
    assert message["description_items"] == [
        {
            "code": "INCIDENT",
            "title": "Händelsebeskrivning",
            "text": "Låga grundvattennivåer",
            "title_sv": "Händelsebeskrivning",
            "title_en": "Description of incident",
            "text_sv": "Låga grundvattennivåer",
            "text_en": "Low groundwater levels",
        }
    ]
    assert message["end"] == "Okänt"
    assert message["end_raw"] is None
    assert message["end_local"] is None
    assert message["end_is_open_ended"] is True
    assert message["normal_probability"] is True
    assert message["warning_area_normal_probability"] is False
    assert message["push_notice"] is True
    assert message["created_local"] is not None


def test_message_filter_can_match_event_description_alias() -> None:
    coordinator = _coordinator(message_types=["FIRE"])

    assert coordinator._should_include_message(
        {"code": "OTHER"}, {"code": "FOREST_FIRE"}
    )


class _FakeResponse:
    def __init__(self, status, payload=None, headers=None):
        self.status = status
        self._payload = payload
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status >= 400:
            raise AssertionError(f"unexpected status {self.status}")


class _FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, *, headers, timeout):
        self.calls.append({"url": url, "headers": headers, "timeout": timeout})
        return self.responses.pop(0)


def _client(hass, *responses):
    client = SmhiWarningsApiClient(hass)
    client.session = _FakeSession(responses)
    return client


async def test_api_client_reuses_validated_payload_after_304(hass):
    client = _client(
        hass,
        _FakeResponse(200, [_red_alert()], {"ETag": 'W/"abc"'}),
        _FakeResponse(304),
    )
    now = datetime.now(UTC)
    with patch(
        "custom_components.smhi_alerts.sensor.dt_util.utcnow", return_value=now
    ) as clock:
        payload = await client.async_get_warnings()
        clock.return_value += timedelta(seconds=5)
        assert await client.async_get_warnings() is payload
        assert client.last_checked == client.last_received == now.isoformat()
        client._last_fetch_monotonic -= 120
        assert await client.async_get_warnings() is payload
        assert client.last_received == now.isoformat()
        assert client.last_checked == clock.return_value.isoformat()
    assert len(client.session.calls) == 2
    assert client.session.calls[1]["headers"]["If-None-Match"] == 'W/"abc"'


def test_retry_after_http_date_is_converted_to_seconds() -> None:
    client = object.__new__(SmhiWarningsApiClient)
    future = datetime.now(UTC) + timedelta(seconds=90)

    seconds = client._retry_after_seconds(future.strftime("%a, %d %b %Y %H:%M:%S GMT"))

    assert 1 <= seconds <= 90


def _red_alert():
    alert = _warning_payload()[0]
    area = alert["warningAreas"][0]
    area["warningLevel"] = {"code": "RED", "sv": "Röd", "en": "Red"}
    area["area"] = {"type": "Polygon", "coordinates": [_square(0.5)]}
    return alert


def _square(size, *, lon=15.0, lat=60.0):
    return [
        [lon - size, lat - size],
        [lon + size, lat - size],
        [lon + size, lat + size],
        [lon - size, lat + size],
        [lon - size, lat - size],
    ]


def _radius_filter(*, latitude=60.0, radius=1.0):
    coordinator = _coordinator()
    coordinator.mode = "coordinate"
    coordinator.longitude = 15.0
    coordinator.latitude = latitude
    coordinator.radius_km = radius
    return coordinator


def test_district_matches_id_even_when_label_and_geometry_missing():
    alert = _red_alert()
    area = alert["warningAreas"][0]
    area["affectedAreas"] = [{"id": 12}]
    del area["area"]
    messages, _, derived = _coordinator()._process_data([alert])
    assert derived["alerts_count"] == 1
    assert derived["data_quality"] == "complete"
    assert messages[0]["area"] == "Skåne län"
    assert messages[0]["affected_areas"][0]["id"] == "12"
    assert _radius_filter()._process_data([alert])[2]["alerts_count"] is None


@pytest.mark.parametrize(
    "bad", [None, {}, {"warningAreas": None}, {"warningAreas": [None]}]
)
def test_bad_alert_preserves_confirmed_positive_without_false_clear(bad):
    alerts = [_red_alert(), bad]
    _, _, stats = _coordinator()._process_data(alerts)
    assert stats["highest_severity"] == "RED"
    assert stats["alerts_count"] == stats["warnings_count"] == 1
    assert stats["data_quality"] == "partial"
    _, _, other = _coordinator(district="13")._process_data(alerts)
    assert other["alerts_count"] is None
    assert other["highest_severity"] is None


def test_unknown_level_remains_visible_without_implying_a_clear_or_color():
    alert = _red_alert()
    alert["warningAreas"][0]["warningLevel"] = {"code": "FUTURE"}
    messages, _, stats = _coordinator()._process_data([alert])
    assert messages[0]["code"] == "FUTURE"
    assert messages[0]["event_color"] is None
    assert stats["alerts_count"] is None
    assert stats["highest_severity"] is None
    assert stats["data_quality"] == "partial"


def test_invalid_response_cannot_produce_a_valid_empty_list():
    for value in (None, {}, [{}], [{"warningAreas": []}]):
        with pytest.raises(ValueError):
            _coordinator()._process_data(value)
    _, _, stats = _coordinator()._process_data([])
    assert stats["alerts_count"] == 0
    assert stats["highest_severity"] == "NONE"
    assert stats["data_quality"] == "complete"


def test_shared_and_local_descriptions_preserve_both_languages_and_order():
    alert = _red_alert()
    alert["areaName"] = {"sv": "Region", "en": "Region"}
    alert["descriptions"] = [
        {"title": {"code": code, "sv": code, "en": code}, "text": {"sv": sv, "en": en}}
        for code, sv, en in [
            ("INCIDENT", "Flöde", "Flow"),
            ("WHERE", "Plats", "Place"),
            ("IMPACT", "Påverkan", "Impact"),
        ]
    ]
    messages, _, _ = _coordinator(language="en")._process_data([alert])
    message = messages[0]
    assert message["alert_area_name"] == "Region"
    assert [item["code"] for item in message["alert_description_items"]] == [
        "INCIDENT",
        "WHERE",
        "IMPACT",
    ]
    assert message["alert_description_items"][1]["text_sv"] == "Plats"
    assert message["alert_description_items"][1]["text"] == "Place"
    assert message["alert_details"] == "INCIDENT: Flow\nWHERE: Place\nIMPACT: Impact"
    assert message["details"] == "Description of incident: Low groundwater levels"


@pytest.mark.parametrize("latitude", [55.0, 68.5])
def test_circle_can_touch_second_hole_without_center_being_in_polygon(latitude):
    polygon = [
        _square(1.0, lat=latitude),
        _square(0.1, lon=15.5, lat=latitude),
        _square(0.1, lat=latitude),
    ]
    coordinator = _radius_filter(latitude=latitude)
    geom = {"type": "Polygon", "coordinates": polygon}
    x, _ = coordinator._project(15.1, latitude, 15, latitude)
    for distance, expected in [(x - 0.01, False), (x, True), (x + 0.01, True)]:
        coordinator.radius_km = distance / 1000
        assert coordinator._area_matches_coordinate_filter({"area": geom}) is expected


def test_multipolygon_features_and_lines_respect_holes():
    coordinator = _radius_filter()
    polygon = [_square(1), _square(0.1)]
    multi = {"type": "MultiPolygon", "coordinates": [polygon, [_square(0.1, lon=17)]]}
    crossing = [[14, 60], [16, 60]]
    collection = {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "geometry": multi}],
    }
    assert not coordinator._area_matches_coordinate_filter({"area": collection})
    collection["features"].append(
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": crossing}}
    )
    assert coordinator._area_matches_coordinate_filter({"area": collection})
    multi["coordinates"].append([_square(0.01)])
    assert coordinator._area_matches_coordinate_filter({"area": multi})


@pytest.mark.parametrize(
    "geometry",
    [
        None,
        {"type": "Feature", "geometry": None},
        {"type": "Polygon", "coordinates": [[[15, 60], [16, 60]]]},
        {"type": "LineString", "coordinates": [[15, 60], [float("inf"), 60]]},
        {"type": "Polygon", "coordinates": [_square(0.5), None]},
    ],
)
def test_invalid_geometry_is_not_an_empty_match(geometry):
    alert = _red_alert()
    alert["warningAreas"][0]["area"] = geometry
    _, _, stats = _radius_filter()._process_data([alert])
    assert stats["alerts_count"] is None
    assert stats["data_quality"] == "partial"
    assert _coordinator()._process_data([alert])[2]["alerts_count"] == 1


@pytest.mark.parametrize("status", [429, 503])
async def test_warning_service_cooldown_shared_until_deadline(hass, status):
    client = _client(
        hass,
        _FakeResponse(status, headers={"Retry-After": "120"}),
        _FakeResponse(200, []),
    )
    with patch(
        "custom_components.smhi_alerts.sensor.monotonic", return_value=1000
    ) as clock:
        for elapsed in (0, 1, 119):
            clock.return_value = 1000 + elapsed
            with pytest.raises(UpdateFailed) as err:
                await client.async_get_warnings()
            assert err.value.retry_after == 120 - elapsed
            assert len(client.session.calls) == 1
        clock.return_value = 1120
        assert (await client.async_get_warnings()).alerts == []
        assert len(client.session.calls) == 2


async def test_malformed_and_partial_responses_do_not_replace_validators(hass):
    client = _client(
        hass,
        _FakeResponse(200, [], {"ETag": "initial"}),
        _FakeResponse(200, [{}], {"ETag": "invalid"}),
        _FakeResponse(200, [_red_alert(), {}], {"ETag": "incomplete"}),
        _FakeResponse(304),
        _FakeResponse(200, [_red_alert()], {"ETag": "new"}),
    )
    initial = await client.async_get_warnings()
    checked = client.last_checked
    client._last_fetch_monotonic -= 120
    with pytest.raises(ValueError):
        await client.async_get_warnings()
    assert client.last_checked == checked and client._etag == "initial"
    client._retry_until = 0.0
    partial = await client.async_get_warnings()
    assert not partial.cacheable
    assert client._raw_warnings_data is initial and client._etag == "initial"
    assert _coordinator()._process_data(partial)[2]["highest_severity"] == "RED"
    assert (await client.async_get_warnings()).cacheable
    assert client._etag == "new"
    assert len(client.session.calls) == 5
    assert all(
        "If-None-Match" not in request["headers"]
        for request in client.session.calls[2:]
    )


async def test_warning_response_size_overflow_rejects_complete_prefix(hass):
    async def chunks(size):
        yield b"[]"
        yield b" "

    response = _FakeResponse(200, headers={"ETag": "invalid"})
    response.content_type = "application/json"
    response.content = SimpleNamespace(iter_chunked=chunks)
    client = _client(hass, response)
    with patch("custom_components.smhi_alerts.sensor.MAX_WARNING_BYTES", 2):
        with pytest.raises(ValueError, match="size limit"):
            await client.async_get_warnings()
    assert client._etag is None and client.last_checked is None


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_automation_states_across_uncertainty_and_recovery(hass, caplog):
    """No false off after a positive. A valid empty feed can turn alerts off."""
    unknown = _red_alert()
    unknown["warningAreas"][0]["warningLevel"] = {"code": "FUTURE"}
    failure = _FakeResponse(200)

    async def interrupted():
        raise TimeoutError("private query string")

    failure.json = interrupted
    client = _client(
        hass,
        _FakeResponse(200, []),
        _FakeResponse(200, [_red_alert(), {}]),
        _FakeResponse(200, [unknown]),
        _FakeResponse(200, [{}]),
        failure,
        _FakeResponse(200, [_red_alert()]),
        _FakeResponse(200, []),
    )
    hass.data.setdefault(DOMAIN, {})["api_client"] = client
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        data={"mode": "district", "district": "12", "language": "sv"},
        options={CONF_EXPOSE_COORDINATES: True},
    )
    entry.add_to_hass(hass)
    with patch("custom_components.smhi_alerts.async_setup_frontend"):
        assert await hass.config_entries.async_setup(entry.entry_id)
    registry = er.async_get(hass)
    sensor_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_smhi_alert_sensor"
    )
    binary_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_smhi_alert_active"
    )

    assert hass.states.get(binary_id).state == "off"
    # Run real HA state triggers and the documented all-clear conditions.
    # Only emit a local test event, never call a service or send notifications.
    events = []
    unsub = hass.bus.async_listen(
        "smhi_test_transition", lambda event: events.append(event.data["kind"])
    )

    def rule(name, origin, target, clear=False):
        trigger = {"trigger": "state", "entity_id": binary_id, "to": target}
        if origin is not None:
            trigger["from"] = origin
        return {
            "alias": name,
            "triggers": [trigger],
            "conditions": [
                {"condition": "state", "entity_id": binary_id, "state": "off"},
                {
                    "condition": "state",
                    "entity_id": binary_id,
                    "attribute": "data_quality",
                    "state": "complete",
                },
            ]
            if clear
            else [],
            "actions": [
                {"event": "smhi_test_transition", "event_data": {"kind": name}}
            ],
        }

    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                rule("start", "off", "on"),
                rule("positive", None, "on"),
                rule("clear", None, "off", clear=True),
            ]
        },
    )
    await hass.async_block_till_done()
    for state, binary, severity in [
        ("Varning", "on", "RED"),
        ("unknown", "unknown", None),
        ("unavailable", "unavailable", None),
        ("unavailable", "unavailable", None),
        ("Varning", "on", "RED"),
        ("Inga varningar", "off", "NONE"),
    ]:
        client._last_fetch_monotonic -= 120
        client._retry_until = 0.0
        await entry.runtime_data.warnings.async_refresh()
        await hass.async_block_till_done()
        primary = hass.states.get(sensor_id)
        active = hass.states.get(binary_id)
        assert (primary.state, active.state) == (state, binary)
        assert (
            "filter_latitude" not in primary.attributes
            and "filter_longitude" not in primary.attributes
        )
        if binary != "unavailable":
            assert (
                primary.attributes["highest_severity"]
                == active.attributes["highest_severity"]
                == severity
            )
            assert (
                active.attributes["alerts_count"]
                == {"off": 0, "on": 1, "unknown": None}[binary]
            )
            assert primary.attributes["source_kind"] == "issued_warnings"
        assert events.count("clear") == (1 if binary == "off" else 0)
    unsub()
    assert sorted(events) == ["clear", "positive", "positive", "start"]
    assert "private query string" not in caplog.text
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("opt_in", [False, True])
async def test_radius_privacy_and_stable_unique_ids(hass, opt_in):
    from custom_components.smhi_alerts.binary_sensor import SMHIAlertBinarySensor
    from custom_components.smhi_alerts.sensor import SMHIAlertSensor

    entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        data={
            CONF_MODE: "coordinate",
            CONF_LANGUAGE: "en",
            CONF_LATITUDE: 60.1234,
            CONF_LONGITUDE: 15.4321,
        },
        options={CONF_EXPOSE_COORDINATES: opt_in},
    )
    entry.add_to_hass(hass)
    coordinator = SmhiAlertCoordinator(hass, entry)
    coordinator.api_client = _client(hass, _FakeResponse(200, []))
    attrs = (await coordinator._async_update_data())["attributes"]
    assert ("filter_latitude" in attrs) is opt_in
    assert ("filter_longitude" in attrs) is opt_in
    if opt_in:
        assert (
            attrs["filter_latitude"] == 60.1234 and attrs["filter_longitude"] == 15.4321
        )
    for cls, suffix in [(SMHIAlertSensor, "sensor"), (SMHIAlertBinarySensor, "active")]:
        entity = cls(coordinator, entry)
        assert entity.unique_id == f"{entry.entry_id}_smhi_alert_{suffix}"
        assert "60.1234" not in entity.name and "15.4321" not in entity.name


def test_disabling_coordinate_exposure_hides_previous_snapshot_immediately():
    from custom_components.smhi_alerts.sensor import SMHIAlertSensor

    coordinator = _radius_filter()
    coordinator.data = {
        "attributes": {
            "filter_latitude": 60.0,
            "filter_longitude": 15.0,
            "alerts_count": 1,
        }
    }
    coordinator.expose_coordinates = False
    entity = object.__new__(SMHIAlertSensor)
    entity.coordinator = coordinator
    assert entity.extra_state_attributes == {"alerts_count": 1}
    coordinator.expose_coordinates = True
    coordinator.mode = "district"
    assert entity.extra_state_attributes == {"alerts_count": 1}


@pytest.mark.parametrize(
    "field, bad",
    [
        ("id", False),
        ("eventDescription", {"code": []}),
        ("approximateEnd", 0),
        ("warningLevel", {"code": "NONE"}),
    ],
)
def test_bad_area_field_does_not_replace_valid_cache_or_invent_open_end(field, bad):

    alert = _red_alert()
    alert["warningAreas"][0][field] = bad
    parsed = parse_warnings([alert])
    assert not parsed.cacheable
    messages, _, derived = _coordinator()._process_data(parsed)
    assert derived["data_quality"] == "partial"
    if field == "approximateEnd":
        assert messages[0]["end_is_open_ended"] is False


def test_partial_geometry_keeps_separate_usable_feature():
    alert = _red_alert()
    area = alert["warningAreas"][0]
    area["area"] = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": None},
            {"type": "Feature", "geometry": area["area"]},
        ],
    }
    _, _, derived = _radius_filter()._process_data([alert])
    assert derived["data_quality"] == "partial"
    assert derived["alerts_count"] == 1


@pytest.mark.parametrize("where", ["alert", "area"])
@pytest.mark.parametrize("bad_value", [None, "true", 1])
def test_malformed_probability_does_not_replace_cache(where, bad_value):
    alert = _red_alert()
    record = alert if where == "alert" else alert["warningAreas"][0]
    if bad_value is None:
        record.pop("normalProbability")
    else:
        record["normalProbability"] = bad_value
    parsed = parse_warnings([alert])
    assert not parsed.cacheable
    _, _, stats = _coordinator()._process_data(parsed)
    assert stats["data_quality"] == "partial"
    assert stats["alerts_count"] == 1
    assert stats["highest_severity"] == "RED"
