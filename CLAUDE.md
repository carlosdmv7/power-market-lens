# Power Market Lens

## Goal
Portfolio project that answers one question: when should a battery buy and sell electricity in Spain tomorrow, and what would it earn? Each day it forecasts the day-ahead prices, plans a simulated battery before the auction closes and scores the plan against the real prices. The data for twelve European bidding zones (ES, PT, FR, DE-LU, NL, IT zones) supports and explains that answer. Foundations matter more than features, and a page or chart that does not help answer the question does not ship.

## Questions the project answers
1. Generation mix per bidding zone (by technology), renewable share and carbon intensity (production-based).
2. Drivers of day-ahead prices (load, wind/solar, cross-border flows, gas) as seen by the forecasting model (SHAP). Framed as model drivers, not causal proof.
3. Household price composition across countries (energy, network, taxes/levies, VAT) from Eurostat, plus the daily Spanish PVPC breakdown from ESIOS. National policies appear only as chart annotations.
4. A price map with cross-border flows, and a day-ahead price forecast for Spain with prediction intervals vs actuals.
5. Which hours were statistically unusual for a zone's power system, and which variables made them so (PCA, Hotelling T² and Q; ADR-008). Never presented as a blackout probability or a security assessment.

## Non-goals for v1
Intraday or real-time markets, modelling national subsidies, any AI assistant (see section 4 of the kickoff).

## Working mode
- I am building this to learn and to defend every line in interviews. Explain non-trivial decisions briefly. For dbt models, propose the SQL and wait for my review before moving on.
- Work only on the current phase. At the end of each phase, summarize what was built, what was tested, and what is left.
- Ask before adding any dependency, service or tool not listed below.
- Record significant decisions as short ADRs in `docs/adr/` (context, decision, consequences).
- Code, comments and docs in English.

## Stack (fixed)
| Layer | Choice |
|---|---|
| Language | Python 3.13 (if a key library fails to install, propose falling back to 3.12 via an ADR) |
| Tooling | uv, ruff, sqlfluff, pre-commit, pytest, Pydantic |
| Sources | ENTSO-E Transparency Platform (entsoe-py), REE ESIOS, Open-Meteo (Previous Runs API), Eurostat; gas/CO2 via yfinance only if reliable |
| Warehouse | MotherDuck free plan, databases `power_dev` and `power_prod` |
| Transformations | dbt-duckdb: staging → intermediate → marts |
| Quality | dbt generic and singular tests, dbt unit tests, dbt-expectations, source freshness |
| Semantic layer | MetricFlow for metric definitions; the app reads materialized marts |
| Orchestration | Prefect Cloud free tier for flow logic and observability, executed by a scheduled GitHub Actions workflow |
| ML | LightGBM + SHAP; prediction intervals via quantile regression or conformal prediction |
| Battery schedule | SciPy (`milp`), one optimiser for every strategy (ADR-013) |
| App | Static Next.js site on GitHub Pages (`web/`, ADR-015). The Streamlit app in `app/` goes once the site has run for two weeks |
| CI | GitHub Actions: ruff, sqlfluff, pytest, dbt build (slim CI with deferral to the prod manifest) |
| Docs | README, ADRs, dbt docs on GitHub Pages, case study with screenshots and a GIF |

## Hard rules
- Zero cost: no paid APIs or services.
- Secrets only via environment variables; maintain `.env.example`; never commit secrets.
- No network calls in tests: use recorded fixtures.
- Prod is written only by the main-branch pipeline.
- Prefect's free tier has a small deployment quota shared with my other projects: keep deployments to a minimum.

