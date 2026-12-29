"""The best schedule for one day of prices, under the battery's rules (ADR-013).

Every strategy uses this one function and differs only in the prices it passes:
perfect foresight passes the published ones, the others their forecast. It
returns no profit on purpose: profit is computed in dbt, from published prices.

A mixed-integer linear program over the day's hours t:

    maximise    sum of price[t] * (discharge[t] - charge[t]) - wear * discharge[t]
    subject to  soc[t] = soc[t-1] + efficiency * charge[t] - discharge[t]
                0 <= soc[t] <= capacity, and soc is 0 before and after the day
                charge[t] <= power * charging[t]
                discharge[t] <= power * (1 - charging[t])
                sum of discharge[t] <= max_cycles * capacity
                charging[t] is 0 or 1

Without the 0/1 variable the optimiser could charge and discharge in the same
hour, which pays when a price is negative enough: the losses are paid energy.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from power_market_lens.battery.config import BatteryRules

# Added per MWh moved and per hour into the day, so that of several equally good
# schedules the earliest always wins and doing nothing beats a trade that earns
# nothing. It must stay above the solver's tolerance (about 1e-6) and costs at
# most about 0.001 EUR a day with the committed rules.
TIE_BREAK_EUR = 1e-5

DECIMALS = 6  # solver noise ends below this; 1e-6 MWh is one watt-hour


@dataclass(frozen=True)
class Schedule:
    """One value per hour, in the order of the prices it was made from."""

    charge_mwh: tuple[float, ...]  # bought from the grid, before losses
    discharge_mwh: tuple[float, ...]  # sold to the grid
    soc_mwh: tuple[float, ...]  # stored at the end of the hour


def optimise_schedule(prices_eur_mwh: Sequence[float], rules: BatteryRules) -> Schedule:
    """Return the most profitable valid schedule for one local delivery day.

    The day may have 23, 24 or 25 hours; the caller checks that none is missing.
    """
    prices = np.asarray(prices_eur_mwh, dtype=float)
    if prices.ndim != 1 or prices.size == 0:
        raise ValueError("prices must be a non-empty list with one value per hour")
    if not np.isfinite(prices).all():
        raise ValueError("prices must not contain missing or infinite values")

    n = prices.size
    zeros, eye = np.zeros((n, n)), np.eye(n)
    until_now = np.tril(np.ones((n, n)))  # row t sums hours 0 to t
    tie_break = TIE_BREAK_EUR * np.arange(1, n + 1)

    # Variables: charge, discharge, charging (n of each). milp minimises.
    cost = np.concatenate(
        [prices + tie_break, rules.wear_cost_eur_per_mwh - prices + tie_break, np.zeros(n)]
    )
    soc = np.hstack([rules.round_trip_efficiency * until_now, -until_now, zeros])
    soc_max = np.full(n, rules.capacity_mwh)
    soc_max[-1] = 0  # empty at the end of the day
    constraints = [
        LinearConstraint(soc, 0, soc_max),
        LinearConstraint(np.hstack([eye, zeros, -rules.power_mw * eye]), -np.inf, 0),
        LinearConstraint(np.hstack([zeros, eye, rules.power_mw * eye]), -np.inf, rules.power_mw),
        LinearConstraint(
            np.concatenate([np.zeros(n), np.ones(n), np.zeros(n)]),
            -np.inf,
            rules.max_cycles_per_day * rules.capacity_mwh,
        ),
    ]
    upper = np.concatenate([np.full(2 * n, rules.power_mw), np.ones(n)])
    result = milp(
        cost,
        integrality=np.repeat([0, 0, 1], n),
        bounds=Bounds(0, upper),
        constraints=constraints,
        options={"mip_rel_gap": 0},  # the default stops within 0.01% of the best
    )
    # Doing nothing is always valid, so any other status is a fault, not a day
    # without a schedule.
    if not result.success:
        raise RuntimeError(f"no optimal schedule found: {result.message}")

    return Schedule(
        charge_mwh=_clean(result.x[:n]),
        discharge_mwh=_clean(result.x[n : 2 * n]),
        soc_mwh=_clean(soc @ result.x),
    )


def _clean(values: np.ndarray) -> tuple[float, ...]:
    # Adding 0.0 turns -0.0 into 0.0, which would otherwise reach the ledger.
    return tuple(float(value) for value in np.round(values, DECIMALS) + 0.0)
