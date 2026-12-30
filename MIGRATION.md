# Migration Guide

## Warning sensors and existing automations

Back up the integration, configuration and dashboard resources together. Keep
the previous package for rollback. Existing entry IDs, device identifiers,
entity IDs, entity unique IDs and user names are retained. The position-based
**config entry** unique ID becomes an opaque identifier. The generated entry
title and default names use the radius instead of the point. Review aliases if
you have several locations with the same radius. A downgrade can lose duplicate
detection for a point. Restore matching metadata from the backup before
creating another entry for that point.

- Check templates, cards and external consumers for `filter_latitude` and
  `filter_longitude`. District mode omits both. For the HA home position use
  the latitude and longitude attributes on `zone.home` if that is the position
  the template actually needs. For a selected point, explicitly enable
  **Expose the exact warning location in sensor attributes** in the integration
  options only if required. The coordinates then become readable by anyone
  who can read the entity. The integration excludes these attributes from
  new Recorder entries. Old entity IDs, history, exports and backups are
  left untouched and may still contain coordinates.
- Existing text states, `messages`, `notice`, local `details`, `description_items`
  and `last_update` remain available. Common descriptions are in
  `alert_description_items` and `alert_details`. Identify a warning by both
  `alert_id` and `warning_area_id` within the entry. Area and time alone
  can match more than one warning.
- The problem binary sensor keeps counting configured messages as before.
  A confirmed positive stays on even when `data_quality` is `partial`.
  Positive counts are then lower bounds. Uncertain counts and the highest
  severity may be null. A partial response with no confirmed positive gives
  `unknown`. An unusable response or failed request gives `unavailable`.
  Only a complete, empty selection clears the alarm. Optional sensors can
  be unavailable briefly during startup while warnings are already usable.
- Use explicit state transitions to avoid treating an attribute update as
  a new alarm. Do not turn missing counts into zero. Decide separately whether
  a recovery to `on` should notify again. A strict `from: "off"` trigger
  omits alerts that first appear on startup or recovery. A strict
  `from: "on"` to `"off"` trigger likewise skips an intervening outage.
  For an all-clear, require both the off state and complete data. Substitute
  your existing entity ID in this condition.

```yaml
conditions:
  - condition: state
    entity_id: binary_sensor.your_smhi_alert
    state: "off"
  - condition: state
    entity_id: binary_sensor.your_smhi_alert
    attribute: data_quality
    state: "complete"
```

A filtered-out item on the dashboard still counts in the sensor. Test a
warning, an outage and recovery before relying on notifications. Review
`tap_action`, `hold_action` and `double_tap_action` in saved cards, especially
targets, confirmation and previously inactive `perform-action` entries.
See [card actions](./README.md#warning-status-and-actions) before enabling them.
Avoid relying on this integration as the sole source of safety information.

## Upgrading an existing integration

SMHI Alerts now copies its card and six SVG icons to `/config/www/smhi_alerts/`.
Your existing dashboard cards use the same card types.

- **UI-managed resources.** At startup the integration migrates its previous module
  URL (`/local/smhi-alert-card.js` or `/smhi_alerts-static/smhi-alert-card.js`)
  to `/local/smhi_alerts/smhi-alert-card.js?v=...`. It manages the version query
  automatically.
- **YAML-managed resources.** In your Lovelace resources, replace the old SMHI
  module URL with `/local/smhi_alerts/smhi-alert-card.js` and keep `type: module`.
  Keep a single entry for the card and reload your dashboard resources.

Hard-refresh the browser and open a dashboard with an SMHI card. Verify that the
card loads and that any warning icons it displays render correctly.

### Cleaning up old files

Earlier releases put the following files directly in `/config/www/`.

- `smhi-alert-card.js`
- `fire.svg`
- `orangeWarning.svg`
- `redWarning.svg`
- `temperature.svg`
- `waterShortage.svg`
- `yellowWarning.svg`

The integration leaves these root copies in place. Other dashboards may use them
and files with the same names may contain your own changes. Spook can continue
to list old icons under `/local/` until you remove unused copies.

1. Check your dashboard resources, YAML and other cards for the old
   `/local/<filename>` URLs. Update references that should use the bundled assets
   to `/local/smhi_alerts/<filename>` and verify them in the browser.
2. Compare each root file with the bundled file from the version that installed
   it. Keep any customized file, any file still in use, and any file whose origin
   you cannot verify.
3. Back up any confirmed unused originals you want to remove, then delete just
   those individual files from the root of `/config/www/`.

## Migrating from the standalone card

1. Install or update `Nicxe/home-assistant-smhialerts` in HACS as type **Integration**.
2. Remove the old `Nicxe/home-assistant-smhialert-card` package from HACS if it is
   still installed. If you added a card resource manually for that package,
   switch to the bundled module as described above.
3. Restart Home Assistant, hard-refresh the browser (Ctrl/Cmd + Shift + R) and
   verify the card on your existing dashboard.

## Release and rollout process
For maintainers, rollout runs through `dev -> beta -> main`.
After merge to `dev`, there is a required manual beta validation pause before promotion to `main`.
