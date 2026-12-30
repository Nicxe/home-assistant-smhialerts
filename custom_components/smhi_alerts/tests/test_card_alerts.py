"""Regression coverage for the shipped SMHI warnings card, without a network."""

from pathlib import Path
import subprocess

CARD_PATH = Path(__file__).parents[1] / "www" / "smhi-alert-card.js"

HARNESS = """
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const elements = new Map();
globalThis.customElements = { get: key => elements.get(key), define: (key, value) => elements.set(key, value) };
const template = (strings, ...values) => strings.reduce((text, part, index) => {
  const val = values[index];
  return text + part + (Array.isArray(val) ? val.join('') : typeof val === 'function' ? '' : val ?? '');
}, '');
globalThis.window = {
  LitElement: class extends EventTarget { disconnectedCallback() {} },
  litHtml: {html: template, css: template},
  location: {href: 'https://ha.test/dashboard', origin: 'https://ha.test'},
};
await import(pathToFileURL(process.argv[2]));
const Card = elements.get('smhi-alert-card');
const card = new Card();
const entity = 'sensor.alerts';
const config = {entity, show_header: false};
card.setConfig(config);
const now = Date.parse('2026-03-29T01:15:00Z');
Date.now = () => now;
const area = {alert_id: 6, warning_area_id: 54, code: 'ORANGE', event: 'Översvämning',
  area_name: 'Essunga', area: 'Västra Götalands län', descr: 'Höga flöden',
  start: '2026-03-29T00:00:00Z', end: '2026-03-29T02:00:00Z', published: '2026-03-28T22:00:00Z'};
const other = {...area, warning_area_id: 55, area_name: 'Vara'};
const source = (messages = [], attrs = {}, state = messages.length ? 'Varning' : 'Inga varningar') => ({
  state, attributes: {messages, source_kind: 'issued_warnings', alerts_count: messages.length,
    data_quality: 'complete', last_checked: '2026-03-29T01:10:00Z', ...attrs},
});
card.hass = {states: {[entity]: source()}, language: 'sv', config: {time_zone: 'Europe/Stockholm'}};
const show = state => {
  card.hass = {...card.hass, states: {[entity]: state}};
  return card.render();
};
"""


