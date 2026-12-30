# SMHI Alerts

[![GitHub Sponsors](https://img.shields.io/badge/Support-GitHub%20Sponsors-30363d?logo=github)](https://github.com/sponsors/Nicxe) [![Buy me a Coffee](https://img.shields.io/badge/Alternative-Buy%20me%20a%20coffee-fdd734?logo=buy-me-a-coffee)](https://buymeacoffee.com/niklasv) ![GitHub Release](https://img.shields.io/github/v/release/nicxe/home-assistant-smhialerts) ![GitHub Downloads (all assets, latest release)](https://img.shields.io/github/downloads/nicxe/home-assistant-smhialerts/latest/total)

## Overview
SMHI Alerts brings weather warnings and risk messages from the Swedish Meteorological and Hydrological Institute (SMHI) into Home Assistant.

This repository now contains both:
- The Home Assistant integration (`smhi_alerts`)
- Seven independent Lovelace cards for official alerts, fire risk, thunderstorm probability, winter weather, wind gusts, precipitation and past weather analysis (bundled in `smhi-alert-card.js`)

**Upgrading an existing installation?** Review the [changes to location attributes,
automation states and card actions](./MIGRATION.md#warning-sensors-and-existing-automations)
before updating. Keep a backup of your configuration and card resources.

## Installation

### Integration with HACS (recommended)
[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Nicxe&repository=home-assistant-smhialerts&category=integration)

You can also add the repository manually in HACS as type **Integration**.

### Integration without HACS
1. Download `smhi_alerts.zip` from the [latest release](https://github.com/Nicxe/home-assistant-smhialerts/releases).
2. Extract the archive and place the `smhi_alerts` folder in `config/custom_components/`.
3. Restart Home Assistant.

### Dashboard card installation
All seven cards are bundled with this integration and use the same resource.

When the integration starts, it copies `smhi-alert-card.js` and its six SVG icons to
`config/www/smhi_alerts/`. For dashboards with UI-managed resources, it registers
the versioned JavaScript module at `/local/smhi_alerts/smhi-alert-card.js?v=...`
and updates the previous resource URL on upgrade.

After installing or updating, refresh the browser. If you manage resources in YAML
or have old copies directly in `config/www/`, see the [migration guide](./MIGRATION.md).

## Card usage
1. Open your dashboard.
2. Select **Edit dashboard**.
3. Add a new card.
4. Choose the SMHI card for the data source you want to display.
5. Select the sensor for that card in its visual editor.

Manual card types:
- `custom:smhi-alert-card` — official SMHI warnings and messages
- `custom:smhi-fire-risk-card` — local fire risk and daily forecasts
- `custom:smhi-thunder-card` — local thunderstorm probability and forecast times
- `custom:smhi-winter-card` — local precipitation type, frozen precipitation probability and temperature, with optional observed snow depth
- `custom:smhi-wind-card` — next wind gust and highest forecast gust in the next 24 hours
- `custom:smhi-precipitation-card` — precipitation probability and amounts for complete source intervals
- `custom:smhi-analysis-card` — past precipitation and snow amount changes from SMHI weather analysis

### Warning status and actions

Choose the issued-warning sensor for the correct integration entry. Filters and
the item limit only affect this card. **Show all** temporarily reveals hidden
items without changing the sensor, automations or saved dashboard. A warning
can remain in the feed after its approximate end. Check the
[official SMHI warnings](https://www.smhi.se/vader/prognoser-och-varningar/varningar-och-meddelanden)
when the card reports a connection, quality or timing problem.

The card displays when HA last received a response body and when it last
successfully checked the feed. A successful conditional check can update the
second time without changing the first. Neither time is the warning's publication
time. A ten-minute gap or a clock more than five minutes ahead of the browser
triggers an outdated-data message. This check is local to the display. Data can
be delayed even when these times look recent.

Older `call-service` actions keep their `service_data`. Use either `data` or
`service_data` and specify the intended target. Home Assistant handles service
confirmation. Review previously inactive `perform-action` settings in the editor
before enabling them. For YAML, review **all three gestures** before setting
`actions_reviewed: true`. Review again after any manual change to the YAML.
An empty `target: {}` leaves the destination in the service data intact.
Conflicting destinations are rejected. A saved empty gesture (`{}`) opens
more info. An omitted hold or double-tap action inherits the tap action.
Set `action: none` to disable a gesture.
Saved URL actions still support HTTP links to local services. Prefer HTTPS
for external links. Dashboard navigation stays on the Home Assistant origin.

### Map configuration
Before enabling a map, choose a tile service you trust. It can receive your IP
address, the origin and the viewed map area. Avoid private keys in tile URLs.
Custom attribution is shown as plain text. A same-origin tile server is supported.
The card can load Lit 3.1.0 from unpkg when HA does not expose it globally.
Maps also use Leaflet 1.9.4 from unpkg. Blocking these resources may prevent
the cards or maps from loading.

Enable **Show map (geometry)** in the card editor to display the affected warning area. The integration option **Include geometry (map polygons)** must also be enabled for the selected SMHI Alerts entry.

The card uses OpenStreetMap by default and includes the required attribution. The following optional settings are available when you want to use another XYZ tile provider:

- **Custom map tile URL**: HTTPS or same-origin URL containing `{z}`, `{x}`, and `{y}`
- **Custom map tile attribution**: attribution required by the selected provider
- **Map tile maximum zoom**: highest supported zoom level, from `0` to `22` (default `18`)

Both a custom tile URL and its attribution must be provided together. You can leave these fields empty to continue using the default OpenStreetMap tiles.

### Manual fallback (if needed)
Normally no manual Lovelace resource setup is required.

If your dashboard does not load the card automatically, check its resources for
`/local/smhi_alerts/smhi-alert-card.js`. Update the existing SMHI resource if it
uses an older URL, or add this URL as a **JavaScript Module** if the entry is missing.

## Configuration
To add the integration, use this button:

<p>
  <a href="https://my.home-assistant.io/redirect/config_flow_start?domain=smhi_alerts" class="my badge" target="_blank">
    <img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Add SMHI Alerts to Home Assistant">
  </a>
</p>

If needed, add it manually via **Settings > Devices & Services > Add Integration**.

> [!WARNING]
> It is not recommended to select all districts, as this may generate large sensor attributes and impact recorder/storage performance.

### Location and support data

The national warning feed is filtered locally. District mode never publishes
the filter coordinates. Coordinate mode only includes them after explicit opt-in.
Each enabled point forecast or analysis sends the chosen latitude and longitude
to SMHI with six decimal places and can expose a nearby model grid point in HA.
Snow depth uses the selected station. Distance from home is calculated locally.

For support, inspect the integration diagnostics and share only the relevant
fields from `data`. HA adds other sections, including internal identifiers in
`setup_times`. Redact old entity IDs, locations, logs, screenshots, map URLs,
keys and installation identifiers before sharing anything.

### Optional local fire risk

Open **Settings > Devices & Services > SMHI Alerts > Configure**. Enable
**Enable local fire risk forecasts** and confirm the **Fire risk location (map)** on its separate
map. This point is independent of the district or radius used for official
warnings. SMHI provides useful fire risk data for land and inland waters in Sweden;
coverage and seasonal availability vary by parameter.

The option adds three sensors to the existing device:

| Sensor | Daily forecast |
| --- | --- |
| Forest fire risk | SMHI's forest fire classification, from very low to extreme (5E) |
| Grass fire risk | Low to very high risk, or SMHI's explicit snow-covered / grass fire season over classifications |
| Forest fuel drying | Forest fuel conditions, from very wet to extremely dry (5E) |

These are **local model forecasts**, separate from issued SMHI warnings and
messages. They describe the selected day, not an observed fire or a legal burning
ban. They do not alter the existing alert sensor, active binary sensor, warning
counts or severity. The feature is off by default and needs no API key.

Add **SMHI Fire Risk Card** from the dashboard card picker and choose any of the
three fire risk sensors. This standalone card shows today's forest fire risk,
grass fire risk and fuel drying, with expandable daily forecasts. It needs only
a fire risk sensor and can be used without a warning card or thunder card.

```yaml
type: custom:smhi-fire-risk-card
entity: sensor.your_forest_fire_risk
```

The forecast covers today and up to five following days, selected using the
calendar in Sweden (including daylight saving time). The integration checks for
a newly approved forecast every 30 minutes and reuses cached point data when the
approval time is unchanged. Today's values change at Swedish midnight without
another download. Forecasts approved more than 18 hours ago become unavailable;
temporary API failures also make the fire sensors unavailable while official
warnings keep working. A missing individual class is `unknown`, never zero or
"no risk". SMHI's `-1` value does not reliably distinguish missing data from
seasonal absence.

The sensors expose `raw_class`, `forecast_date`, `valid_time`, `approved_time`,
`reference_time`, `current`, `forecast`, and the returned grid point. Forest risk
and fuel drying raw class `6` are displayed as **5E**. Grass fire uses its own
classification. Large `current` and `forecast` attributes are excluded from
recorder history. Entity IDs remain stable when the point changes or the option
is turned off and on. Turning the feature off stops its downloads; remove the
fire risk card if you no longer want to display it.

Source: [SMHI daily fire risk API](https://opendata.smhi.se/metfcst/fwif/introduction),
[parameter definitions](https://opendata.smhi.se/metfcst/fwif/parameters),
[forecast publication times](https://opendata.smhi.se/metfcst/fwif/approved_time).

### Optional local thunderstorm probability

Open **Settings > Devices & Services > SMHI Alerts > Configure**. Enable
**Enable local thunderstorm probability** and confirm its separate location on
the map. The feature is off by default, needs no API key, and can be enabled
independently of local fire risk. The selected point is independent of the
district and radius used for official warnings.

The **Thunderstorm probability** sensor reports SMHI's percentage at the **next
forecast time**, identified by its `valid_time` attribute. This is a forecast
valid at that time, not a measured lightning strike, a probability accumulated
over the coming hour, or an issued thunderstorm warning. A value of `0` is a
valid forecast; a missing probability remains `unknown`.

Add **SMHI Thunder Card** from the dashboard card picker and select the
**Thunderstorm probability** sensor. This standalone card shows the percentage
with its exact forecast time and an expandable list for the next 48 hours.
It needs only its own sensor and can be used without a warning card or fire risk
card. The forecast list scrolls when long and keeps every available forecast time.

```yaml
type: custom:smhi-thunder-card
entity: sensor.your_thunderstorm_probability
```

All forecast cards have a visual editor with **Sensor**, **Title**, **Show forecast**
and **Expand forecast by default**. These optional settings are also available in
YAML as `title`, `show_forecast` (default `true`) and `forecast_expanded` (default
`false`). Card text follows the Home Assistant display language, with Swedish
and English translations. Times follow the user's Home Assistant profile,
including 12-hour, 24-hour, language-based or system-locale clock format and
local or server time zone. Missing data stays visibly unavailable or unknown.

If you previously added `fire_risk_entity` or `thunder_probability_entity` to
`custom:smhi-alert-card`, move each sensor to the `entity` setting of its own card
using the examples above, then remove the old fields. Local forecasts are no
longer rendered inside the alert card. The existing warning card configuration
continues to control issued warnings and messages, including official fire risk
messages and thunderstorm warnings. No additional dashboard resource is needed.

The integration uses SMHI's SNOW point forecast, checks `createdtime` every
15 minutes, and reuses point data while the source creation time is unchanged.
The next forecast time advances locally when a forecast timestamp is reached,
without requiring another download. Source data two hours old or older is
unavailable; API failures also affect only this source. Changing the location
or disabling and re-enabling the option preserves the sensor's unique ID.

Attributes include `created_time`, `reference_time`, `valid_time`, `current`,
`forecast`, `probability_unit`, the returned grid point and `data_source_url`.
Each forecast item contains `valid_time` and `probability`. Missing values are
retained at their forecast time rather than replaced by another period. The
large `current` and `forecast` attributes are excluded from recorder history.
No observation state class or long-term measurement statistics are assigned to
this predicted value.

Source: [SMHI SNOW point forecasts](https://opendata.smhi.se/metfcst/snow1gv1/get_point_forecast),
[parameter definitions](https://opendata.smhi.se/metfcst/snow1gv1/parameters).

### Optional local winter forecasts

Open **Settings > Devices & Services > SMHI Alerts > Configure**. Enable
**Enable local winter forecasts** and confirm **Winter forecast location (map)**.
The feature is off by default and needs no API key. Its location is independent
of the warning district or radius, fire risk point and thunderstorm point.

The option adds three sensors to the existing device:

| Sensor | Value |
| --- | --- |
| Winter precipitation type | SMHI's predicted type, including snow, wet snow, rain and snow, freezing rain and freezing drizzle |
| Frozen precipitation probability | SMHI's probability of frozen precipitation, converted from a fraction to percent |
| Winter forecast temperature | SMHI's air temperature at 2 metres height, in °C |

All three describe the **next forecast time**, identified by `valid_time`, and
include the following 48 hours of available forecast times. They are local model
forecasts, not measured snow depth, a road condition assessment or issued
warnings. A forecast of freezing rain is distinct from the broader probability
of frozen precipitation. This feature does not change warning severity, counts
or the active warning binary sensor.

Add **SMHI Winter Card** from the dashboard card picker and select any of the
three winter sensors. This standalone card shows the three values with their
exact forecast time and an expandable forecast list. It can be used independently
of the other cards and requires no additional dashboard resource.

```yaml
type: custom:smhi-winter-card
entity: sensor.your_winter_precipitation_type
```

The card supports `title`, `show_forecast` (default `true`) and
`forecast_expanded` (default `false`), also available in its visual editor. Card
text follows the Home Assistant display language, with Swedish and English
translations, and forecast times follow the user's time and time zone preferences.

The integration checks SNOW's `createdtime` every 15 minutes and reuses cached
point data while its creation time is unchanged. When winter and thunderstorm
forecasts use the same point in an entry, they share the point download and
cache. Different points retain independent data. The next forecast time advances
locally without another download. Source data two hours old or older is
unavailable; an API failure affects the local forecast source while official
warnings continue working. Turning the option off stops its downloads unless
the same source is still needed by thunderstorm probability. Sensor unique IDs
remain stable when the location changes or the option is disabled and re-enabled.

Missing or invalid values remain `unknown`, while zero temperature, zero
probability and the explicit **No precipitation** type remain valid. Attributes
include `created_time`, `reference_time`, `valid_time`, `current`, `forecast`, the
returned grid point and `data_source_url`. Each forecast item contains
`valid_time`, `precipitation_type`, `precipitation_type_code`, `frozen_probability`
and `temperature`. The large `current` and `forecast` attributes are excluded
from recorder history. Forecast values do not receive an observation state class
or long-term measurement statistics.

Source: [SMHI SNOW point forecasts](https://opendata.smhi.se/metfcst/snow1gv1/get_point_forecast),
[parameter definitions](https://opendata.smhi.se/metfcst/snow1gv1/parameters).

### Optional observed snow depth

Open **Settings > Devices & Services > SMHI Alerts > Configure** and enable
**Enable observed snow depth**. The next step lists station and observation
source combinations, ordered by distance from the Home Assistant home location.
Each label shows the station name, distance and SMHI's source description. You
must explicitly select and confirm a source; the integration never chooses the
nearest station automatically.

SMHI provides two observation sources:

| Source | Catalogue description |
| --- | --- |
| 8 | One observation per day at 06 UTC |
| 52 | Minute observations; individual stations may report less often |

The station catalogues can contain the same stations for both sources. When you
confirm a selection, the integration checks that selected station and source
for a recent, correctly identified observation. It does not probe every station
or silently switch to a different station or source. If a source has no recent
data, the form lets you choose another source or retry. Existing settings stay
unchanged until the selection succeeds.

The **Observed snow depth** sensor reports approved measured depth in **cm**.
It describes the selected station, which may be far from home, not a measurement
at the home's exact location or a forecast. Attributes include `station_name`,
`station_id`, `distance_km`, `parameter`, `source_url`, `observation_time`,
`expires_at`, `quality`, `snow_cover` and `stale`. Actual observation time, rather
than the API metadata update time, controls freshness. Source 52 therefore does
not guarantee that a particular station has a measurement every minute.

Approved zero remains **0 cm**. The special values for trace or patchy snow are
shown as unknown numeric depth with `snow_cover` set to `trace` or `patchy`.
Suspect or unchecked values retain their quality flag and remain unknown numeric
depth. The integration checks the selected source every 30 minutes. Observations
36 hours old or older become unavailable, and the card can still show their
station and timestamp as stale. A source failure affects the observation sensor
without changing local forecasts or official warnings.

To change the selected station later, enable **Choose another snow depth station**
in the integration options. Saving unrelated settings leaves the existing source
in place without fetching the station catalogue. Disabling snow depth stops its
requests while preserving the station choice, and re-enabling asks you to confirm
that choice. The sensor's unique ID stays stable when the station changes.

The winter card can show this observation separately from its forecast values by
setting the optional **Snow depth sensor** in its visual editor:

```yaml
type: custom:smhi-winter-card
entity: sensor.your_winter_precipitation_type
snow_depth_entity: sensor.your_observed_snow_depth
```

Source: [SMHI observation API](https://opendata.smhi.se/metobs/),
[daily snow depth](https://opendata-download-metobs.smhi.se/api/version/latest/parameter/8.json),
[minute snow depth](https://opendata-download-metobs.smhi.se/api/version/latest/parameter/52.json).

### Optional wind gust forecasts

Enable **Enable local wind gust forecasts** in the integration options and
confirm **Wind forecast location (map)**. The two sensors show the next forecast
gust and the highest forecast gust at SMHI's actual forecast times in the next
24 hours. The maximum is unknown when source coverage or any required value is
missing; it is not calculated from a partial day. The near-term completeness
check requires hourly coverage. No value is interpolated between forecast times.

The standalone **SMHI Wind Card** accepts either wind sensor and shows the next
value, the 24-hour maximum with its timestamp, and an expandable 48-hour list.
Wind values are forecasts, not measured wind or official warnings.

```yaml
type: custom:smhi-wind-card
entity: sensor.your_wind_gust_forecast
```

### Optional precipitation forecasts

Enable **Enable local precipitation forecasts** and confirm its separate map
point. The two sensors report the probability of at least 0.1 mm precipitation
and the expected amount in SMHI's **entire stated interval**. The amount uses
SMHI's ensemble mean and is a water-equivalent amount in mm, including when the
predicted precipitation is snow. It is not an estimate of snow depth.

Each current or forecast record includes `interval_start` and `valid_time`.
Intervals can last 1, 3, 6 or 12 hours; a 6-hour amount must not be read as mm per
hour or as the amount remaining from now. Missing or invalid interval bounds
leave the affected values unknown. The integration does not prorate intervals,
sum overlapping periods or infer dry weather from missing data.

The **SMHI Precipitation Card** displays both interval endpoints, probability
and amount, with an expandable 48-hour list. Select either precipitation sensor.

```yaml
type: custom:smhi-precipitation-card
entity: sensor.your_precipitation_probability
```

Thunder, winter, wind and precipitation forecasts each have an independent map
point and are off by default. Enabled sources with the same point share a single
SNOW download containing only the parameters they need. Creation time is checked
every 15 minutes; cached data is reused while unchanged. Data at least two hours
old is unavailable, and forecast selection advances locally at actual forecast
times. Forecast attributes are excluded from recorder history and predicted
values have no measurement state class.

Source: [SMHI SNOW point forecasts](https://opendata.smhi.se/metfcst/snow1gv1/get_point_forecast),
[parameter definitions](https://opendata.smhi.se/metfcst/snow1gv1/parameters).

### Optional local weather analysis

Enable **Enable local weather analysis** and confirm **Weather analysis location
(map)**. Two sensors show SMHI's analysed precipitation and snow amount change
for the latest analysed hour. This describes a period already in the past; the
latest analysis can lag current time. Snow amount change is not total snow depth
or a measured snow-depth observation. Negative snow changes are retained when
provided by the source, rather than converted to zero.

The **SMHI Analysis Card** shows the latest analysed hour and up to 24 hours of
history, newest first. Either analysis sensor can supply the card.

```yaml
type: custom:smhi-analysis-card
entity: sensor.your_analysed_precipitation_last_hour
```

This source uses MESAN version 3 and is independent of SNOW forecasts and station
observations. The integration checks for updates every 30 minutes, caches
unchanged creation times and considers source data at least three hours old
unavailable. These are integration freshness policies, not a guarantee of SMHI
publication times. Source failures do not change official warnings or other
sources. Missing data remains unknown, and the rolling hourly analysis values
are not cumulative totals. The large history/current attributes are excluded
from recorder history and are not assigned measurement statistics.

Source: [SMHI MESAN point analyses](https://opendata.smhi.se/metanalys/mesan2gv3/get_point_analysis),
[parameter definitions](https://opendata.smhi.se/metanalys/mesan2gv3/parameters).

### Development checks

Use Python 3.14.2 or later in the 3.14 series and Node.js 22 or newer.
Install `requirements-test.txt` in a fresh virtual environment. The official
`pytest-homeassistant` plugin loads automatically.

```sh
python -m pytest -q
ruff check custom_components/smhi_alerts conftest.py
ruff format --check custom_components/smhi_alerts conftest.py
node --input-type=module --check < custom_components/smhi_alerts/www/smhi-alert-card.js
```

The regression suite mocks external requests and includes real Home Assistant
config-entry setup, options, reload and unload, API parsing/cache failures and
card behavior. The tests use Home Assistant 2026.12.2 and check that
`orjson` imports resolve to `meteorjson`. Verify runtime behavior separately
on the target Home Assistant version.

## Release assets and versioning
See the [validation and branch safeguards](./docs/p1-ci.md) for the release workflow.

Each GitHub release in this repository publishes:
- `smhi_alerts.zip` for integration installation

The bundled alert card and its assets are included inside `smhi_alerts.zip`.

## Migration from the old card repository
If you previously used `Nicxe/home-assistant-smhialert-card`, see [MIGRATION.md](./MIGRATION.md).

## Usage screenshot
<img width="482" height="520" alt="smhi_alert_screenshot" src="https://github.com/user-attachments/assets/13b65017-d315-48ae-9934-9ed8537163fa" />
