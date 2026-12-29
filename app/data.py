"""Warehouse access for the app: one cached connection, cached queries.

The app only reads materialised marts (CLAUDE.md, stack). WAREHOUSE_PATH picks
the database: `md:power_prod` in production, any DuckDB file for local QA.
On Streamlit Community Cloud, root-level secrets are exposed as environment
variables, so MOTHERDUCK_TOKEN comes from the app's secrets there.
"""

from datetime import date
import json
import os
from pathlib import Path
import tomllib

import duckdb
import pandas as pd
import streamlit as st

DEFAULT_WAREHOUSE = "md:power_prod"
GEOMETRY = Path(__file__).parent / "assets" / "map_zones.geojson"  # ADR-005
BATTERY_CONFIG = Path(__file__).resolve().parents[1] / "config" / "battery.toml"  # ADR-013
CACHE_TTL_S = 600  # the pipeline runs daily; ten minutes of staleness is harmless


@st.cache_resource
def connection() -> duckdb.DuckDBPyConnection:
    path = os.getenv("WAREHOUSE_PATH", DEFAULT_WAREHOUSE)
    # Same rule as the dbt profiles: never let the server's zone leak in. It
    # is set in the connection's config, not with a SET statement: a SET is
    # local to one connection, and the cursors `_query` opens would not see it.
    config = {"TimeZone": "UTC"}
    if path.startswith("md:"):
        token = os.getenv("MOTHERDUCK_TOKEN")
        if not token:
            raise RuntimeError("MOTHERDUCK_TOKEN is not set")
        config["motherduck_token"] = token
    return duckdb.connect(path, read_only=not path.startswith("md:"), config=config)


def _query(sql: str, params: list | None = None) -> pd.DataFrame:
    # A cursor per query. The connection is cached once for the whole process,
    # and Streamlit runs each visitor's session in its own thread. A DuckDB
    # connection must not be used from two threads at once; a cursor is its
    # own connection to the same database, which is DuckDB's documented way
    # to share one database between threads.
    with connection().cursor() as cursor:
        return cursor.execute(sql, params or []).df()


@st.cache_data(ttl=CACHE_TTL_S)
def zone_names() -> dict[str, str]:
    """Display name by zone code, for zones with prices; empty before the first pipeline run.

    Ordered by country, then name, so Italy's seven zones sit together.
    """
    try:
        zones = _query(
            """
            select zone_code, zone_name
            from marts.dim_bidding_zone
            where zone_code in (select zone_code from marts.fct_day_ahead_price_hourly)
            order by country_name, zone_name
            """
        )
    except duckdb.CatalogException:
        # The marts do not exist until the first pipeline run has built them.
        return {}
    return dict(zip(zones["zone_code"], zones["zone_name"], strict=True))


@st.cache_data(ttl=CACHE_TTL_S)
def date_bounds(zone_code: str) -> tuple[date, date, date] | None:
    """First day, last day, and last complete day of the zone's prices.

    The last day can be short of hours: SDAC sets prices per market day in
    Brussels time, so a zone on another clock (Portugal) gets its latest
    local day one hour short until the next auction.
    """
    row = _query(
        """
        with days as (
            select delivery_date_local,
                   count(distinct hour_start_utc) = any_value(hours_in_delivery_day) as complete
            from marts.fct_day_ahead_price_hourly
            where zone_code = ?
            group by delivery_date_local
        )
        select min(delivery_date_local), max(delivery_date_local),
               max(delivery_date_local) filter (where complete)
        from days
        """,
        [zone_code],
    ).iloc[0]
    if pd.isna(row.iloc[0]):
        return None
    first, last, complete = (pd.Timestamp(value).date() for value in row)
    return first, last, complete


@st.cache_data(ttl=CACHE_TTL_S)
def hourly_prices(zone_code: str, start: date, end: date) -> pd.DataFrame:
    return _query(
        """
        select hour_start_utc, delivery_date_local, delivery_hour_local, utc_offset_minutes,
               price_eur_mwh, has_price_out_of_range, loaded_at
        from marts.fct_day_ahead_price_hourly
        where zone_code = ? and delivery_date_local between ? and ?
        order by hour_start_utc
        """,
        [zone_code, start, end],
    )


