from datetime import date

import duckdb
import pytest

from power_market_lens.battery import forecast
from power_market_lens.battery.backtest import run
from power_market_lens.battery.config import load_battery_config
from tests.battery.market import fill_market

CONFIG = load_battery_config()
# Planned days, across the 23-hour day (29 March). Earlier prices are history.
FIRST, LAST = date(2026, 3, 27), date(2026, 4, 6)
STRATEGIES = ("perfect_foresight", "naive", "week_average", "model", "fixed_hours")


@pytest.fixture(autouse=True)
def small_model(monkeypatch):
    """The same code path with few trees: these tests are about dates, not skill."""
    monkeypatch.setitem(forecast.PARAMS, "n_estimators", 5)


@pytest.fixture
def con():
    connection = duckdb.connect()
    connection.execute("set TimeZone = 'America/New_York'")  # must not matter
    fill_market(connection, "2026-01-01", "2026-04-06")
    yield connection
    connection.close()


def planned(con, strategy: str) -> dict[date, int]:
    return dict(
        con.execute(
            "select cast(hour_start_utc at time zone 'Europe/Madrid' as date), count(*) "
            "from raw.battery_schedules where strategy = ? group by 1",
            [strategy],
        ).fetchall()
    )


def test_every_strategy_plans_the_same_complete_days(con):
    appended = run(con, CONFIG, FIRST)

    expected = {date.fromordinal(o): 24 for o in range(FIRST.toordinal(), LAST.toordinal() + 1)} | {
        date(2026, 3, 29): 23
    }
    assert appended == len(STRATEGIES) * sum(expected.values())
    for strategy in STRATEGIES:
        assert planned(con, strategy) == expected


def test_running_it_again_appends_nothing(con):
    run(con, CONFIG, FIRST)
    # Includes the null forecasts: null compared with null is not a change.
    assert run(con, CONFIG, FIRST) == 0


def test_a_day_short_of_hours_is_planned_for_no_strategy(con):
    con.execute(
        "delete from marts.fct_day_ahead_price_hourly "
        "where hour_start_utc = timestamptz '2026-03-31 10:00:00+00'"
    )
    run(con, CONFIG, FIRST)

    # 7 April would miss its week before, but the prices end on the 6th.
    for strategy in STRATEGIES:
        assert date(2026, 3, 31) not in planned(con, strategy)
        assert date(2026, 4, 1) in planned(con, strategy)


def test_no_plan_but_perfect_foresight_uses_the_days_own_prices(con):
    """No leak: changing a day's own prices leaves every real plan as it was."""
    run(con, CONFIG, FIRST)
    con.execute(
        "update marts.fct_day_ahead_price_hourly set price_eur_mwh = -price_eur_mwh "
        "where delivery_date_local >= date '2026-04-06'"
    )
    run(con, CONFIG, FIRST)

    versions = dict(
        con.execute(
            "select strategy, count(*) from raw.battery_schedules "
            "where cast(hour_start_utc at time zone 'Europe/Madrid' as date) = date '2026-04-06' "
            "group by strategy"
        ).fetchall()
    )
    assert versions.pop("perfect_foresight") == 48
    assert set(versions.values()) == {24}


def test_only_fixed_hours_has_no_price_forecast(con):
    run(con, CONFIG, FIRST)
    assert con.execute(
        "select strategy, count(price_forecast_eur_mwh) = count(*), "
        "count(price_forecast_eur_mwh) = 0 from raw.battery_schedules group by all order by 1"
    ).fetchall() == [
        ("fixed_hours", False, True),
        ("model", True, False),
        ("naive", True, False),
        ("perfect_foresight", True, False),
        ("week_average", True, False),
    ]


def test_without_prices_it_plans_nothing(con):
    con.execute("delete from marts.fct_day_ahead_price_hourly")
    assert run(con, CONFIG, FIRST) == 0


def test_a_short_rerun_gives_the_forecasts_of_the_full_run(con):
    """The daily job re-plans a few days: they must match the backtest's."""
    run(con, CONFIG, FIRST)
    assert run(con, CONFIG, date(2026, 4, 4)) == 0
