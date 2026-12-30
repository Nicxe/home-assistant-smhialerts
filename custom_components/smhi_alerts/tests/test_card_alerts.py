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
const area = {alert_id: 6, warning_area_id: 54};
card.hass = {states: {}, language: 'sv'};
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


def test_action_links_require_safe_urls_and_confirmation() -> None:
    run_card("""
const opened = [];
window.open = (...args) => opened.push(args);
for (const url_path of ['javascript:void(0)', 'data:text/plain,foo', 'https://user:pass@test/']) {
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
