"""The live plan: tomorrow's schedule, recorded before the auction closes.

    python -m power_market_lens.battery.plan

This is what makes the track record worth reading. A backtest can be run again
until it looks good; a plan written before the price exists cannot. So the job
records nothing once the auction for tomorrow has closed or its prices are
known, and it never replaces a plan already recorded.
"""

from datetime import UTC, date, datetime, time, timedelta
import logging
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

from power_market_lens.battery.backtest import TABLE, day_rows, read_inputs
from power_market_lens.battery.config import BatteryConfig, load_battery_config
from power_market_lens.battery.forecast import rolling_forecast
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
from power_market_lens.flows.windows import daily_windows
from power_market_lens.ingest.open_meteo import fetch_forecasts, load_weather_forecasts
from power_market_lens.ingest.warehouse import append_rows, connect, ensure_raw_tables

log = logging.getLogger(__name__)

SPAIN = ZoneInfo("Europe/Madrid")
# Before this the weather runs a plan needs are not reliably published. The job
# also starts after late pipeline runs, just past midnight.
PLAN_FROM = time(6, 0)
GATE_CLOSURE = time(12, 0)  # SDAC, Brussels time, which Madrid shares


class NotNow(RuntimeError):
    """Outside the hours in which a plan can be made."""


class TooLate(NotNow):
    """The auction has closed: a plan made now would prove nothing."""


def local_hours(day: date) -> list[datetime]:
    """The UTC start of every hour of a Spanish local day: 23, 24 or 25 of them."""
    start = datetime.combine(day, time(0), tzinfo=SPAIN).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=SPAIN).astimezone(UTC)
    return [start + timedelta(hours=h) for h in range(int((end - start).total_seconds() // 3600))]


def check_time(now: datetime) -> date:
    """The day to plan, or an error outside 06:00-12:00 in Madrid."""
    local = now.astimezone(SPAIN)
    tomorrow = local.date() + timedelta(days=1)
    if local.time() < PLAN_FROM:
        raise NotNow(f"plans are made from {PLAN_FROM:%H:%M}, it is {local:%H:%M}")
    if local.time() >= GATE_CLOSURE:
        raise TooLate(f"the auction for {tomorrow} closed at 12:00, it is {local:%H:%M}")
    return tomorrow


def recorded(con: duckdb.DuckDBPyConnection, day: date) -> bool:
    ensure_raw_tables(con)
    return bool(
        con.execute(
            f"select count(*) from raw.{TABLE} where run_type = 'live' and hour_start_utc = ?",
            [local_hours(day)[0]],
        ).fetchone()[0]
    )


def run(
    con: duckdb.DuckDBPyConnection,
    config: BatteryConfig,
    now: datetime,
    *,
    run_id: str = "manual",
) -> int:
    """Record tomorrow's plan for every strategy; return the rows appended."""
    local_now = now.astimezone(SPAIN)
    tomorrow = local_now.date() + timedelta(days=1)
    ensure_raw_tables(con)
    hours = local_hours(tomorrow)
    if recorded(con, tomorrow):
        log.info("The plan for %s is already recorded", tomorrow)
        return 0
    check_time(now)

    prices, features = read_inputs(con, config, tomorrow)
    days = by_day(prices)
    if tomorrow in days:
        raise TooLate(f"the prices for {tomorrow} are already published")
    if local_now.date() not in days:
        raise RuntimeError(f"today's prices ({local_now.date()}) are missing: nothing to plan from")
    row = features.loc[[pd.Timestamp(tomorrow)]]
    clock = [hour.astimezone(SPAIN).hour for hour in hours]
    # Only the hours the day has: 02:00 does not exist when the clocks go forward.
    if row.droplevel("day").loc[clock, ["base", "wind", "sun"]].isna().any(axis=None):
        raise RuntimeError(f"the weather forecast or recent prices for {tomorrow} are incomplete")

    model = rolling_forecast(features, tomorrow, tomorrow).loc[pd.Timestamp(tomorrow)]
    week_before = day_prices(days[tomorrow - NAIVE_LAG])
    believed: dict[Strategy, list[float]] = {
        "naive": naive_prices(clock, week_before),
        "week_average": on_local_hours(clock, row["base"].droplevel("day")),
        "model": on_local_hours(clock, model),
        "fixed_hours": fixed_hours_prices(clock, config.fixed_hours),
    }
    rows = [
        r
        for strategy, expected in believed.items()
        for r in day_rows(strategy, "live", hours, expected, config)
    ]
    return append_rows(
        con,
        TABLE,
        rows,
        source="battery:plan",
        window_start=hours[0],
        window_end=hours[-1],
        run_id=run_id,
    )


def main() -> None:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    now = datetime.now(UTC)
    config = load_battery_config()
    run_id = f"plan-{now:%Y%m%dT%H%M%SZ}"
    with connect(settings) as con:
        try:
            if not recorded(con, check_time(now)):
                # Tomorrow's weather, as forecast 48 hours ahead. The pipeline
                # loads it too, but only in the afternoon.
                window = daily_windows(now, trailing_days=3).day_ahead
                load_weather_forecasts(
                    con,
                    config.weather,
                    window.start,
                    window.end,
                    fetch=fetch_forecasts,
                    run_id=run_id,
                )
            log.info("%d rows", run(con, config, now, run_id=run_id))
        except NotNow as reason:
            # Not a failure to retry: today's record simply has a gap.
            log.warning("No plan recorded: %s", reason)


if __name__ == "__main__":
    main()
