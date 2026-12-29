# Power Market Lens

### When should a battery buy and sell electricity tomorrow?

[![CI](https://github.com/carlosdmv7/power-market-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/carlosdmv7/power-market-lens/actions/workflows/ci.yml)
[![Pipeline](https://github.com/carlosdmv7/power-market-lens/actions/workflows/pipeline.yml/badge.svg)](https://github.com/carlosdmv7/power-market-lens/actions/workflows/pipeline.yml)
[![Data freshness](https://github.com/carlosdmv7/power-market-lens/actions/workflows/freshness.yml/badge.svg)](https://github.com/carlosdmv7/power-market-lens/actions/workflows/freshness.yml)
![Python](https://img.shields.io/badge/python-3.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Live site: [carlosdmv7.github.io/power-market-lens](https://carlosdmv7.github.io/power-market-lens/)**

On 22 September 2026, electricity in Spain cost EUR 3 per MWh at 13:00 and EUR 282 at 20:00.
A battery earns money from that difference: it charges in cheap hours and sells in expensive
ones. The catch is that it must bid **the day before**, when nobody knows the prices.

Every morning this project forecasts tomorrow's prices, plans the hours for a simulated
1 MW / 2 MWh battery, saves the plan before the auction closes at 12:00, and scores it
against the real prices once they are published.

![The plan for one day: when to charge and sell, the expected and real price, and the profit](docs/img/plan.png)

### Does it work?

| Plan | What it does | Share of the maximum profit, 2025–2026 |
|---|---|---|
| **The model** | forecasts prices from weather and recent prices | **95.1%** |
| 7-day average | expects the average of the last seven days | 94.0% |
| Same hour last week | expects last week's prices again | 89.9% |
| Same hours every day | never looks at a price | 87.9% |

The maximum is what the battery would earn if it knew every price in advance. These are 728
backtested days; live plans are counted apart. The model misses prices by far less than the
average (15 against 25 EUR/MWh) but earns only a little more, because a battery needs the
right hours, not the right price.

### What is on the site

| Page | Question it answers |
|---|---|
| The plan | When should the battery charge and sell, what should it earn, and why does the model expect those prices? |
| Does it work? | How much of the maximum did each plan earn, and on which days did it fail? |
| Your battery | What would a battery of another size, or in another country, earn in a year? |
| Europe map | Why does the same hour cost EUR 8 in one country and EUR 195 in another? |
| How it works | What is the method, what does it leave out and what is it built with? |

"Power Market Lens" is the name because the battery is a lens on the market: to plan it
well you need prices, weather, neighbours and flows, and its profit says whether you
understood them.

```bash
cd web && npm ci && npm run sample && npm run dev   # with a sample of real data, no token
```

---

## What it refuses to pretend

- **Prices are shown as published, out-of-range values included.** Values outside the SDAC
  harmonised limits in force on their delivery day are flagged in the warehouse and on the
  page, never dropped. The limits come from a dated seed, because the floor moved from
  −500 to −600 €/MWh for delivery from 29 May 2026.
- **An hour is a local hour.** Spanish days have 23, 24 or 25 hours. Keys are UTC, local
  dates and hours are derived explicitly, and the completeness tests know how long each day
  is. On the 25-hour day the charts draw the repeated 02:00 as the mean of its two hours,
  never their sum; the warehouse keeps both.
- **Missing data stays missing.** ENTSO-E never published generation for Spain after the
  Iberian blackout of 28 April 2025, nor for a few French hours. Those days are listed, with
  their cause, in a seed the completeness test reads; any other gap still fails the pipeline
  ([ADR-006](docs/adr/0006-known-source-gaps.md)).
- **Since October 2025 the market clears every 15 minutes.** The hourly price is the mean
  of the hour's quarter-hours, and the page says so. Raw and staging keep the native
  resolution.
- **Generation is reported after the fact; prices are set a day ahead.** The page shows
  where the generation data stops instead of stretching one chart to fit the other.
- **Five colours, not fifteen.** ENTSO-E reports about fifteen production types for Spain.
  The chart groups them into five so each stays distinguishable, and says which types share
  the "hydro & other" band.

---

# How it's built

```mermaid
flowchart LR
    E["ENTSO-E<br/>Transparency Platform"] -->|"XML, 30-day chunks,<br/>backoff on 429/5xx"| I["Python ingest<br/>(Pydantic rows)"]
    I -->|append-only| R[("raw<br/>MotherDuck")]
    R --> S["dbt staging<br/>latest load wins"]
    S --> N["dbt intermediate<br/>hourly roll-up"]
    N --> M[("marts<br/>UTC keys + local time")]
    W["Open-Meteo<br/>forecasts issued 48 h ahead"] --> I
    M --> F["LightGBM<br/>tomorrow's prices"]
    F --> O["SciPy<br/>best schedule"]
    O -->|"plan saved before 12:00"| R
    M --> A["Static Next.js site<br/>GitHub Pages"]
    P["Prefect flow, run daily<br/>by GitHub Actions"] -.orchestrates.-> I
    P -.-> S
```

| Layer | Tool | Why this one |
|---|---|---|
| Source | ENTSO-E Transparency Platform via `entsoe-py`'s raw client | Free, and the official pan-European source. The XML is parsed here, so curve types and gaps are handled explicitly. |
| Warehouse | MotherDuck (DuckDB), `power_dev` and `power_prod` | Free tier, serverless, the same SQL locally and in the cloud ([ADR-001](docs/adr/0001-motherduck-over-bigquery.md)) |
| Transform | dbt-duckdb: staging → intermediate → marts | Tested, documented SQL with lineage |
| Orchestration | Prefect flows, executed by a GitHub Actions workflow | Run history and retries without a paid worker, and without spending the free tier's deployment quota ([ADR-002](docs/adr/0002-prefect-flows-run-by-github-actions.md)) |
| Forecast | LightGBM, SHAP | Learns from little data, trains in seconds and explains each price ([ADR-014](docs/adr/0014-weather-known-before-the-auction.md)) |
| Plan | SciPy `milp` | The exact best schedule for the prices expected, the same for every plan compared ([ADR-013](docs/adr/0013-a-virtual-battery-first.md)) |
| Site | Next.js, exported as static files to GitHub Pages | No server, database or token behind it, so it stays up when the pipeline fails ([ADR-015](docs/adr/0015-a-static-site-instead-of-streamlit.md)) |
| Quality | ruff, sqlfluff, pytest, dbt data and unit tests, pre-commit | One gate locally (`make check`) and in CI |

### Decisions worth defending

- **Raw is append-only.** Every run re-pulls the last 7 days to pick up publisher
  revisions, and staging keeps the latest load of each interval. A load stores a point
  again only when its value changed, because ENTSO-E's document ids change on every
  request even when the data does not
  ([ADR-011](docs/adr/0011-append-only-what-changed.md)). Re-running a load changes
  nothing downstream.
- **Time is handled in one place.** UTC keys, and a single macro for local columns with
  explicit `AT TIME ZONE`. Every dbt target pins the session to UTC, because MotherDuck
  otherwise inherits the machine's zone (Madrid on a laptop, UTC on a runner)
  ([ADR-003](docs/adr/0003-time-dst-and-resolution.md)).
- **The parsers are tested against real responses.** The tests use recorded ENTSO-E
  responses: the 25-hour autumn day of 2025, where 91 published points expand to 100
  quarter-hours; the 23-hour spring day of 2026, with negative prices; and every Spanish
  production type. No test touches the network; `make record-fixtures` re-records them.
- **Prod has exactly one writer.** The Pipeline workflow refuses to run on any ref but
  `main`. CI builds every pull request in its own `ci_*` schemas. The history since
  January 2024 was backfilled through the same workflow, one quarter per run, so the
  backfill and the daily load share one code path.
- **Unusual hours, not a blackout probability.** Hotelling T² and Q over nine variables
  per zone (load, its forecast error, generation by group, net imports, price) flag the
  hours furthest from the previous four weeks, and name the variables responsible. On
  11 November 2026 it points at Red Eléctrica's load forecast, 8% too high all morning. A
  blackout probability was rejected on evidence: the same method finds nothing unusual
  in the hours before the Iberian blackout of 28 April 2025
  ([ADR-008](docs/adr/0008-unusual-system-conditions-monitor.md)).

### Data quality

Each build runs 189 dbt nodes: seeds, models, data tests and unit tests. Among them:

- complete local days per zone, at 23, 24 or 25 hours (92, 96 or 100 quarter-hours), except
  the source gaps listed in a seed. For measured data, days still inside the 7-day re-pull
  window only warn, because a TSO can publish an hour late; older days fail;
- `unique` and `not_null` on every key, and a check that the SDAC limits seed is contiguous
  and non-overlapping;
- unit tests for both DST changes, for staging's deduplication, and for picking the finest
  resolution an hour was published in.

After every daily build, `dbt source freshness` checks the newest interval ENTSO-E has
delivered. A run that succeeds but brings nothing new turns the pipeline red once the data
is 36 hours old, and logs a warning after 12.

### Metrics, defined once

The headline metrics live in a MetricFlow semantic layer
([`transform/models/semantic/`](transform/models/semantic/_semantic__models.yml)):
average day-ahead price, price spread, hours at or below zero, production, renewable and
low-carbon share, and carbon intensity. Any of them can be queried at any grain and by any
zone attribute:

```bash
cd transform
uv run --env-file ../.env dbt parse  # once: writes the manifest mf reads
uv run --env-file ../.env mf query --metrics renewable_share,carbon_intensity_g_per_kwh \
  --group-by metric_time__month,zone__country_name \
  --where "{{ TimeDimension('metric_time', 'day') }} between '2026-09-01' and '2026-09-30'"
```

Filter dates with `--where` on the day, as above, not with `--start-time` / `--end-time`.
MetricFlow 0.15 cuts the end time to midnight, so `--end-time 2026-09-30` silently drops 23
of September's 720 hours, and `2026-10-01` adds one of October's.

Shares and intensities are ratios of sums, weighted by production, never averages of
hourly ratios. For Spain in September 2026 the difference is visible: renewables were
52.6% of production, while the mean of the hourly shares is 49.1%, because a quiet night
counts as much as a busy afternoon. `metric_time` is UTC.

### When it breaks

In November 2026 an expired ENTSO-E token left prod stale for eight days without one red
run: every run retried until its job timeout, and GitHub reports a timed-out job as
"cancelled", not failed. What changed
([ADR-007](docs/adr/0007-alerting-and-the-freshness-watchdog.md)):

- A rejected token (HTTP 401 or 403) stops the run at the first request, in seconds, with a
  message that names the secret to renew.
- The working steps carry their own timeout, so a hung run ends red instead of cancelled,
  and any run that does not succeed opens a `pipeline-incident` issue.
- A separate **Data freshness** workflow asks the marts, on its own schedule, whether every
  zone has prices for today. It does not depend on the pipeline having run, and its badge
  is at the top of this page.

What to do when any of these fire is in the [runbook](docs/runbook.md).

### Cost and limits

Everything runs on free tiers. Measured on 2026-11-15:

| Service | Free allowance | This project |
|---|---|---|
| MotherDuck | 10 GB storage, 10 hours of compute a month, per account | `power_prod` 560 MiB, `power_dev` 24 MiB. Compute is shared with my other projects, and the free plan does not break it down per database. |
| GitHub Actions | Unmetered standard runners for public repositories | About two full Pipeline runs a day of 7 to 23 minutes, two freshness checks, CI per pull request |
| Prefect Cloud | Free tier, a small deployment quota shared across projects | Run history only; zero deployments (ADR-002) |
| GitHub Pages | Free for public repositories | A static site of a few MB |

What grows is raw, and compute is the limit that binds first. MotherDuck reported
its daily compute limit on 2026-11-15 and 2026-11-16. The account is shared, so
that is everything run that day, not this pipeline alone, and past the limit
queries slow down: a build that took 39 minutes of node time at the limit took 5.7
the same evening without it. Until 2026-11-16 every run re-pulled seven days and
appended all of it, nearly all copies of points already stored. Raw generation
held 17.5 million rows for 3.6 million hourly mart rows, and staging ranks all of
them on every build. Since [ADR-011](docs/adr/0011-append-only-what-changed.md) a
run appends only new and revised points: 23,070 rows on its first prod run,
against 163,786 the night before. The copies already stored stay until
someone decides to remove them.

## Quickstart

```bash
make install       # uv sync, .env from .env.example, pre-commit hooks, dbt deps
make check         # ruff + sqlfluff + pytest, the same gate CI runs
```

Loading data needs a free [ENTSO-E API token](https://transparency.entsoe.eu/) and a
[MotherDuck](https://motherduck.com/) token in `.env`:

```bash
make backfill START=2026-07-21 END=2026-10-20   # into power_dev, then dbt build
make app WAREHOUSE_PATH=md:power_dev
```

Requires [uv](https://docs.astral.sh/uv/). `make help` lists every command.

## Project layout

```text
src/power_market_lens/   config, zones, ENTSO-E ingest, Prefect flows
transform/               dbt project: seeds, staging → intermediate → marts, tests
web/                     The public site: Next.js, static; the battery solved in the browser
app/                     The first app, in Streamlit; it goes once the site has run for two weeks:
                         router, pages (views/), charts, map shapes (assets/)
scripts/                 re-recording the ENTSO-E test fixtures; building the map shapes
tests/                   pytest, mirroring src/ and app/, with recorded API fixtures
docs/adr/                architecture decision records
```

## Roadmap

| Phase | Scope |
|---|---|
| 0 (done) | Foundations, and a Spain-only slice: day-ahead prices and generation, loaded daily |
| 1 (done) | All bidding zones, load, cross-border flows, technology mapping and emission factors, a 2–3 year backfill; map and zone-mix pages ([summary](docs/phase-1-summary.md)) |
| **2 (closing)** | Household price composition from Eurostat (done: the Households page); MetricFlow metrics: renewable share, carbon intensity, average price, spread (in review); the Spanish PVPC from ESIOS (deferred: it needs an API token). **Exit criterion: two weeks without anyone touching the pipeline** |
| 3 (in progress) | Done: the day-ahead forecast for Spain, its backtest, the battery and the site. Left: a live record, and formal prediction intervals. The monitor of unusual system conditions planned here ([ADR-008](docs/adr/0008-unusual-system-conditions-monitor.md)) was built ahead of the phase and is on the zone page |
| 4 | Slim CI with deferral to the prod manifest, dbt docs on GitHub Pages, a case study |

## Limitations

- The battery is simulated: it never moves the price, and fees, taxes and its own cost are
  left out. Its profit measures the forecast; it is not an investment case.
- Generation is ENTSO-E's actual generation per type, as reported by the TSO. It can arrive
  late and be revised, which is why every run re-pulls a week.
- Carbon intensity is production-based and uses IPCC AR5 lifecycle medians. AR5 has no
  lignite row, so lignite takes the hard-coal factor and Germany's intensity is understated;
  the mart reports how much of each hour rests on that proxy
  ([ADR-004](docs/adr/0004-technology-mapping-and-emission-factors.md)).
- Load is the TSO's own definition. The Netherlands' day-ahead forecast runs about 15% above
  its reported actual load: a difference in what is counted, not a forecast error, and the
  page says so.
- Flows are physical, not commercial schedules, and a few borders have hours the TSOs never
  published; those are reported as warnings, not filled.
- GitHub starts the scheduled pipeline hours after the cron time on most days, so tomorrow's
  prices usually appear in the evening rather than at 13:00.

## License

MIT, see [LICENSE](LICENSE).
