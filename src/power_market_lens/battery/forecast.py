"""The Spanish day-ahead price forecast behind the battery's plan (ADR-013).

For delivery day D it uses only what is known on the morning of D-1:

- published prices up to D-1 (the auction for D-1 cleared on D-2);
- weather forecasts issued 48 hours ahead (ADR-014);
- the calendar.

The model is LightGBM. It predicts how far each hour will be from that hour's
mean over the last seven days, not the price itself: a tree cannot predict a
level it has never seen, and Spanish prices moved a lot between years.
"""

from datetime import date

import lightgbm as lgb
import numpy as np
import pandas as pd

TARGET = "price_eur_mwh"
LAGS = (1, 2, 3, 7, 14)
SEEDS = (1, 2, 3)

PARAMS = {
    "objective": "regression_l1",
    "learning_rate": 0.04,
    "num_leaves": 31,
    "min_child_samples": 40,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.7,
    "reg_lambda": 5.0,
    "n_estimators": 400,
    "verbosity": -1,
    "deterministic": True,
    "force_row_wise": True,
}


def daily_grid(prices: pd.DataFrame) -> pd.DataFrame:
    """One row per local day and one column per local hour 0-23.

    October's repeated hour is the mean of its two prices; the hour March skips
    takes the one before it, as in the naive strategy.
    """
    grid = prices.pivot_table(
        index="delivery_date_local", columns="delivery_hour_local", values=TARGET, aggfunc="mean"
    )
    grid.index = pd.DatetimeIndex(grid.index)
    return grid.reindex(columns=range(24)).ffill(axis=1).asfreq("D")


def weather_features(weather: pd.DataFrame, timezone: str) -> pd.DataFrame:
    """National wind, sun and temperature per local day and hour."""
    hourly = weather.pivot_table(
        index="valid_hour_utc",
        columns="point_id",
        values=["wind_speed_100m_kmh", "shortwave_radiation_wm2", "temperature_2m_c"],
    ).sort_index()
    hourly.index = pd.DatetimeIndex(hourly.index).tz_convert("UTC")
    # Every hour to the end of the last UTC day, even those not published yet.
    end = hourly.index[-1].normalize() + pd.Timedelta(hours=23)
    hourly = hourly.reindex(pd.date_range(hourly.index[0], end, freq="h", name="valid_hour_utc"))
    # 22:00 and 23:00 UTC are interpolated towards a run started on D-1, which
    # the live job may not have yet: they take the 21:00 value (ADR-014).
    late = hourly.index.hour >= 22
    earlier = hourly.mask(pd.Series(late, index=hourly.index), axis=0).ffill(limit=2)
    hourly = hourly.where(pd.Series(~late, index=hourly.index), earlier, axis=0)

    wind = hourly["wind_speed_100m_kmh"]
    # Radiation is the mean of the hour ending at its timestamp.
    sun = hourly["shortwave_radiation_wm2"].shift(-1, freq="h").reindex(hourly.index)
    out = pd.DataFrame(
        {
            "wind": wind.mean(axis=1),
            # A turbine's output grows with the cube of wind speed up to about
            # 45 km/h and is flat above it.
            "wind_power": ((wind.clip(upper=45) / 45) ** 3).mean(axis=1),
            "sun": sun.mean(axis=1),
            "temperature": hourly["temperature_2m_c"].mean(axis=1),
        }
    )
    local = out.index.tz_convert(timezone)
    out["day"] = local.tz_localize(None).normalize()
    out["hour"] = local.hour
    return out.groupby(["day", "hour"]).mean()


