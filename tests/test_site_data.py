from datetime import UTC, date, datetime

import duckdb
import pytest

from power_market_lens import site_data
from power_market_lens.battery.backtest import recent_start
from tests.battery.market import fill_market


@pytest.fixture
def con():
    connection = duckdb.connect()
    fill_market(connection, "2026-03-27", "2026-04-02")
    yield connection
    connection.close()


def test_prices_keep_every_hour_in_order_across_the_short_day(con):
    file = site_data.zone_prices(con, "ES")
    assert file["first_day"] == "2026-03-27"
    assert file["odd_days"] == {"2026-03-29": 23}
    assert len(file["cents"]) == 6 * 24 + 23
    assert file["cents"][14] == round((5 + 8.6) * 100)  # 14:00 on day 86 of the year


def test_a_day_missing_an_hour_is_left_empty_not_shifted(con):
    con.execute(
        "delete from marts.fct_day_ahead_price_hourly where delivery_date_local = '2026-03-28' "
        "and delivery_hour_local = 3"
    )
    cents = site_data.zone_prices(con, "ES")["cents"]
    assert cents[24:48] == [None] * 24
    assert len(cents) == 6 * 24 + 23


def test_every_feature_belongs_to_a_driver():
    names = ["wind_power_change", "sun_day", "temperature", "FR_yesterday", "DE-LU_yesterday"]
    assert [site_data.driver_of(n) for n in names] == [
        "wind", "sun", "temperature", "neighbours", "neighbours",
    ]  # fmt: skip
    assert site_data.driver_of("lag_7") == "recent_prices"
    assert site_data.driver_of("year_sin") == "calendar"


def test_old_or_thin_data_is_not_published():
    files = {
        "meta": {"zones": [{}] * 12},
        "track": {"backtest": {"days": ["d"] * 400}},
        "plans": {"plans": [{}]},
    }
    now = datetime(2026, 12, 29, tzinfo=UTC)
    site_data.check(files, date(2026, 12, 29), now)
    with pytest.raises(site_data.ThinExport, match="newest prices"):
        site_data.check(files, date(2026, 12, 20), now)
    files["track"]["backtest"]["days"] = ["d"]
    with pytest.raises(site_data.ThinExport, match="1 days"):
        site_data.check(files, date(2026, 12, 29), now)


def test_the_first_daily_run_backtests_everything(con):
    assert recent_start(con, 10, date(2026, 4, 2)) is None
    con.execute(
        """
        insert into raw.battery_schedules by name
        select 'model' as strategy, 'backtest' as run_type, now() as hour_start_utc,
               0.0 as charge_mwh, 0.0 as discharge_mwh, 0.0 as soc_mwh,
               10.0 as wear_cost_eur_per_mwh, now() as _loaded_at, 'test' as _source,
               now() as _window_start, now() as _window_end, 'test' as _run_id
        """
    )
    assert recent_start(con, 10, date(2026, 4, 12)) == date(2026, 4, 2)