@st.cache_data(ttl=CACHE_TTL_S)
def hourly_generation(zone_code: str, start: date, end: date) -> pd.DataFrame:
    return _query(
        """
        select hour_start_utc, utc_offset_minutes, psr_type, psr_name, display_group,
               generation_mw
        from marts.fct_generation_hourly
        where zone_code = ? and delivery_date_local between ? and ?
            and generation_mw is not null
        order by hour_start_utc
        """,
        [zone_code, start, end],
    )


@st.cache_data(ttl=CACHE_TTL_S)
def hourly_mix_metrics(zone_code: str, start: date, end: date) -> pd.DataFrame:
    """Renewable and low-carbon share and carbon intensity per hour (ADR-004)."""
    return _query(
        """
        select hour_start_utc, utc_offset_minutes, production_mw, renewable_share,
               low_carbon_share, carbon_intensity_g_per_kwh, proxy_factor_share
        from marts.fct_generation_mix_hourly
        where zone_code = ? and delivery_date_local between ? and ?
            and production_mw > 0
        order by hour_start_utc
        """,
        [zone_code, start, end],
    )


@st.cache_data(ttl=CACHE_TTL_S)
def hourly_load(zone_code: str, start: date, end: date) -> pd.DataFrame:
    """Actual total load and the TSO's day-ahead forecast per hour."""
    return _query(
        """
        select hour_start_utc, utc_offset_minutes, actual_load_mw, forecast_load_mw,
               forecast_error_mw
        from marts.fct_load_hourly
        where zone_code = ? and delivery_date_local between ? and ?
        order by hour_start_utc
        """,
        [zone_code, start, end],
    )


@st.cache_data(ttl=CACHE_TTL_S)
def hourly_conditions(zone_code: str, start: date, end: date) -> pd.DataFrame:
    """How unusual each hour was for the zone, and the variables that made it
    so (ADR-008). Written by the pipeline's monitor, not by dbt; empty until
    the monitor has run."""
    try:
        return _query(
            """
            select hour_start_utc, utc_offset_minutes, unusualness, is_unusual, statistic,
                   driver_1, driver_1_z, driver_2, driver_2_z, driver_3, driver_3_z
            from monitor.system_conditions_hourly
            where zone_code = ? and delivery_date_local between ? and ?
            order by hour_start_utc
            """,
            [zone_code, start, end],
        )
    except duckdb.CatalogException:
        return pd.DataFrame()


@st.cache_data
def zone_geometry() -> list[dict]:
    """The map's GeoJSON features: modelled zones, neighbours, context land."""
    return json.loads(GEOMETRY.read_text())["features"]


@st.cache_data(ttl=CACHE_TTL_S)
def price_days() -> tuple[date, date, date] | None:
    """First and last delivery day in the warehouse, and the last day every
    zone has complete: the map's default, so no zone is drawn half-known."""
    try:
        row = _query(
            """
            with days as (
                select zone_code, delivery_date_local,
                       count(distinct hour_start_utc) = any_value(hours_in_delivery_day)
                           as complete
                from marts.fct_day_ahead_price_hourly
                group by zone_code, delivery_date_local
            ),
            all_complete as (
                select delivery_date_local
                from days
                group by delivery_date_local
                having count(*) filter (where complete)
                    = (select count(distinct zone_code) from days)
            )
            select min(delivery_date_local), max(delivery_date_local),
                   (select max(delivery_date_local) from all_complete)
            from days
            """
        ).iloc[0]
    except duckdb.CatalogException:
        return None
    if pd.isna(row.iloc[0]):
        return None
    first, last = (pd.Timestamp(value).date() for value in row.iloc[:2])
    # No day complete everywhere (a zone only just added): fall back to the last.
    complete = pd.Timestamp(row.iloc[2]).date() if not pd.isna(row.iloc[2]) else last
    return first, last, complete


@st.cache_data(ttl=CACHE_TTL_S)
def daily_zone_prices(day: date) -> pd.DataFrame:
    """One row per zone for a local delivery day: mean, lowest and highest hour."""
    return _query(
        """
        select zone_code,
               avg(price_eur_mwh) as price_eur_mwh,
               min(price_eur_mwh) as min_price_eur_mwh,
               max(price_eur_mwh) as max_price_eur_mwh,
               count(*) as n_hours,
               any_value(hours_in_delivery_day) as hours_in_delivery_day
        from marts.fct_day_ahead_price_hourly
        where delivery_date_local = ?
        group by zone_code
        order by price_eur_mwh desc
        """,
        [day],
    )