def run_card(script: str) -> None:
    result = subprocess.run(
        ["node", "--input-type=module", "-", str(CARD_PATH)],
        input=HARNESS + script,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr


def test_only_verified_empty_can_report_no_warnings() -> None:
    run_card("""
const empty = source();
const changed = new Map([['hass', {}]]);
assert.match(show(empty), /Inga varningar för valt område/);
assert.match(card.render(), /03:10/);
assert.match(card.render(), /Denna information får inte modifieras/);
const checkedAgain = show(source([], {last_received: '2026-03-29T01:00:00Z'}));
assert.match(checkedAgain, /03:00/);
assert.match(checkedAgain, /03:10/);
assert.match(card.render(), /www.smhi.se/);
assert.equal(card.shouldUpdate(changed), true);
card.hass = {...card.hass, states: {...card.hass.states, 'sensor.other': source([area])}};
assert.equal(card.shouldUpdate(changed), false);
for (const state of [undefined, {...empty, state: 'unknown'}, {...empty, state: 'unavailable'},
  {state: '19', attributes: {unit_of_measurement: '°C'}}, source([], {data_quality: 'partial'}),
  source([], {messages: {}}), source([null]), source([], {alerts_count: 2}),
  source([], {source_kind: 'local_winter_forecast'}), source([], {}, 'Varning')]) {
  const html = show(state);
  assert.equal(card.shouldUpdate(changed), true);
  assert.doesNotMatch(html, /Inga varningar/);
  assert.match(html, /www.smhi.se/);
}
assert.match(show(empty), /Inga varningar/);
assert.equal(card.shouldUpdate(changed), true);
card.setConfig({...config, show_empty_message: false});
assert.match(show({...empty, state: 'unavailable'}), /kan inte hämtas/);
assert.ok(card.getCardSize() > 0);
const stale = show(source([area], {}, 'unavailable'));
assert.match(stale, /Senast kända/);
assert.match(stale, /Essunga/);
assert.doesNotMatch(stale, /Pågående/);
assert.match(show(source([{...area, code: 'NEW'}], {data_quality: 'partial', alerts_count: null}, 'unknown')), /Ofullständiga/);
card.hass.language = 'en';
assert.match(show({...empty, state: 'unknown'}), /unknown/);
assert.match(show(undefined), /sensor.alerts/);
assert.equal(card.shouldUpdate(changed), true);
card.hass.config = {time_zone: 'UTC'};
assert.equal(card.shouldUpdate(changed), true);
""")


def test_partial_results_filters_and_legacy_source() -> None:
    run_card("""
const legacy = {state: 'Varning', attributes: {alerts_count: 1, highest_severity: 'ORANGE', messages: [area]}};
const states = {'sensor.temp': {state: '12', attributes: {}}, 'sensor.legacy': legacy, [entity]: source()};
assert.equal(Card.getStubConfig({states}, Object.keys(states)).entity, entity);
assert.equal(Card.getStubConfig({states}, ['sensor.temp', 'sensor.legacy']).entity, 'sensor.legacy');
const stub = Card.getStubConfig({states}, ['sensor.temp']);
assert.equal(stub.entity, '');
const preview = new Card();
preview.setConfig(stub);
preview.hass = card.hass;
assert.match(preview.render(), /Välj/);
assert.match(show(legacy), /Essunga/);
const partial = show(source([area, null], {data_quality: 'partial'}));
assert.match(partial, /Ofullständiga/);
assert.match(partial, /Essunga/);
assert.match(show(source([{...area, code: 'NEW'}])), /Okänd nivå/);
card.setConfig({...config, filter_areas: ['Skåne'], show_empty_message: false});
const filtered = show(source([area, other]));
assert.match(filtered, /Inga träffar med valda filter/);
assert.match(filtered, /Visa alla/);
assert.match(filtered, /2/);
assert.doesNotMatch(filtered, /Inga varningar/);
card._showAll = true;
assert.match(card.render(), /Essunga/);
card.setConfig({...config, max_items: 1});
assert.doesNotMatch(card.render(), /Vara/);
assert.match(card.render(), /Visa alla/);
""")


def test_structured_descriptions_times_and_identities() -> None:
    run_card("""
const item = {...area, details: 'legacy fallback',
  description_items: [{title: 'Här', text: 'lokal text'}],
  alert_description_items: [{title: 'Händelse', text: 'gemensam text'}]};
const key = card._alertKey(item, 0);
assert.notEqual(key, card._alertKey(other, 1));
assert.equal(key, card._alertKey({...item, code: 'RED', start: 'changed'}, 1));
const old = {...area, alert_id: null, warning_area_id: null};
assert.notEqual(card._alertKey(old, 0), card._alertKey(old, 1));
card._toggleDetails({stopPropagation() {}}, item, 0);
const text = show(source([item, other]));
assert.ok(text.indexOf('gemensam text') >= 0 && text.indexOf('gemensam text') < text.indexOf('lokal text'));
assert.doesNotMatch(text, /legacy fallback/);
assert.match(text, /Pågående/);
assert.match(text, /01:00/);
assert.match(text, /04:00/);
assert.match(text, /23:00/);
assert.match(show(source([{...item, end_is_open_ended: true, end_raw: null}])), /Tills vidare/);
assert.match(show(source([{...item, start: '2026-03-29T01:30:00Z'}])), /Kommande/);
const elapsed = show(source([{...item, end: '2026-03-29T01:00:00Z'}]));
assert.match(elapsed, /sluttid har passerat/);
assert.match(elapsed, /Essunga/);
""")


def test_map_revisions_reordering_and_late_loads() -> None:
    run_card("""
const feature = x => ({type: 'Feature', geometry: {type: 'Polygon', coordinates: [[[x,0],[1,1],[2,2],[x,0]]]}});
let maps = 0, layers = 0, removed = 0, removedLayers = 0;
const L = {
  map() {maps++; return {remove() {removed++;}};},
  tileLayer() {return {addTo() {}};},
  geoJSON() {layers++; return {addTo() {return {remove() {removedLayers++;}};}};},
};
card.isConnected = true;
card.setConfig({...config, show_map: true, meta_order: ['map', 'divider']});
const containers = new Map();
card.renderRoot = {querySelector(id) {
  if (id.includes('status')) return null;
  if (!containers.has(id)) containers.set(id, {isConnected: true});
  return containers.get(id);
}};
globalThis.requestAnimationFrame = fn => fn();
card._ensureLeaflet = async () => L;
const update = async (...items) => {
  show(source(items));
  card.updated();
  await Promise.resolve();
};
const one = {...area, geometry: feature(3)};
const two = {...other, geometry: feature(4)};
await update(one, two);
assert.equal(maps, 2);
assert.equal(card._maps.size, 2);
await update({...one, geometry: feature(5)}, two);
assert.equal(layers, 3);
assert.equal(removedLayers, 1);
const [a, b] = [...containers.keys()].filter(key => key.startsWith('#smhi-alert-map-'));
const former = containers.get(a);
containers.set(a, containers.get(b));
containers.set(b, former);
await update(two, one);
assert.equal(removed, 2);
assert.equal(maps, 4);
await update();
assert.equal(removed, 4);
let finish;
card._ensureLeaflet = () => new Promise(resolve => {finish = resolve;});
await update(one);
await update();
finish(L);
await Promise.resolve();
assert.equal(maps, 4);
await update(two);
card.disconnectedCallback();
finish(L);
await Promise.resolve();
assert.equal(maps, 4);
assert.equal(card._maps.size, 0);
""")


def test_actions_validate_and_pass_complete_contract_to_ha_once() -> None:
    run_card("""
const events = [];
card.addEventListener('hass-action', event => events.push(event.detail));
card.hass.services = {light: {turn_on: {target: {}}}};
const target = {entity_id: ['light.test']};
const data = {brightness: 50};
const confirmation = {text: 'OK?'};
const legacy = {action: 'call-service', service: 'light.turn_on', target, data, confirmation};
const modern = {action: 'perform-action', perform_action: 'light.turn_on', target, data, confirmation};
card._runAction(legacy);
assert.deepEqual(events, [{action: 'tap', config: {entity, tap_action: legacy}}]);
events.length = 0;
for (const action of [modern, {action: 'broken'}, {...legacy, target: {}}, {...legacy, target: undefined},
  {...legacy, service: 'invalid'}, {...legacy, data: 'oops'}, {...legacy, confirmation: 'false'},
  {...legacy, target: {entity_id: []}}, {action: 'navigate', navigation_path: '//elsewhere.test/'}]) {
  card._runAction(action);
  assert.ok(card._actionError);
  assert.equal(events.length, 0);
}
card.setConfig({...config, actions_reviewed: true});
card._runAction(modern);
assert.deepEqual(events, [{action: 'tap', config: {entity, tap_action: modern}}]);
""")


def test_gestures_cancellation_and_keyboard_are_not_duplicated() -> None:
    run_card("""
const calls = [];
const more = {action: 'more-info'};
card.setConfig({...config, tap_action: more, hold_action: more, double_tap_action: more});
card.addEventListener('hass-action', event => calls.push(event.detail.action));
const e = {pointerId: 1, button: 0, clientX: 2, clientY: 3, preventDefault() {}};
const timers = new Set();
globalThis.setTimeout = cb => {timers.add(cb); return cb;};
globalThis.clearTimeout = cb => timers.delete(cb);
const flush = () => {for (const cb of [...timers]) {timers.delete(cb); cb();}};
const tap = () => {card._onPointerDown(e, area); card._onPointerUp(e, area);};
tap(); flush();
tap(); tap(); flush();
card._onPointerDown(e, area); flush(); card._onPointerUp(e, area); flush();
card._onPointerDown(e, area); card._cancelActions(); card._onPointerUp(e, area); flush();
card._onPointerDown(e, area); card._onPointerUp({...e, clientY: 50}, area); flush();
card._onKeydown({...e, key: 'Enter'}, area);
card._onKeydown({...e, key: ' ', repeat: true}, area);
tap(); card.disconnectedCallback(); flush();
assert.deepEqual(calls, ['tap', 'double_tap', 'hold', 'tap']);
""")


def test_custom_tiles_require_secure_urls_and_escape_attribution() -> None:
    run_card("""
const map_tile_url = 'https://tiles.test/{z}/{x}/{y}';
card.setConfig({...config, map_tile_url, map_tile_attribution: '<b>Map</b>'});
assert.equal(card._mapTileConfig().attribution, '&lt;b&gt;Map&lt;/b&gt;');
assert.throws(() => card.setConfig({...config, map_tile_url: 'https://user:pass@tiles.test/{z}/{x}/{y}', map_tile_attribution: 'Map'}));
assert.throws(() => card.setConfig({...config, map_tile_url: 'http://remote.test/{z}/{x}/{y}', map_tile_attribution: 'Map'}));
""")


def test_action_links_require_safe_urls_and_confirmation() -> None:
    run_card("""
const opened = [];
window.open = (...args) => opened.push(args);
for (const url_path of ['javascript:void(0)', 'data:text/plain,foo', 'https://user:pass@test/', 'ftp://remote.test']) {
  card._runAction({action: 'url', url_path});
  assert.ok(card._actionError);
}
window.confirm = () => false;
card._runAction({action: 'url', url_path: 'https://example.test/', confirmation: true});
assert.equal(opened.length, 0);
window.confirm = () => true;
card._runAction({action: 'url', url_path: 'https://example.test/', confirmation: {text: 'OK?'}});
assert.deepEqual(opened, [['https://example.test/', '_blank', 'noopener,noreferrer']]);
card._runAction({action: 'url', url_path: 'http://local-server.test:8123/view'});
assert.deepEqual(opened[1], ['http://local-server.test:8123/view', '_blank', 'noopener,noreferrer']);
""")


def test_saved_http_links_honor_confirmation_and_navigation_stays_local() -> None:
    run_card("""
const opened = [], navigated = [];
window.open = (...args) => opened.push(args);
window.confirm = () => false;
card.addEventListener('hass-action', event => navigated.push(event.detail.config.tap_action.navigation_path));
const url = 'http://local-server.test:8123/view';
card._runAction({action: 'url', url_path: url, confirmation: true});
assert.equal(opened.length, 0);
card._runAction({action: 'navigate', navigation_path: url});
assert.ok(card._actionError);
card._runAction({action: 'navigate', navigation_path: '/dashboard/weather'});
assert.deepEqual(navigated, ['/dashboard/weather']);
""")


def test_legacy_service_defaults_and_reviewed_editor_changes() -> None:
    run_card("""
const events = [];
card.addEventListener('hass-action', event => events.push(event.detail));
card.hass.services = {
  script: {notify: {fields: {message: {required: true}}}},
  light: {turn_on: {target: {}}},
};
const action = {action: 'call-service', service: 'light.turn_on', service_data: {entity_id: 'light.one'}};
card._runAction(action);
assert.deepEqual(events[0].config.tap_action, action);
const script = {action: 'call-service', service: 'script.notify'};
card._runAction(script);
assert.equal(events.length, 1);
card._runAction({...script, service_data: {message: 'Test'}});
assert.equal(events.length, 2);
const Editor = elements.get('smhi-alert-card-editor');
const editor = new Editor();
editor.hass = card.hass;
editor.setConfig({...config, tap_action: {action: 'perform-action', perform_action: 'script.notify'}});
editor._valueChanged({detail: {value: {actions_reviewed: true}}});
assert.equal(editor._config.actions_reviewed, true);
editor._valueChanged({detail: {value: {title: 'New title'}}});
assert.equal(editor._config.actions_reviewed, true);
editor._valueChanged({detail: {value: {hold_action: action}}});
assert.equal(editor._config.actions_reviewed, false);
""")


def test_empty_target_preserves_legacy_destinations_and_rejects_conflicts():
    run_card("""
const sent = [];
card.addEventListener('hass-action', event => sent.push(event.detail.config.tap_action));
card.hass.services = {
  light: {turn_on: {target: {}}},
  persistent_notification: {create: {fields: {message: {required: true}}}},
  example: {update: {fields: {entity_id: {required: true}}}},
};
card.setConfig({...config, actions_reviewed: true});
const legacy = {action: 'call-service', service: 'light.turn_on'};
const modern = {action: 'perform-action', perform_action: 'persistent_notification.create',
  data: {message: 'Check'}, confirmation: {text: 'OK?'}};
for (const action of [modern, ...['entity_id','area_id','device_id','label_id','floor_id'].map(
  key => ({...legacy, service_data: {[key]: key === 'entity_id' ? 'light.one' : 'abc'}}))]) {
  const saved = Object.freeze({...action, target: {}});
  card._runAction(saved);
  assert.deepEqual(sent.splice(0), [action]);
  assert.deepEqual(saved.target, {});
}
for (const fields of [
  {target: {}}, {target: null}, {target: []}, {service_data: {area_id: []}},
  {service_data: {entity_id: 'light.one'}, target: {entity_id: 'light.two'}},
  {service_data: {area_id: 'hall'}, target: {entity_id: 'light.two'}},
  {service: 'example.update', service_data: {entity_id: 'sensor.one'}, target: {entity_id: 'sensor.two'}},
]) {
  card._runAction({...legacy, ...fields});
  assert.equal(card._actionError, 'invalid_action');
  assert.equal(sent.length, 0);
}
""")


def test_empty_gestures_keep_more_info_when_the_editor_changes_the_title():
    run_card("""
const sent = [];
card.addEventListener('hass-action', e => sent.push(e.detail.config[e.detail.action + '_action']));
card.hass.services = {script: {notify: {fields: {}}}};
const tap = {action: 'call-service', service: 'script.notify'};
const Editor = elements.get('smhi-alert-card-editor');
const editor = new Editor();
editor.hass = card.hass;
editor.setConfig({...config, tap_action: tap, hold_action: {}, double_tap_action: {}, actions_reviewed: true});
editor._valueChanged({detail: {value: {title: 'Test', tap_action: {...tap, target: {}}}}});
assert.equal(editor._config.actions_reviewed, true);
card.setConfig(editor._config);
card._gesture('tap');
card._gesture('hold');
card._gesture('double_tap');
assert.deepEqual(sent, [tap, {action: 'more-info'}, {action: 'more-info'}]);
card.setConfig({...config, tap_action: {}, hold_action: {action: 'none'}});
card._gesture('tap');
card._gesture('hold');
assert.equal(sent.length, 4);
assert.deepEqual(sent[3], {action: 'more-info'});
""")


def test_stalled_clock_or_old_snapshot_must_not_say_clear():
    run_card("""
for(const last_checked of ['2026-03-29T01:05:00Z','2026-03-29T01:25:00Z']) {
  const snapshot = show(source([], {last_checked}));
  assert.doesNotMatch(snapshot, /Inga varningar/);
  assert.match(snapshot, /Kontrolltiden/);
  const known = show(source([area], {last_checked}));
  assert.match(known, /Senast kända/);
  assert.doesNotMatch(known, /Pågående/);
}
assert.match(show(source()), /Inga varningar/);
""")
