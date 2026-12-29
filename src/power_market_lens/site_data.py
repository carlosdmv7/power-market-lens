"""Everything the public site shows, written as static JSON files.

    python -m power_market_lens.site_data web/public/data

The site has no server and no database: this job reads the marts once, after
they change, and the pages work from the files. Prices are integers in cents, so
two and a half years of one zone is a small download the browser can run the
battery on.
"""

import argparse
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
import json
import logging
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from power_market_lens.battery import forecast
from power_market_lens.battery.backtest import ZONE, read_inputs
from power_market_lens.battery.config import BatteryConfig, load_battery_config
from power_market_lens.config import load_settings
from power_market_lens.ingest.warehouse import connect

log = logging.getLogger(__name__)

REPLAY_DAYS = 14
BAND_DAYS = 90  # recent forecasts the price band is measured on
ARCHIVE_DAYS = 60  # past plans a visitor can open
MIN_ZONES, MIN_TRACK_DAYS, MAX_AGE = 12, 300, timedelta(days=3)

# The model's inputs in words a visitor can use. Every feature belongs to one.
DRIVERS = {
    "wind": ("wind",),
    "sun": ("sun",),
    "temperature": ("temperature",),
    "neighbours": ("FR_", "DE-LU_"),
    "calendar": ("hour_of_day", "weekday", "is_weekend", "year_"),
    "recent_prices": ("lag_", "yesterday_", "week_", "base"),
}


class ThinExport(RuntimeError):
    """The data is not fit to publish: keep the site that is already up."""


def driver_of(feature: str) -> str:
    return next(name for name, starts in DRIVERS.items() if feature.startswith(starts))


def _numbers(values: Iterable[float | None], digits: int = 2) -> list[float | None]:
    return [None if v is None or pd.isna(v) else round(float(v), digits) for v in values]


def zone_prices(con: duckdb.DuckDBPyConnection, zone: str) -> dict:
    """Hourly prices as cents, day after day, with the days that are not 24 hours."""
    rows = con.execute(
        """
        select delivery_date_local as day, any_value(hours_in_delivery_day) as hours,
               list(price_eur_mwh order by hour_start_utc) as prices
        from marts.fct_day_ahead_price_hourly
        where zone_code = ? and delivery_date_local >= date '2024-01-01'
        group by 1 order by 1
        """,
        [zone],
    ).fetchall()
    known = {day: (hours, prices) for day, hours, prices in rows}
    first, last = rows[0][0], rows[-1][0]
    cents: list[int | None] = []
    odd: dict[str, int] = {}
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        hours, prices = known.get(day, (24, []))
        if len(prices) != hours or any(p is None for p in prices):
            prices = [None] * hours  # an incomplete day is not planned
        if hours != 24:
            odd[day.isoformat()] = hours
        cents.extend(None if p is None else round(p * 100) for p in prices)
    return {"zone": zone, "first_day": first.isoformat(), "odd_days": odd, "cents": cents}


def track_record(con: duckdb.DuckDBPyConnection) -> dict:
    """Daily profit per strategy. Backtest and live are two lists, never one."""
    frame = con.execute(
        """
        select run_type, strategy, delivery_date_local as day, net_profit_eur as eur, mae_eur_mwh
        from marts.fct_battery_profit_daily where zone_code = ? order by day
        """,
        [ZONE],
    ).df()
    out = {}
    for run_type in ("backtest", "live"):
        part = frame[frame["run_type"] == run_type]
        if run_type == "live":  # perfect foresight only exists afterwards
            best = frame[frame["strategy"].eq("perfect_foresight") & frame["day"].isin(part["day"])]
            part = pd.concat([part, best])
        profit = part.pivot(index="day", columns="strategy", values="eur").sort_index()
        errors = part.pivot(index="day", columns="strategy", values="mae_eur_mwh").sort_index()
        out[run_type] = {
            "days": [f"{day:%Y-%m-%d}" for day in profit.index],
            "profit": {name: _numbers(profit[name]) for name in profit},
            "error": {
                name: _numbers(errors[name])
                for name in ("naive", "week_average", "model")
                if name in errors
            },
        }
    return out


