# ADR-013 — Ship the Spanish price forecast as a virtual battery

- **Status:** accepted
- **Date:** 2026-12-24

## Context

Phase 3 is a day-ahead price forecast for Spain, judged by its error (MAE).
An error in EUR/MWh says little about whether a forecast is useful. A battery
gives it a decision to serve: charge in the cheap hours, discharge in the dear
ones. What matters then is getting the *order* of the hours right, and a model
with a better MAE can still earn less.

## Decision

Build the forecast's first version around a simulated 1 MW / 2 MWh battery that
commits tomorrow's schedule before the auction closes (12:00 on D-1) and is
scored against the published prices.

- **Headline metric:** the capture ratio, net profit divided by the net profit
  of perfect foresight, both summed over the period. MAE is secondary.
- **One optimiser for every strategy**, a mixed-integer program solved with
  SciPy. A plain linear program would be simpler, but at very negative prices
  it can charge and discharge in the same hour to be paid for the losses.
- **Two baselines**, both simple on purpose. *Naive* repeats the price of the
  same local hour a week earlier. *Fixed hours* forecasts nothing and trades the
  same hours every day. Those hours were chosen from the usual shape of a Spanish
  day before looking at any result; tuning them to the backtest would be
  hindsight.
- **Schedules are raw data, profit is a model.** Python stores what each strategy
  decided, with the wear cost it assumed. dbt alone calculates money, from the
  published prices, so a price revision corrects every strategy at once.
- **One configuration file**, `config/battery.toml`.
- **It reuses what exists:** price ingestion, `fct_day_ahead_price_hourly`, the
  dated SDAC limits, the daily flow, the app. Only weather is new data.
- **Postponed, not dropped:** prediction intervals and SHAP.

It corrects one rule. `CLAUDE.md` allowed the ENTSO-E day-ahead wind and solar
forecasts as features. They may be published after the auction has closed, so a
backtest using them could rely on data the live decision would not have.

Later (ADR-015): the seven-day mean joined them as a stronger baseline, and the
backtest starts on 2025-01-01, the first day the model has enough history for.

## Alternatives considered

- **The forecast alone, reported by MAE.** Simpler, but it leaves the question
  "is this error small enough for anything?" open.
- **A separate repository.** It would duplicate ingestion, dbt and CI.

## Consequences

- The result is a simulation: the battery never moves the price, its schedule is
  always accepted, and grid fees, taxes and imbalance costs are left out. The
  page has to say so.
- The battery starts and ends each local day empty, so every day is solved and
  scored on its own. Energy bought cheaply in the evening cannot be sold the next
  morning, which leaves out profit a real battery could make. Perfect foresight
  follows the same rule, so the capture ratio compares like with like.
- The forecast is judged on one use. A model tuned for this battery is not
  necessarily the best one for another purpose.
