# Migration Guide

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
