"""Python's answers for the browser's optimiser: `uv run python web/scripts/battery_cases.py`."""

import json
from pathlib import Path

import numpy as np

from power_market_lens.battery.config import BatteryRules
from power_market_lens.battery.optimiser import optimise_schedule

rng = np.random.default_rng(13)
cases = []
for i in range(400):
    n = int(rng.choice([23, 24, 24, 24, 25]))
    shape = (
        60
        - 50 * np.exp(-((np.arange(n) - 14) ** 2) / 12)
        + 70 * np.exp(-((np.arange(n) - 21) ** 2) / 5)
    )
    # A third are ordinary days, a third noisy, a third deep in negative prices.
    prices = shape + rng.normal(0, [5, 60, 150][i % 3], n) - [0, 0, 120][i % 3]
    prices = np.round(prices, 2).tolist()
    rules = BatteryRules(
        power_mw=float(rng.choice([0.5, 1, 2.5])),
        capacity_mwh=float(rng.choice([1, 2, 4, 8])),
        round_trip_efficiency=float(rng.choice([0.7, 0.85, 0.95, 1.0])),
        max_cycles_per_day=1,
        wear_cost_eur_per_mwh=float(rng.choice([0, 10, 40])),
    )
    s = optimise_schedule(prices, rules)
    earned = float(
        np.dot(prices, np.subtract(s.discharge_mwh, s.charge_mwh))
        - rules.wear_cost_eur_per_mwh * sum(s.discharge_mwh)
    )
    cases.append({"prices": prices, "rules": rules.model_dump(), "profit": round(earned, 4)})
Path("web/lib/battery.cases.json").write_text(json.dumps(cases))