def build_features(
    prices: pd.DataFrame,
    weather: pd.DataFrame,
    neighbours: dict[str, pd.DataFrame],
    timezone: str = "Europe/Madrid",
    until: date | None = None,
) -> pd.DataFrame:
    """One row per local day and hour; `target` is missing for unpublished days.

    `until` adds days that have no price yet, so tomorrow can be forecast.
    """
    grid = daily_grid(prices)
    if until is not None and pd.Timestamp(until) > grid.index[-1]:
        grid = grid.reindex(pd.date_range(grid.index[0], pd.Timestamp(until), freq="D"))

    def long(frame: pd.DataFrame) -> pd.Series:
        return frame.stack(future_stack=True)

    base = grid.shift(1).rolling(7, min_periods=6).mean()
    columns = {"target": long(grid), "base": long(base)}
    for lag in LAGS:
        columns[f"lag_{lag}"] = long(grid.shift(lag) - base)
    yesterday = grid.shift(1)
    for name, values in {
        "yesterday_mean": yesterday.mean(axis=1),
        "yesterday_range": yesterday.max(axis=1) - yesterday.min(axis=1),
        "yesterday_last": yesterday[23],
        "week_mean": base.mean(axis=1),
        "week_range": base.max(axis=1) - base.min(axis=1),
    }.items():
        columns[name] = long(pd.DataFrame(dict.fromkeys(range(24), values)))
    for code, frame in neighbours.items():
        other = daily_grid(frame).reindex(grid.index)
        columns[f"{code}_yesterday"] = long(other.shift(1) - base)
    out = pd.DataFrame(columns)
    out.index.names = ["day", "hour"]

    sky = weather_features(weather, timezone)
    out = out.join(sky)
    # What matters is a windier or sunnier day than the ones in `base`.
    for name in ("wind_power", "sun", "temperature"):
        by_day = out[name].unstack("hour").ffill(axis=1)
        out[f"{name}_day"] = long(
            pd.DataFrame({hour: by_day.mean(axis=1) for hour in range(24)})
        ).to_numpy()
        change = by_day - by_day.shift(1).rolling(7, min_periods=5).mean()
        out[f"{name}_change"] = long(change).to_numpy()
        out[f"{name}_day_change"] = long(
            pd.DataFrame({hour: change.mean(axis=1) for hour in range(24)})
        ).to_numpy()

    days = out.index.get_level_values("day")
    out["hour_of_day"] = out.index.get_level_values("hour")
    out["weekday"] = days.weekday
    out["is_weekend"] = (days.weekday >= 5).astype(int)
    out["year_sin"] = np.sin(2 * np.pi * days.dayofyear / 365.25)
    out["year_cos"] = np.cos(2 * np.pi * days.dayofyear / 365.25)
    return out


def feature_names(features: pd.DataFrame) -> list[str]:
    return [name for name in features.columns if name != "target"]


def fit(training: pd.DataFrame, **overrides: object) -> list[lgb.LGBMRegressor]:
    """A few models that differ only in their seed; their mean is steadier."""
    rows = training.dropna(subset=["target", "base", "wind"])
    x, y = rows[feature_names(rows)], rows["target"] - rows["base"]
    return [
        lgb.LGBMRegressor(**{**PARAMS, "random_state": s, **overrides}).fit(x, y) for s in SEEDS
    ]


def predict(models: list[lgb.LGBMRegressor], rows: pd.DataFrame) -> pd.Series:
    x = rows[feature_names(rows)]
    change = np.mean([model.predict(x) for model in models], axis=0)
    return pd.Series(rows["base"].to_numpy() + change, index=rows.index)


def rolling_forecast(features: pd.DataFrame, first: date, last: date, **overrides) -> pd.Series:
    """Forecast each month with models trained only on the days before it."""
    parts = []
    days = features.index.get_level_values("day")
    for month in pd.period_range(first, last, freq="M"):
        start = max(month.start_time, pd.Timestamp(first))
        end = min(month.end_time.normalize(), pd.Timestamp(last))
        # Always cut at the first of the month, whatever `first` is: re-running a
        # few days, or planning tomorrow, must give the forecast of a full run.
        models = fit(features[days < month.start_time], **overrides)
        parts.append(predict(models, features[(days >= start) & (days <= end)]))
    return pd.concat(parts)