def plans(con: duckdb.DuckDBPyConnection, config: BatteryConfig) -> dict:
    """The newest plan, the ones before it, and why the model expected those prices."""
    frame = con.execute(
        """
        select s.strategy, s.run_type, s.hour_start_utc, s.charge_mwh, s.discharge_mwh,
               s.price_forecast_eur_mwh as forecast, p.price_eur_mwh as price,
               s.wear_cost_eur_per_mwh as wear, s.loaded_at
        from staging.stg_battery__schedules as s
        left join marts.fct_day_ahead_price_hourly as p
            on s.hour_start_utc = p.hour_start_utc and p.zone_code = ?
        where s.strategy in ('model', 'week_average', 'perfect_foresight')
        order by s.hour_start_utc
        """,
        [ZONE],
    ).df()
    utc = frame["hour_start_utc"].dt.tz_convert("UTC")
    frame["hour_start_utc"] = utc
    frame["day"] = utc.dt.tz_convert("Europe/Madrid").dt.date
    model = frame[frame["strategy"] == "model"]
    newest = model["day"].max()
    # A day planned live shows the live plan, the one that was really recorded.
    live_days = set(model.loc[model["run_type"] == "live", "day"])
    # Backtest rows only: they cover every day, and the two are never mixed.
    band = price_band(model[model["run_type"] == "backtest"])
    scored = {
        (run_type, strategy, day): round(eur, 2)
        for run_type, strategy, day, eur in con.execute(
            "select run_type, strategy, delivery_date_local, net_profit_eur "
            "from marts.fct_battery_profit_daily where zone_code = ?",
            [ZONE],
        ).fetchall()
    }

    _, features = read_inputs(con, config, newest)
    booster = forecast.fit(
        features[
            features.index.get_level_values("day") < pd.Timestamp(newest).to_period("M").start_time
        ]
    )
    out = []
    for offset in range(ARCHIVE_DAYS):
        day = newest - timedelta(days=offset)
        run_type = "live" if day in live_days else "backtest"
        rows = model[(model["day"] == day) & (model["run_type"] == run_type)]
        if rows.empty:
            continue
        best = frame[(frame["strategy"] == "perfect_foresight") & (frame["day"] == day)]
        average = frame[
            (frame["strategy"] == "week_average")
            & (frame["day"] == day)
            & (frame["run_type"] == run_type)
        ]
        hours = rows["hour_start_utc"].dt.tz_convert("Europe/Madrid").dt.hour
        entry = {
            "day": day.isoformat(),
            "run_type": run_type,
            "recorded_at": f"{rows['loaded_at'].max().tz_convert('UTC'):%Y-%m-%dT%H:%MZ}"
            if run_type == "live"
            else None,
            "hour": hours.tolist(),
            "forecast": _numbers(rows["forecast"]),
            "low": _numbers(rows["forecast"].to_numpy() + band.loc[hours, 0.1].to_numpy()),
            "high": _numbers(rows["forecast"].to_numpy() + band.loc[hours, 0.9].to_numpy()),
            "price": _numbers(rows["price"]),
            "charge": _numbers(rows["charge_mwh"], 4),
            "discharge": _numbers(rows["discharge_mwh"], 4),
            "best_charge": _numbers(best["charge_mwh"], 4),
            "best_discharge": _numbers(best["discharge_mwh"], 4),
            "average_charge": _numbers(average["charge_mwh"], 4),
            "average_discharge": _numbers(average["discharge_mwh"], 4),
            "wear": float(rows["wear"].iloc[0]),
            # Calculated in dbt, like all of the battery's money. None until scored.
            "profit": {
                "model": scored.get((run_type, "model", day)),
                "average": scored.get((run_type, "week_average", day)),
                "best": scored.get(("backtest", "perfect_foresight", day)),
            },
        }
        # Only this month's days: earlier plans came from an earlier model.
        if (day.year, day.month) == (newest.year, newest.month):
            entry["why"] = explain(booster, features.loc[[pd.Timestamp(day)]], hours.tolist())
        out.append(entry)
    return {"plans": out, "band_days": BAND_DAYS}


def price_band(model: pd.DataFrame) -> pd.DataFrame:
    """Where 80% of recent prices fell around the forecast, per local hour."""
    known = model.dropna(subset=["price"])
    recent = known[known["day"] > known["day"].max() - timedelta(days=BAND_DAYS)]
    hour = recent["hour_start_utc"].dt.tz_convert("Europe/Madrid").dt.hour
    return (recent["price"] - recent["forecast"]).groupby(hour).quantile([0.1, 0.9]).unstack()


def explain(models: list, rows: pd.DataFrame, hours: list[int]) -> dict[str, list[float]]:
    """How far each group of inputs moves the forecast from the usual, EUR/MWh.

    SHAP values, which LightGBM computes itself. They explain the model, not the
    market.
    """
    names = forecast.feature_names(rows)
    values = np.mean(
        [m.booster_.predict(rows[names], pred_contrib=True)[:, :-1] for m in models], axis=0
    )
    by_driver = pd.DataFrame(values, columns=[driver_of(n) for n in names]).T.groupby(level=0).sum()
    return {name: _numbers(by_driver.loc[name, hours], 1) for name in DRIVERS}