@st.cache_data(ttl=CACHE_TTL_S)
def household_prices() -> pd.DataFrame:
    """Every half-year's household price per country and band, split into the
    price before taxes, taxes and levies, and VAT (Eurostat nrg_pc_204).

    A few thousand rows in all, so the page filters in pandas. Empty until the
    pipeline has built the mart.
    """
    try:
        return _query(
            """
            select country_code, country_name, period_code, period_start_date, band_code,
                   band_label, price_excl_taxes_eur_kwh, taxes_and_levies_eur_kwh, vat_eur_kwh,
                   price_incl_all_taxes_eur_kwh, source_updated_at
            from marts.fct_household_price_halfyearly
            where price_incl_all_taxes_eur_kwh is not null
            order by period_start_date, country_code, band_code
            """
        )
    except duckdb.CatalogException:
        return pd.DataFrame()


@st.cache_data(ttl=CACHE_TTL_S)
def household_price_components() -> pd.DataFrame:
    """The four components of the household price per country, year and band
    (Eurostat nrg_pc_204_c). Compiled yearly by another method: never combined
    with `household_prices` in one figure (ADR-010). Empty until built."""
    try:
        return _query(
            """
            select country_code, country_name, year, band_code, component, component_eur_kwh,
                   share_of_total
            from marts.fct_household_price_components_yearly
            order by year, country_code, band_code, component
            """
        )
    except duckdb.CatalogException:
        return pd.DataFrame()


@st.cache_data
def battery_config() -> dict:
    """The simulated battery's rules, from the file the backtest reads."""
    return tomllib.loads(BATTERY_CONFIG.read_text())


@st.cache_data(ttl=CACHE_TTL_S)
def battery_daily() -> pd.DataFrame:
    """Backtested profit per battery strategy and local day (ADR-013). Live
    days are left out: the two are never added up. Empty until built."""
    try:
        return _query(
            """
            select strategy, delivery_date_local, discharged_mwh, net_profit_eur,
                   perfect_foresight_net_profit_eur, mae_eur_mwh
            from marts.fct_battery_profit_daily
            where run_type = 'backtest'
            order by delivery_date_local, strategy
            """
        )
    except duckdb.CatalogException:
        return pd.DataFrame()


@st.cache_data(ttl=CACHE_TTL_S)
def battery_day(strategy: str, day: date) -> pd.DataFrame:
    """One strategy's backtested schedule for one local day, hour by hour."""
    return _query(
        """
        select hour_start_utc, utc_offset_minutes, charge_mwh, discharge_mwh, soc_mwh,
               price_eur_mwh, net_profit_eur
        from marts.fct_battery_schedule_hourly
        where run_type = 'backtest' and strategy = ? and delivery_date_local = ?
        order by hour_start_utc
        """,
        [strategy, day],
    )


@st.cache_data(ttl=CACHE_TTL_S)
def daily_net_flows(day: date) -> pd.DataFrame:
    """Mean net physical flow per border over a local delivery day, as
    source → target (the importer), MW. Empty until the interchange mart exists.

    A border between two modelled zones is in the mart from both sides; the
    side whose code sorts first is kept, so each border appears once. The day
    is that side's local day.
    """
    try:
        flows = _query(
            """
            select zone_code, counterpart_code,
                   avg(net_import_mw) as net_import_mw,
                   count(net_import_mw) as n_hours
            from marts.fct_interchange_hourly
            where delivery_date_local = ?
                and (not is_counterpart_modelled or zone_code < counterpart_code)
            group by zone_code, counterpart_code
            having count(net_import_mw) > 0
            """,
            [day],
        )
    except duckdb.CatalogException:
        return pd.DataFrame(columns=["source", "target", "net_mw", "n_hours"])
    imports = flows["net_import_mw"] > 0
    return pd.DataFrame(
        {
            "source": flows["counterpart_code"].where(imports, flows["zone_code"]),
            "target": flows["zone_code"].where(imports, flows["counterpart_code"]),
            "net_mw": flows["net_import_mw"].abs(),
            "n_hours": flows["n_hours"],
        }
    )
