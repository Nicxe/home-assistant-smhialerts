"""Exercise the shipped alert card's primary and fallback icon URLs."""

from pathlib import Path
import subprocess

CARD_PATH = Path(__file__).parents[1] / "www" / "smhi-alert-card.js"


def test_alert_icons_use_their_module_then_the_dedicated_local_directory() -> None:
    script = """
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

const elements = new Map();
globalThis.customElements = {
  get: name => elements.get(name),
  define: (name, value) => elements.set(name, value),
};
const template = (strings, ...values) => values;
globalThis.window = { LitElement: class {}, litHtml: { html: template, css: template } };
const moduleUrl = pathToFileURL(process.argv[2]);
await import(moduleUrl);
const card = new (elements.get('smhi-alert-card'))();
const cases = [
  [{ code: 'MESSAGE', event: 'brandrisk' }, 'fire.svg'],
  [{ code: 'MESSAGE', event: 'risk för vattenbrist' }, 'waterShortage.svg'],
  [{ code: 'MESSAGE', event: 'höga temperaturer' }, 'temperature.svg'],
  [{ code: 'YELLOW' }, 'yellowWarning.svg'],
  [{ code: 'ORANGE' }, 'orangeWarning.svg'],
  [{ code: 'RED' }, 'redWarning.svg'],
];

for (const [item, filename] of cases) {
  const [primary, onError] = card._iconTemplate(item);
  assert.equal(primary, new URL(filename, moduleUrl).href);
  let source = primary;
  let requests = 0;
  const image = {
    baseURI: 'https://ha.test/dashboard/alerts',
    get src() { return source; },
    set src(value) { source = new URL(value, this.baseURI).href; requests++; },
  };
  onError({ target: image });
  assert.equal(image.src, 'https://ha.test/local/smhi_alerts/' + filename);
  onError({ target: image });
  assert.equal(requests, 1, filename + ' retried its own fallback');
}
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-", str(CARD_PATH)],
        input=script,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