def replay(con: duckdb.DuckDBPyConnection) -> dict:
    """Two weeks of prices, flows and renewable share, hour by hour, for the map."""
    last = con.execute(
        "select min(d) from (select max(hour_start_utc) as d "
        "from marts.fct_day_ahead_price_hourly group by zone_code)"
    ).fetchone()[0]
    end = last.astimezone(UTC)
    hours = [end - timedelta(hours=h) for h in range(REPLAY_DAYS * 24 - 1, -1, -1)]
    index = pd.DatetimeIndex(hours)

    def wide(sql: str, columns: str, values: str) -> pd.DataFrame:
        frame = con.execute(sql, [hours[0]]).df()
        frame["hour_start_utc"] = frame["hour_start_utc"].dt.tz_convert("UTC")
        return frame.pivot(index="hour_start_utc", columns=columns, values=values).reindex(index)

    prices = wide(
        "select zone_code, hour_start_utc, price_eur_mwh "
        "from marts.fct_day_ahead_price_hourly where hour_start_utc >= ?",
        "zone_code",
        "price_eur_mwh",
    )
    green = wide(
        "select zone_code, hour_start_utc, renewable_share "
        "from marts.fct_generation_mix_hourly where hour_start_utc >= ?",
        "zone_code",
        "renewable_share",
    )
    # A border between two modelled zones is reported from both sides: keep one.
    flows = wide(
        """
        select counterpart_code || '>' || zone_code as edge, hour_start_utc, net_import_mw
        from marts.fct_interchange_hourly
        where hour_start_utc >= ?
          and (zone_code < counterpart_code
               or counterpart_code not in (select zone_code from marts.dim_bidding_zone))
        """,
        "edge",
        "net_import_mw",
    )
    return {
        "start": f"{hours[0]:%Y-%m-%dT%H:%MZ}",
        "hours": len(hours),
        "prices": {zone: _numbers(prices[zone], 1) for zone in prices},
        "renewable": {zone: _numbers(green[zone], 2) for zone in green},
        "flows": {edge: _numbers(flows[edge], 0) for edge in flows},
    }


def build(con: duckdb.DuckDBPyConnection, config: BatteryConfig, now: datetime) -> dict[str, dict]:
    zones = con.execute(
        "select zone_code, zone_name, country_name from marts.dim_bidding_zone order by 1"
    ).fetchall()
    files = {f"prices/{code}": zone_prices(con, code) for code, _, _ in zones}
    files["track"] = track_record(con)
    files["plans"] = plans(con, config)
    files["replay"] = replay(con)
    newest = max(
        date.fromisoformat(f["first_day"])
        + timedelta(
            days=(len(f["cents"]) - sum(f["odd_days"].values())) // 24 + len(f["odd_days"]) - 1
        )
        for name, f in files.items()
        if name.startswith("prices/")
    )
    files["meta"] = {
        "generated_at": f"{now:%Y-%m-%dT%H:%MZ}",
        "prices_through": newest.isoformat(),
        "zones": [{"code": c, "name": n, "country": k} for c, n, k in zones],
        "battery": config.battery.model_dump(),
    }
    check(files, newest, now)
    return files


def check(files: dict[str, dict], newest: date, now: datetime) -> None:
    """Refuse a thin export, so a broken warehouse leaves the last good site up."""
    problems = []
    if len(files["meta"]["zones"]) < MIN_ZONES:
        problems.append(f"only {len(files['meta']['zones'])} zones")
    if len(files["track"]["backtest"]["days"]) < MIN_TRACK_DAYS:
        problems.append(f"only {len(files['track']['backtest']['days'])} days of track record")
    if now.date() - newest > MAX_AGE:
        problems.append(f"the newest prices are for {newest}")
    if not files["plans"]["plans"]:
        problems.append("no plan")
    if problems:
        raise ThinExport("; ".join(problems))


def write(files: dict[str, dict], folder: Path) -> None:
    for name, content in files.items():
        path = folder / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        # allow_nan=False: NaN is not JSON, and a browser would reject the file.
        path.write_text(json.dumps(content, separators=(",", ":"), allow_nan=False))
        log.info("%s: %.0f kB", path, path.stat().st_size / 1000)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    with connect(settings) as con:
        write(build(con, load_battery_config(), datetime.now(UTC)), folder)


if __name__ == "__main__":
    main()
