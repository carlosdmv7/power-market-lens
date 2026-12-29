from datetime import UTC, date, datetime

import duckdb
import pytest

from power_market_lens.battery import forecast
from power_market_lens.battery.backtest import run as backtest
from power_market_lens.battery.config import load_battery_config
from power_market_lens.battery.plan import NotNow, TooLate, local_hours, run
from tests.battery.market import fill_market

CONFIG = load_battery_config()
MORNING = datetime(2026, 3, 27, 8, 0, tzinfo=UTC)  # 09:00 in Madrid, plans the 28th


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setitem(forecast.PARAMS, "n_estimators", 5)
    connection = duckdb.connect()
    fill_market(connection, "2026-01-01", "2026-03-27")
    yield connection
    connection.close()


def test_it_records_tomorrow_once_for_every_strategy_that_could_exist(con):
    assert run(con, CONFIG, MORNING) == 4 * 24
    assert run(con, CONFIG, MORNING) == 0
    strategies = con.execute("select distinct strategy, run_type from raw.battery_schedules")
    assert set(strategies.fetchall()) == {
        (name, "live") for name in ("naive", "week_average", "model", "fixed_hours")
    }


def test_after_the_auction_closes_it_records_nothing(con):
    with pytest.raises(TooLate, match="closed"):
        run(con, CONFIG, datetime(2026, 3, 27, 11, 0, tzinfo=UTC))  # 12:00 in Madrid
    assert con.execute("select count(*) from raw.battery_schedules").fetchone() == (0,)


def test_once_the_prices_are_out_it_records_nothing(con):
    fill_market(con, "2026-01-01", "2026-03-28")
    with pytest.raises(TooLate, match="published"):
        run(con, CONFIG, MORNING)


def test_without_todays_prices_it_fails_instead_of_guessing(con):
    fill_market(con, "2026-01-01", "2026-03-26")
    with pytest.raises(RuntimeError, match="missing"):
        run(con, CONFIG, MORNING)


def test_the_live_plan_equals_the_backtest_of_the_same_day(con):
    run(con, CONFIG, MORNING)
    fill_market(con, "2026-01-01", "2026-03-28")
    backtest(con, CONFIG, date(2026, 3, 28))
    different = con.execute(
        """
        select count(*) from raw.battery_schedules as l
        join raw.battery_schedules as b using (strategy, hour_start_utc)
        where l.run_type = 'live' and b.run_type = 'backtest'
          and (l.charge_mwh <> b.charge_mwh or l.discharge_mwh <> b.discharge_mwh)
        """
    ).fetchone()
    assert different == (0,)


@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2026, 3, 29), 23), (date(2026, 3, 28), 24), (date(2026, 10, 25), 25)],
)
def test_a_day_has_its_real_number_of_hours(day, hours):
    assert len(local_hours(day)) == hours


def test_just_after_midnight_it_waits_for_the_morning(con):
    """A late pipeline run starts the job at 00:38 in Madrid: too soon for the weather."""
    with pytest.raises(NotNow, match="06:00"):
        run(con, CONFIG, datetime(2026, 3, 27, 23, 38, tzinfo=UTC))


def test_it_plans_the_day_the_clocks_go_forward(con):
    fill_market(con, "2026-01-01", "2026-03-28")
    assert run(con, CONFIG, datetime(2026, 3, 28, 8, 0, tzinfo=UTC)) == 4 * 23


def test_the_last_utc_hours_of_weather_may_be_missing(con):
    """22:00 and 23:00 UTC wait for a later weather run and are never used (ADR-014)."""
    con.execute(
        "delete from raw.open_meteo_weather_forecasts "
        "where valid_hour_utc >= timestamptz '2026-03-28 22:00:00+00'"
    )
    assert run(con, CONFIG, MORNING) == 4 * 24
