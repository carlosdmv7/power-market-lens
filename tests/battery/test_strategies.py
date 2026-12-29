import pytest

from power_market_lens.battery.config import FixedHours, load_battery_config
from power_market_lens.battery.optimiser import optimise_schedule
from power_market_lens.battery.strategies import fixed_hours_prices, naive_prices

ORDINARY = list(range(24))
MARCH = [0, 1, *range(3, 24)]  # 02:00 does not exist
OCTOBER = [0, 1, 2, 2, *range(3, 24)]  # 02:00 happens twice


def week_before(hours: list[int]) -> dict[int, list[float]]:
    """Each hour priced at ten times its number; a repeated one 4 EUR apart."""
    prices: dict[int, list[float]] = {}
    for hour in hours:
        seen = prices.setdefault(hour, [])
        seen.append(10.0 * hour + 4 * len(seen))
    return prices


def test_naive_repeats_the_same_local_hour_of_the_week_before():
    assert naive_prices(ORDINARY, week_before(ORDINARY)) == [10.0 * h for h in ORDINARY]


@pytest.mark.parametrize(
    ("today", "earlier", "at_two"),
    [
        pytest.param(MARCH, ORDINARY, [], id="today skips 02:00"),
        pytest.param(OCTOBER, ORDINARY, [20, 20], id="today repeats 02:00"),
        pytest.param(ORDINARY, MARCH, [10], id="a week ago skipped 02:00: take 01:00"),
        pytest.param(ORDINARY, OCTOBER, [22], id="a week ago repeated 02:00: the mean"),
    ],
)
def test_naive_stays_on_the_local_clock_across_a_clock_change(today, earlier, at_two):
    prices = naive_prices(today, week_before(earlier))

    assert len(prices) == len(today)
    assert [p for h, p in zip(today, prices, strict=True) if h == 2] == at_two
    # Every other hour is unmoved: the change shifts nothing by an hour.
    others = [(h, p) for h, p in zip(today, prices, strict=True) if h != 2]
    assert all(price == 10 * hour for hour, price in others)


@pytest.mark.parametrize("hours", [ORDINARY, MARCH, OCTOBER])
def test_fixed_hours_trades_a_full_cycle_in_the_configured_hours_only(hours):
    config = load_battery_config()

    schedule = optimise_schedule(fixed_hours_prices(hours, config.fixed_hours), config.battery)

    charged = {h for h, c in zip(hours, schedule.charge_mwh, strict=True) if c > 0}
    sold = {h for h, d in zip(hours, schedule.discharge_mwh, strict=True) if d > 0}
    assert charged == set(config.fixed_hours.charge)
    assert sold == set(config.fixed_hours.discharge)
    assert sum(schedule.discharge_mwh) == pytest.approx(2, abs=1e-5)


def test_selling_before_charging_is_refused():
    with pytest.raises(ValueError, match="before the first discharge hour"):
        FixedHours(charge=(13, 20), discharge=(20, 21))