## Data conventions
- Timestamps stored in UTC (`TIMESTAMPTZ`). Marts also expose the zone's local delivery date and hour.
- DST: local days have 23, 24 or 25 hours. Completeness tests must account for this.
- Resolution: SDAC moved to 15-minute market time units on 2025-10-01. Preserve native resolution in raw and staging (`resolution_minutes` column). Hourly marts aggregate quarter-hours as the mean price; keep a quarter-hour mart where data exists.
- Entity: bidding zone identified by EIC code, mapped to country via a seed. Italy has several zones; DE-LU is a single zone.
- Prices can be negative. Sanity range: the SDAC harmonised clearing-price limits in force on the delivery date, kept as a dated seed (`sdac_price_limits`: valid_from, valid_to, min, max) because they move automatically (the floor went from -500 to -600 EUR/MWh for delivery from 2026-05-29; the cap is 4000). Flag values outside the range; never drop them silently.
- Raw is append-only and never updated, with metadata columns `_loaded_at`, `_source`, `_window_start`, `_window_end`. Staging deduplicates keeping the latest `_loaded_at`. Each run re-pulls a trailing window (default 7 days) to capture publisher revisions.
- Respect API rate limits; backfills run in chunks with retries and backoff.
- Naming: `stg_<source>__<entity>`, `int_<entity>__<verb>`, `fct_<entity>`, `dim_<entity>`; snake_case everywhere.
- Every model and column has a description; keys have `unique` and `not_null` tests.

## Forecasting rules
- Only features available before the day-ahead gate closure (12:00 CET on D-1): calendar, prices up to D-1, and weather forecasts issued 48 hours ahead (Open-Meteo Previous Runs API, ADR-014). Never use realized load, generation or weather of D or D-1.
- Never use ENTSO-E's day-ahead wind and solar forecasts: they may be published after the auction closes. Its day-ahead load forecast stays out until its publication times for Spain are checked.
- The forecast is judged by the virtual battery it drives (ADR-013). Headline: capture ratio, as a ratio of sums, never a mean of daily ratios. MAE is secondary. Evaluate with rolling-origin backtests against the seven-day mean, the strongest simple baseline, and show the same hour last week too.
- Backtest and live results are never mixed in one total or one chart line.
- SHAP explains the model, not causality; word it that way in the app.

## Key decisions (initial ADRs)
- ADR-001: MotherDuck over BigQuery. Google Cloud required a EUR 25 prepayment; MotherDuck is free and already familiar.
- ADR-002: Prefect executed via GitHub Actions. Free tier, already familiar, Prefect acquired Dagster in July 2026; execution on GitHub Actions avoids depending on the free tier's managed compute.
- ADR-003: Time, DST and resolution conventions (as above).
- ADR-013: The Spanish forecast ships first as a virtual battery; intervals and SHAP come later.
- ADR-014: Weather features are forecasts issued 48 hours ahead, from the Previous Runs API.
- ADR-015: A static site built around one decision, instead of Streamlit.
- ADR-008: A monitor of unusual system conditions, built alongside Phase 3; a blackout probability was rejected as infeasible with these data.

## Commands

- `make install` — sync deps with uv, create `.env`, install pre-commit hooks, `dbt deps`
- `make check` — ruff lint + format check + sqlfluff + pytest (the CI gate). Run it before saying a change is done.
- `make format` — auto-fix (ruff + sqlfluff)
- `make dbt-build TARGET=dev|ci` — dbt seeds, models and tests. Never `TARGET=prod` locally.
- `make dbt-debug` — check the MotherDuck connection
- `make run` — run the entrypoint

## Repo conventions (from the template)

- Python via `uv run`, never a bare `python` / `pip`. Add deps with `uv add`.
- Ruff is the only Python linter and formatter (config in `pyproject.toml`); sqlfluff lints dbt SQL (`.sqlfluff`).
- dbt project in `transform/`; `profiles.yml` is committed (no secrets: DuckDB reads `MOTHERDUCK_TOKEN` from the env).
  Targets: `dev` → `power_dev`, `ci` → `ci_*` schemas in `power_dev`, `prod` → `power_prod`.
- Code in `src/power_market_lens/`, tests in `tests/` mirroring it.
- Conventional commits (types and scopes in CONTRIBUTING.md); branch from fresh `main`; PR + green CI; squash merge, so the PR title is the commit on `main`.
- Releases: `make release-pr BUMP=...` opens a `chore(release): vX.Y.Z` PR; merging it tags `main` (release workflow). One release per phase.
- Decisions with trade-offs get an ADR in `docs/adr/`.
- Verify changes by running them, not only by reading code or unit tests.
