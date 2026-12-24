# ADR-014 — Use weather forecasts issued 48 hours ahead

- **Status:** accepted
- **Date:** 2026-12-24

## Context

The battery (ADR-013) decides on the morning of D-1. A backtest is honest only
if each feature holds the forecast as it was then. Archives usually keep
something else: the Historical Forecast API joins the first hours of every
model run, so its values for D were issued during D.

Open-Meteo's Previous Runs API keeps forecasts by lead time.
`<variable>_previous_day2` is the value forecast 48 hours before the hour.

## Decision

- **Lead time: 48 hours.** For 23:00 on D, a 24-hour lead means a forecast
  issued at 23:00 on D-1, after the auction. The configuration refuses it.
- **Model: `ecmwf_ifs025`.** Probed at Zaragoza from January 2024 to 25 December
  2026:

  | Model | All three variables from (UTC) | Hours missing since |
  |---|---|---|
  | `ecmwf_ifs025` | 2024-03-07 18:00 | 0 |
  | `gfs_seamless` | 2024-02-17 06:00 | 0 |
  | `icon_seamless` | 2024-02-17 12:00 | 35 (April 2026) |
  | `icon_eu` | 2024-02-17 12:00 | 95 (April 2026) |

  Three more weeks of history do not outweigh a single, unblended model.
- **Nine points** for the main wind and solar regions and the two largest
  cities, with the same three variables at each. All nine are complete from the
  same hour. They were chosen from general knowledge of where the capacity is,
  not from a capacity table.
- **An hour missing any variable is not stored.** Nothing is filled in.
- **Append only new or changed values**, like the ENTSO-E tables (ADR-011).

## What the 48 hours really mean

Comparing the values with complete single runs at Zaragoza showed:

1. ECMWF runs every 6 hours, and this data has one step every 3. On those steps
   the value comes from the last run started at least 48 hours before.
2. **The hours between are interpolated, also across two runs.** Over 24 days of
   wind speed, the 21:00 UTC value equalled the 18:00 run of D-2 exactly. The
   23:00 value differed from that run by 1.6 km/h on average, and by 0.25 from a
   straight line towards the next run's 00:00.

So 22:00 and 23:00 UTC carry part of the 00:00 UTC run of D-1. In winter 22:00
UTC is the last local hour of D. That run starts before our decision but takes
hours to be published, so the live job may not see it while the backfill does.

**Rule for the features:** 22:00 and 23:00 UTC take the 21:00 UTC value. Raw
keeps what was published.

## Alternatives considered

- **Historical Forecast API**, as `CLAUDE.md` said. Longer history, but it leaks.
- **Single Runs API**: complete runs, and no interpolation between them. The
  cleanest option, but one request per run instead of one per quarter. The
  fallback if the ledger shows live and backfilled values drifting apart.

## Consequences

- Training cannot start before 2024-03-08.
- The forecasts are older than what a real trader would use, so the model's
  result is conservative.
- Radiation is the mean of the hour *ending* at its timestamp, so the feature for
  10:00-11:00 is the value stamped 11:00.
- Open-Meteo is free for non-commercial use and its data is CC BY 4.0: the app
  must credit it.
