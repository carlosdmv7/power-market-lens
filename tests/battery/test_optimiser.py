import numpy as np
from pydantic import ValidationError
import pytest

from power_market_lens.battery.config import BatteryRules, load_battery_config
from power_market_lens.battery.optimiser import Schedule, optimise_schedule

# Written out, not read from the file: the expected profits below are computed
# by hand from these numbers.
RULES = BatteryRules(
    power_mw=1,
    capacity_mwh=2,
    round_trip_efficiency=0.85,
    max_cycles_per_day=1,
    wear_cost_eur_per_mwh=10,
)
CENT = 0.01


def day(base: float, hours: int = 24, **prices: float) -> list[float]:
    """A flat day with some hours changed: day(70, h3=20)."""
    values = [float(base)] * hours
    for hour, price in prices.items():
        values[int(hour[1:])] = price
    return values


def net_profit(prices: list[float], schedule: Schedule) -> float:
    flows = zip(prices, schedule.charge_mwh, schedule.discharge_mwh, strict=True)
    return sum(p * (d - c) - 10 * d for p, c, d in flows)


def assert_valid(schedule: Schedule, hours: int) -> None:
    soc = 0.0
    assert len(schedule.charge_mwh) == len(schedule.discharge_mwh) == len(schedule.soc_mwh) == hours
    for c, d, stored in zip(
        schedule.charge_mwh, schedule.discharge_mwh, schedule.soc_mwh, strict=True
    ):
        assert 0 <= c <= 1
        assert 0 <= d <= 1
        assert c == 0 or d == 0
        soc += 0.85 * c - d
        assert stored == pytest.approx(soc, abs=1e-4)
        assert 0 <= stored <= 2
    assert schedule.soc_mwh[-1] == 0
    assert sum(schedule.discharge_mwh) <= 2 + 1e-5


def best_profit_by_enumeration(prices: list[float]) -> float:
    """The best profit found without a solver, as a second opinion.

    Dynamic programming over (stored, discharged so far) in steps of 0.05 MWh,
    which every limit is a multiple of: 0.85 charged, 1 discharged, 2 stored.
    """
    step, full = 0.05, 40
    best = np.full((full + 1, full + 1), -np.inf)
    best[0, 0] = 0
    for price in prices:
        after = best.copy()  # idle
        for k in range(1, 18):  # store k steps, up to 0.85 MWh
            gain = -price * k * step / 0.85
            after[k:, :] = np.maximum(after[k:, :], best[:-k, :] + gain)
        for k in range(1, 21):  # sell k steps, up to 1 MWh
            gain = (price - 10) * k * step
            after[:-k, k:] = np.maximum(after[:-k, k:], best[k:, :-k] + gain)
        best = after
    return best[0].max()


@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        # Nothing to gain: 50 - 50 / 0.85 - 10 is below zero.
        pytest.param(day(50), 0, id="flat"),
        # A spread that pays for the losses but not for the wear: 68 - 50 / 0.85 = 9.18 < 10.
        pytest.param(day(50, h20=68), 0, id="spread below wear"),
        # Buy 1 at 20, sell 0.85 at 80: 68 - 20 - 8.50. At 70 topping up does not pay.
        pytest.param(day(70, h3=20, h20=80), 39.50, id="one spread"),
        # As above, but at 50 it does pay to fill the 80 hour to 1 MWh:
        # 0.15 / 0.85 more bought at 50. 80 - 20 - 8.82 - 10.
        pytest.param(day(50, h3=20, h20=80), 41.18, id="one spread, topped up"),
        # Paid 50 to take 1 MWh, then 0.85 given away at 0: 50 - 8.50.
        pytest.param(day(0, h3=-50), 41.50, id="negative hour"),
        # The 80 hour comes before the 20 one, so the sale is at 70: 59.50 - 20 - 8.50.
        pytest.param(day(70, h3=80, h20=20), 31.00, id="dear hour first"),
        # Both 1 MWh sales at 100, 2 / 0.85 MWh bought at 10: 200 - 23.53 - 20.
        pytest.param([10.0] * 12 + [100.0] * 12, 156.47, id="full cycle, and only one"),
        pytest.param(day(70, hours=23, h3=20, h20=80), 39.50, id="23-hour day"),
        pytest.param(day(70, hours=25, h3=20, h20=80), 39.50, id="25-hour day"),
    ],
)
def test_profit_computed_by_hand(prices, expected):
    schedule = optimise_schedule(prices, RULES)
    assert_valid(schedule, len(prices))
    assert net_profit(prices, schedule) == pytest.approx(expected, abs=CENT)


def test_it_never_charges_and_discharges_in_the_same_hour():
    # Paid 100 to consume, but in the last hour, when the battery must end empty.
    # Doing both at once would earn 100 - 85 - 8.50 = 6.50; the valid answer is 0.
    schedule = optimise_schedule(day(0, h23=-100), RULES)
    assert_valid(schedule, 24)
    assert sum(schedule.charge_mwh) == 0


def test_equal_schedules_resolve_to_the_earliest_hours():
    prices = [20.0] * 4 + [70.0] * 4 + [120.0] * 4
    schedule = optimise_schedule(prices, RULES)
    assert schedule.charge_mwh[:4] == pytest.approx((1, 1, 0.352941, 0), abs=1e-5)
    assert schedule.discharge_mwh[8:] == pytest.approx((1, 1, 0, 0), abs=1e-5)


@pytest.mark.parametrize("seed", range(40))
def test_random_days_are_valid_and_match_a_search_without_a_solver(seed):
    rng = np.random.default_rng(seed)
    hours = (23, 24, 25)[seed % 3]
    # Every fourth day is mostly negative, which the Spanish history hardly has.
    centre = -80 if seed % 4 == 0 else 40
    prices = [float(p) for p in np.round(rng.normal(centre, 50, hours), 2)]
    schedule = optimise_schedule(prices, RULES)
    assert_valid(schedule, hours)
    assert net_profit(prices, schedule) == pytest.approx(
        best_profit_by_enumeration(prices), abs=CENT
    )


@pytest.mark.parametrize("prices", [[], [10.0, float("nan")], [10.0, float("inf")]])
def test_missing_prices_are_refused(prices):
    with pytest.raises(ValueError, match="prices must"):
        optimise_schedule(prices, RULES)


def test_the_committed_rules_are_the_ones_tested_here():
    assert load_battery_config().battery == RULES


def test_an_impossible_efficiency_is_refused():
    with pytest.raises(ValidationError, match="round_trip_efficiency"):
        BatteryRules(**(RULES.model_dump() | {"round_trip_efficiency": 1.1}))
