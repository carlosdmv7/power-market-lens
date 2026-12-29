# ADR-015 — A static site built around one decision

- **Status:** accepted
- **Date:** 2026-12-29

## Context

The Streamlit app showed charts and left the reader to find the point. It also
slept when nobody visited, and needed a live database and a token on every
visit: on 27 December 2026 it was down while the pipeline and the freshness
check were green. The data changes a few times a day.

## Decision

- **One question:** what should a battery do tomorrow, and what would it earn?
  Prices, weather and flows are there to explain the answer.
- **A static Next.js site** in `web/`, on GitHub Pages. `site_data.py` writes the
  marts to JSON after each load. No server, no database and no token.
- **The simulator solves the battery in the browser.** With one cycle a day the
  problem is a flow along the hours, solved exactly in TypeScript and tested
  against SciPy on 400 random days and batteries.
- **A plan is saved before the auction closes or not at all.** The job refuses
  after 12:00 in Madrid, or once the prices exist, and never replaces a plan.
  Live days are shown apart from the backtest.
- **A stronger baseline.** The mean of the last seven days earns 94.0% of the
  possible profit, against 89.9% for the same hour last week. The model is judged
  against the stronger one, and the site shows both.

## The model

LightGBM predicts each hour's distance from its seven-day mean, retrained on the
first of each month. Four variants were compared on 2025, and the first written
was kept. 2026 was then scored once, over the 362 days to 28 December:

| | Capture | MAE, EUR/MWh |
|---|---|---|
| Same hour last week | 91.1% | 34.2 |
| Seven-day mean | 94.6% | 26.5 |
| Model | 95.5% | 17.1 |

The gain over the seven-day mean is about EUR 640 a year per MW (95% interval 200
to 1,170, weekly bootstrap). Most of a lower price error does not turn into money,
because the battery only needs the order of the hours.

## Alternatives considered

- **Improve the Streamlit app.** Cheaper, but it keeps the sleeping, the token and
  the live query, and cannot rerun a year of twelve markets as a slider moves.
- **An API and a server-side app.** Nothing here needs a server.

## Consequences

- The site is as fresh as the last export, and says so. A failed export leaves the
  previous version up.
- The battery logic exists twice. The shared cases must be regenerated when the
  rules change (`web/scripts/battery_cases.py`).
- `site.yml` writes to `power_prod` too, only to the battery's append-only table
  and the marts built from it. It is a main-branch workflow, like the pipeline.
- The Streamlit app stays until the site has run for two weeks; then it goes.
