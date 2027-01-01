"""Bundled frontend assets and Lovelace resource migrations."""

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from homeassistant.components.lovelace.const import CONF_RESOURCE_TYPE_WS, LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import LovelaceStorage
from homeassistant.components.lovelace.resources import (
    ResourceStorageCollection,
    ResourceYAMLCollection,
)
from homeassistant.const import EVENT_COMPONENT_LOADED
import pytest

from custom_components.smhi_alerts import async_setup

CARD_URL = "/local/smhi_alerts/smhi-alert-card.js"
ROOT_URL = "/local/smhi-alert-card.js"
STATIC_URL = "/smhi_alerts-static/smhi-alert-card.js"
BUNDLE = Path(__file__).parents[1] / "www"
ASSET_NAMES = {
    "fire.svg",
    "orangeWarning.svg",
    "redWarning.svg",
    "smhi-alert-card.js",
    "temperature.svg",
    "waterShortage.svg",
    "yellowWarning.svg",
}


@pytest.fixture
def www(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    return tmp_path / "www"


@pytest.fixture
def resources(hass, www):
    collection = ResourceStorageCollection(hass, LovelaceStorage(hass, None))
    hass.data[LOVELACE_DATA] = SimpleNamespace(resources=collection)
    return collection


def assert_card_resource(item):
    url = urlsplit(item["url"])
    assert url.path == CARD_URL
    assert parse_qs(url.query).get("v")
    assert item["type"] == "module"


async def test_fresh_setup_installs_all_assets_in_dedicated_directory(
    hass, www, resources
):
    assert await async_setup(hass, {})

    target = www / "smhi_alerts"
    assert set(www.iterdir()) == {target}
    assert {asset.name for asset in target.iterdir()} == ASSET_NAMES
    for name in ASSET_NAMES:
        assert (target / name).read_bytes() == (BUNDLE / name).read_bytes()
    (item,) = resources.async_items()
    assert_card_resource(item)

    assert await async_setup(hass, {})
    assert resources.async_items() == [item]


@pytest.mark.parametrize("old_url", [ROOT_URL, STATIC_URL])
async def test_setup_migrates_known_resource_in_place(hass, resources, old_url):
    previous = await resources.async_create_item(
        {"url": f"{old_url}?v=old", CONF_RESOURCE_TYPE_WS: "module"}
    )

    assert await async_setup(hass, {})

    (current,) = resources.async_items()
    assert current["id"] == previous["id"]
    assert_card_resource(current)


async def test_setup_consolidates_only_known_resource_urls(hass, resources):
    unrelated = await resources.async_create_item(
        {"url": "/local/custom/smhi-alert-card.js?v=1", CONF_RESOURCE_TYPE_WS: "module"}
    )
    for url in (STATIC_URL, ROOT_URL, CARD_URL, CARD_URL):
        await resources.async_create_item(
            {"url": f"{url}?v=previous", CONF_RESOURCE_TYPE_WS: "module"}
        )

    assert await async_setup(hass, {})

    items = resources.async_items()
    assert unrelated in items
    (card,) = [item for item in items if item["id"] != unrelated["id"]]
    assert_card_resource(card)


async def test_setup_preserves_files_in_shared_root(hass, www, resources):
    www.mkdir()
    originals = {
        "fire.svg": b"user's custom icon",
        "smhi-alert-card.js": b"custom module",
        "redWarning.svg": (BUNDLE / "redWarning.svg").read_bytes(),
        "other.svg": b"unrelated asset",
    }
    for name, content in originals.items():
        (www / name).write_bytes(content)

    assert await async_setup(hass, {})

    assert {name: (www / name).read_bytes() for name in originals} == originals
    assert (www / "smhi_alerts" / "fire.svg").read_bytes() == (
        BUNDLE / "fire.svg"
    ).read_bytes()


async def test_partial_copy_keeps_old_resource_until_successful_retry(
    hass, www, resources
):
    previous = await resources.async_create_item(
        {"url": f"{ROOT_URL}?v=old", CONF_RESOURCE_TYPE_WS: "module"}
    )
    target = www / "smhi_alerts"
    blocked_asset = target / "orangeWarning.svg"
    blocked_asset.mkdir(parents=True)
    old_card = www / "smhi-alert-card.js"
    old_card.write_bytes(b"export const cardVersion = 'previous';")

    assert await async_setup(hass, {})

    assert {p.name for p in target.iterdir()} == {"fire.svg", "orangeWarning.svg"}
    assert resources.async_items() == [previous]
    assert old_card.read_bytes() == b"export const cardVersion = 'previous';"

    blocked_asset.rmdir()
    assert await async_setup(hass, {})

    assert {asset.name for asset in target.iterdir()} == ASSET_NAMES
    (current,) = resources.async_items()
    assert current["id"] == previous["id"]
    assert_card_resource(current)


async def test_resources_available_after_component_setup(hass, www):
    assert await async_setup(hass, {})
    assert (www / "smhi_alerts" / "smhi-alert-card.js").is_file()

    collection = ResourceStorageCollection(hass, LovelaceStorage(hass, None))
    hass.data[LOVELACE_DATA] = SimpleNamespace(resources=collection)
    hass.bus.async_fire(EVENT_COMPONENT_LOADED, {"component": "lovelace"})
    hass.bus.async_fire(EVENT_COMPONENT_LOADED, {"component": "frontend"})
    await hass.async_block_till_done()

    (item,) = collection.async_items()
    assert_card_resource(item)

    await collection.async_delete_item(item["id"])
    hass.bus.async_fire(EVENT_COMPONENT_LOADED, {"component": "lovelace"})
    await hass.async_block_till_done()
    (restored,) = collection.async_items()
    assert_card_resource(restored)


async def test_yaml_resource_list_remains_user_managed(hass, www):
    item = {"url": ROOT_URL, "type": "module"}
    collection = ResourceYAMLCollection([dict(item)])
    hass.data[LOVELACE_DATA] = SimpleNamespace(resources=collection)

    assert await async_setup(hass, {})

    assert collection.async_items() == [item]
    assert (www / "smhi_alerts" / "smhi-alert-card.js").is_file()


def test_public_asset_allowlist(tmp_path, monkeypatch):
    """An adjacent image, export or symlink must not become a public asset."""
    from custom_components.smhi_alerts import frontend

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    for name in ASSET_NAMES:
        (bundle / name).write_bytes((BUNDLE / name).read_bytes())
    monkeypatch.setattr(frontend, "_bundled_www_dir_path", lambda: bundle)
    extra = bundle / "export.png"
    extra.write_bytes(b"private")
    assert {file.name for file in frontend._bundled_assets()} == ASSET_NAMES
    (bundle / "fire.svg").unlink()
    (bundle / "fire.svg").symlink_to(extra)
    with pytest.raises(FileNotFoundError):
        frontend._bundled_assets()
