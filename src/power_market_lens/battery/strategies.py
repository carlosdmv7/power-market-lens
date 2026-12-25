"""What each strategy believes tomorrow's prices are (ADR-013).

A strategy is only a list of prices for one local delivery day. The optimiser
turns it into a schedule, the same way for all of them, so a difference in
profit can only come from the prices.

- perfect_foresight: the published prices. Nobody can have them in time: it is
  the most this battery could have earned, and the capture ratio's denominator.
- naive: the price of the same local hour a week earlier. A week keeps weekdays
  with weekdays, and those prices were published eight days before delivery.
- fixed_hours: the same hours every day, from the configuration. It shows what
  the usual shape of the day earns with no forecast at all.
"""

from datetime import date, timedelta
from typing import Literal, get_args

import pandas as pd

from power_market_lens.battery.config import FixedHours

Strategy = Literal["perfect_foresight", "naive", "fixed_hours"]
STRATEGIES: tuple[Strategy, ...] = get_args(Strategy)

NAIVE_LAG = timedelta(days=7)

# The made-up day behind fixed_hours, EUR/MWh. Only the order matters, and gaps
# far wider than the wear cost and the losses make the optimiser always trade.
CHEAP, NEUTRAL, DEAR = 0.0, 500.0, 1000.0

# Local hour -> price, for one delivery day. The hour that repeats in October is
# a list of two; the one March skips is absent.
DayPrices = dict[int, list[float]]


def naive_prices(local_hours: list[int], week_before: DayPrices) -> list[float]:
    """The prices of the same local hours a week earlier.

    The clock changes on one day of the pair at most. An hour the earlier day
    skipped takes the hour before it; an hour it had twice, the mean of both.
    """
    prices = []
    for hour in local_hours:
        values = week_before.get(hour) or week_before[hour - 1]
        prices.append(sum(values) / len(values))
    return prices


def fixed_hours_prices(local_hours: list[int], hours: FixedHours) -> list[float]:
    """An invented day, cheap in the charging hours and dear in the selling ones."""
    return [
        CHEAP if hour in hours.charge else DEAR if hour in hours.discharge else NEUTRAL
        for hour in local_hours
    ]


def by_day(prices: pd.DataFrame) -> dict[date, pd.DataFrame]:
    """The complete delivery days, each with its hours in order.

    A day short of hours is left out: the optimiser would plan a shorter day
    than the battery lives through.
    """
    days = {}
    for day, hours in prices.groupby("delivery_date_local"):
        if len(hours) == hours["hours_in_delivery_day"].iloc[0]:
            days[pd.Timestamp(day).date()] = hours.sort_values("hour_start_utc")
    return days


def day_prices(hours: pd.DataFrame) -> DayPrices:
    return hours.groupby("delivery_hour_local")["price_eur_mwh"].apply(list).to_dict()
