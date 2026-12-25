from datetime import date

import duckdb
import pytest

from power_market_lens.battery.backtest import run
from power_market_lens.battery.config import load_battery_config

CONFIG = load_battery_config()
# 22 March to 6 April 2026, across the 23-hour day (29 March).
FIRST, LAST = date(2026, 3, 22), date(2026, 4, 6)


@pytest.fixture
def con():
    connection = duckdb.connect()
    connection.execute("set TimeZone = 'America/New_York'")  # must not matter
    connection.execute("create schema marts")
    # Cheapest at 14:00 local, dearest at 21:00, and different every day.
    connection.execute(
        """
        create table marts.fct_day_ahead_price_hourly as
        select 'ES' as zone_code, ts as hour_start_utc,
               cast(ts at time zone 'Europe/Madrid' as date) as delivery_date_local,
               hour(ts at time zone 'Europe/Madrid') as delivery_hour_local,
               case when delivery_date_local = date '2026-03-29' then 23 else 24 end
                   as hours_in_delivery_day,
               case delivery_hour_local when 14 then 5 when 21 then 120 else 60 end
                   + dayofyear(delivery_date_local) / 10.0 as price_eur_mwh
        from generate_series(timestamptz '2026-03-21 23:00:00+00',
                             timestamptz '2026-04-06 21:00:00+00', interval 1 hour) as t(ts)
        """
    )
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
    appended = run(con, CONFIG)

    # The first week only serves as the naive strategy's week before.
    expected = {date(2026, 3, 29): 23} | {
        date.fromordinal(o): 24 for o in range(date(2026, 3, 30).toordinal(), LAST.toordinal() + 1)
    }
    assert appended == 3 * sum(expected.values())
    for strategy in ("perfect_foresight", "naive", "fixed_hours"):
        assert planned(con, strategy) == expected


def test_running_it_again_appends_nothing(con):
    run(con, CONFIG)
    # Includes the null forecasts: null compared with null is not a change.
    assert run(con, CONFIG) == 0


def test_a_day_short_of_hours_is_planned_for_no_strategy(con):
    con.execute(
        "delete from marts.fct_day_ahead_price_hourly "
        "where hour_start_utc = timestamptz '2026-03-31 10:00:00+00'"
    )
    run(con, CONFIG)

    # 7 April would miss its week before, but the prices end on the 6th.
    for strategy in ("perfect_foresight", "naive", "fixed_hours"):
        assert date(2026, 3, 31) not in planned(con, strategy)
        assert date(2026, 4, 1) in planned(con, strategy)


def test_the_naive_plan_uses_only_prices_from_a_week_before(con):
    """No leak: changing a day's own prices leaves its naive plan as it was."""
    run(con, CONFIG)
    con.execute(
        "update marts.fct_day_ahead_price_hourly set price_eur_mwh = -price_eur_mwh "
        "where delivery_date_local >= date '2026-04-01'"
    )
    run(con, CONFIG)

    versions = dict(
        con.execute(
            "select strategy, count(*) from raw.battery_schedules "
            "where cast(hour_start_utc at time zone 'Europe/Madrid' as date) = date '2026-04-06' "
            "group by strategy"
        ).fetchall()
    )
    assert versions["naive"] == versions["fixed_hours"] == 24
    assert versions["perfect_foresight"] == 48


def test_only_fixed_hours_has_no_price_forecast(con):
    run(con, CONFIG)
    assert con.execute(
        "select strategy, count(price_forecast_eur_mwh) = count(*), "
        "count(price_forecast_eur_mwh) = 0 from raw.battery_schedules group by all order by 1"
    ).fetchall() == [
        ("fixed_hours", False, True),
        ("naive", True, False),
        ("perfect_foresight", True, False),
    ]


def test_without_prices_it_plans_nothing(con):
    con.execute("delete from marts.fct_day_ahead_price_hourly")
    assert run(con, CONFIG) == 0
