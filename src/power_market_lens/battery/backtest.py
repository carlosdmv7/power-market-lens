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
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
import logging
from typing import Literal

import duckdb
import pandas as pd

from power_market_lens.battery.config import BatteryConfig, load_battery_config
from power_market_lens.battery.forecast import build_features, rolling_forecast
from power_market_lens.battery.optimiser import optimise_schedule
from power_market_lens.battery.strategies import (
    NAIVE_LAG,
    Strategy,
    by_day,
    day_prices,
    fixed_hours_prices,
    naive_prices,
    on_local_hours,
)
from power_market_lens.config import load_settings
from power_market_lens.ingest.models import BatteryScheduleRow
from power_market_lens.ingest.warehouse import append_rows, connect, ensure_raw_tables

log = logging.getLogger(__name__)

ZONE = "ES"
RunType = Literal["backtest", "live"]
TABLE = "battery_schedules"

PRICES_SQL = """
select zone_code, hour_start_utc, delivery_date_local, delivery_hour_local,
       hours_in_delivery_day, price_eur_mwh
from marts.fct_day_ahead_price_hourly
where zone_code in ('ES', 'FR', 'DE-LU') and delivery_date_local <= ?
"""

# The latest version of each forecast hour, as staging does for the other raw
# tables. No mart exists because nothing but the model reads the weather.
WEATHER_SQL = """
select point_id, valid_hour_utc, wind_speed_100m_kmh, shortwave_radiation_wm2, temperature_2m_c
from raw.open_meteo_weather_forecasts
where weather_model = ? and lead_time_hours = ?
qualify row_number() over (
    partition by point_id, valid_hour_utc order by _loaded_at desc
) = 1
"""

NEIGHBOURS = ("FR", "DE-LU")


def read_inputs(
    con: duckdb.DuckDBPyConnection, config: BatteryConfig, last: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Spanish prices, and the model's features up to and including `last`."""
    prices = con.execute(PRICES_SQL, [last]).df()
    weather = con.execute(WEATHER_SQL, [config.weather.model, config.weather.lead_time_hours]).df()
    # DuckDB returns timestamptz in the session's zone; the rows are UTC.
    prices["hour_start_utc"] = prices["hour_start_utc"].dt.tz_convert("UTC")
    zones = {code: prices[prices["zone_code"] == code] for code in (ZONE, *NEIGHBOURS)}
    spain = zones.pop(ZONE)
    return spain, build_features(spain, weather, zones, until=last)


def schedule_rows(
    prices: pd.DataFrame,
    config: BatteryConfig,
    start: date,
    forecasts: pd.DataFrame,
) -> list[BatteryScheduleRow]:
    """Every strategy's schedule for each complete day from `start`.

    A day is planned for all the strategies or for none, so that their totals
    always cover the same days. `forecasts` holds `week_average` and `model` per
    local day and hour.
    """
    days = by_day(prices)
    forecast_days = forecasts.index.get_level_values("day").unique()
    rows: list[BatteryScheduleRow] = []
    skipped = []
    for day, hours in days.items():
        if day < start:
            continue
        week_before = days.get(day - NAIVE_LAG)
        known = forecasts.loc[pd.Timestamp(day)] if pd.Timestamp(day) in forecast_days else None
        if week_before is None or known is None or known.isna().any(axis=None):
            skipped.append(day)
            continue
        local_hours = hours["delivery_hour_local"].tolist()
        believed: dict[Strategy, list[float]] = {
            "perfect_foresight": hours["price_eur_mwh"].tolist(),
            "naive": naive_prices(local_hours, day_prices(week_before)),
            "week_average": on_local_hours(local_hours, known["week_average"]),
            "model": on_local_hours(local_hours, known["model"]),
            "fixed_hours": fixed_hours_prices(local_hours, config.fixed_hours),
        }
        for strategy, expected in believed.items():
            rows.extend(day_rows(strategy, "backtest", hours["hour_start_utc"], expected, config))
    if skipped:
        log.warning(
            "Not enough known prices or weather for %d day(s), not planned: %s",
            len(skipped),
            skipped,
        )
    return rows


def day_rows(
    strategy: Strategy,
    run_type: RunType,
    hour_starts: Iterable[datetime],
    prices: list[float],
    config: BatteryConfig,
) -> list[BatteryScheduleRow]:
    schedule = optimise_schedule(prices, config.battery)
    # The invented prices of fixed_hours are not a forecast: storing them would
    # let someone compute an error from them.
    forecasts = [None] * len(prices) if strategy == "fixed_hours" else prices
    return [
        BatteryScheduleRow(
            strategy=strategy,
            run_type=run_type,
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
    newest = con.execute(
        "select max(delivery_date_local) from marts.fct_day_ahead_price_hourly where zone_code = ?",
        [ZONE],
    ).fetchone()[0]
    last = min(end or newest, newest) if newest else None
    if last is None or last < first:
        log.warning("No complete day to plan from %s", first)
        return 0
    prices, features = read_inputs(con, config, last)
    forecasts = features[["base"]].rename(columns={"base": "week_average"})
    forecasts["model"] = rolling_forecast(features, first, last)
    rows = schedule_rows(prices, config, first, forecasts)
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


def recent_start(con: duckdb.DuckDBPyConnection, days: int | None, today: date) -> date | None:
    """Where a daily run starts: None, meaning everything, the first time."""
    if days is None:
        return None
    ensure_raw_tables(con)
    done = con.execute(
        f"select count(*) from raw.{TABLE} where strategy = 'model' and run_type = 'backtest'"
    ).fetchone()[0]
    return today - timedelta(days=days) if done else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, default=None)
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    parser.add_argument(
        "--recent",
        type=int,
        metavar="DAYS",
        help="only the newest days, or every day when the model has never been backtested",
    )
    args = parser.parse_args()
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    with connect(settings) as con:
        start = args.start or recent_start(con, args.recent, datetime.now(UTC).date())
        run(
            con,
            load_battery_config(),
            start,
            args.end,
            run_id=f"backtest-{datetime.now(UTC):%Y%m%dT%H%M%SZ}",
        )


if __name__ == "__main__":
    main()
