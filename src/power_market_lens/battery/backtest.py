"""Backtest: what each strategy would have scheduled on every past day.

    python -m power_market_lens.battery.backtest            # APP_ENV picks the database
    ... --start 2026-01-01 --end 2026-12-25                 # only these delivery days

Reads the published Spanish prices from the marts and appends the schedules to
raw. It stores no profit: dbt computes it from the schedules and the published
prices, so there is one place where money is calculated. Raw keeps only new or
changed hours (ADR-011), so running it twice changes nothing.

Run it after `dbt build` and build the battery models afterwards:
`make battery-backtest` does both.
"""

import argparse
from datetime import UTC, date, datetime
import logging

import duckdb
import pandas as pd

from power_market_lens.battery.config import BatteryConfig, load_battery_config
from power_market_lens.battery.optimiser import optimise_schedule
from power_market_lens.battery.strategies import (
    NAIVE_LAG,
    STRATEGIES,
    Strategy,
    by_day,
    day_prices,
    fixed_hours_prices,
    naive_prices,
)
from power_market_lens.config import load_settings
from power_market_lens.ingest.models import BatteryScheduleRow
from power_market_lens.ingest.warehouse import append_rows, connect, ensure_raw_tables

log = logging.getLogger(__name__)

ZONE = "ES"
TABLE = "battery_schedules"

PRICES_SQL = """
select hour_start_utc, delivery_date_local, delivery_hour_local, hours_in_delivery_day,
       price_eur_mwh
from marts.fct_day_ahead_price_hourly
where zone_code = ? and delivery_date_local between ? and ?
"""


def schedule_rows(
    prices: pd.DataFrame, config: BatteryConfig, start: date
) -> list[BatteryScheduleRow]:
    """Every strategy's schedule for each complete day from `start`.

    A day is planned for all the strategies or for none, so that their totals
    always cover the same days.
    """
    days = by_day(prices)
    rows: list[BatteryScheduleRow] = []
    skipped = []
    for day, hours in days.items():
        if day < start:
            continue
        week_before = days.get(day - NAIVE_LAG)
        if week_before is None:
            skipped.append(day)
            continue
        local_hours = hours["delivery_hour_local"].tolist()
        believed: dict[Strategy, list[float]] = {
            "perfect_foresight": hours["price_eur_mwh"].tolist(),
            "naive": naive_prices(local_hours, day_prices(week_before)),
            "fixed_hours": fixed_hours_prices(local_hours, config.fixed_hours),
        }
        for strategy in STRATEGIES:
            rows.extend(_day_rows(strategy, hours["hour_start_utc"], believed[strategy], config))
    if skipped:
        log.warning(
            "No prices a week earlier for %d day(s), not planned: %s", len(skipped), skipped
        )
    return rows


def _day_rows(
    strategy: Strategy, hour_starts: pd.Series, prices: list[float], config: BatteryConfig
) -> list[BatteryScheduleRow]:
    schedule = optimise_schedule(prices, config.battery)
    # The invented prices of fixed_hours are not a forecast: storing them would
    # let someone compute an error from them.
    forecasts = [None] * len(prices) if strategy == "fixed_hours" else prices
    return [
        BatteryScheduleRow(
            strategy=strategy,
            run_type="backtest",
            hour_start_utc=hour,
            charge_mwh=charge,
            discharge_mwh=discharge,
            soc_mwh=soc,
            price_forecast_eur_mwh=forecast,
            wear_cost_eur_per_mwh=config.battery.wear_cost_eur_per_mwh,
        )
        for hour, charge, discharge, soc, forecast in zip(
            hour_starts,
            schedule.charge_mwh,
            schedule.discharge_mwh,
            schedule.soc_mwh,
            forecasts,
            strict=True,
        )
    ]


def run(
    con: duckdb.DuckDBPyConnection,
    config: BatteryConfig,
    start: date | None = None,
    end: date | None = None,
    *,
    run_id: str = "manual",
) -> int:
    """Plan the days, append the schedules, return the rows appended."""
    first = max(start or config.backtest.first_day, config.backtest.first_day)
    prices = con.execute(PRICES_SQL, [ZONE, first - NAIVE_LAG, end or date.max]).df()
    # DuckDB returns timestamptz in the session's zone; the rows are UTC.
    prices["hour_start_utc"] = prices["hour_start_utc"].dt.tz_convert("UTC")
    rows = schedule_rows(prices, config, first)
    if not rows:
        log.warning("No complete day to plan from %s", first)
        return 0
    ensure_raw_tables(con)
    hours = [row.hour_start_utc for row in rows]
    return append_rows(
        con,
        TABLE,
        rows,
        source="battery:backtest",
        window_start=min(hours),
        window_end=max(hours),
        run_id=run_id,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, default=None)
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    args = parser.parse_args()
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    with connect(settings) as con:
        run(
            con,
            load_battery_config(),
            args.start,
            args.end,
            run_id=f"backtest-{datetime.now(UTC):%Y%m%dT%H%M%SZ}",
        )


if __name__ == "__main__":
    main()
