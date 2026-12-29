"""A made-up market for the battery's tests: prices for three zones and weather."""

import duckdb

from power_market_lens.battery.config import load_battery_config
from power_market_lens.ingest.warehouse import ensure_raw_tables


def fill_market(con: duckdb.DuckDBPyConnection, first: str, last: str) -> None:
    """Prices for every local day from `first` to `last`; weather one day longer.

    Cheapest at 14:00 local, dearest at 21:00, and different every day.
    """
    con.execute("create schema if not exists marts")
    con.execute(
        """
        create or replace table marts.fct_day_ahead_price_hourly as
        with hours as (
            select z.zone_code, ts as hour_start_utc,
                   cast(ts at time zone 'Europe/Madrid' as date) as delivery_date_local,
                   hour(ts at time zone 'Europe/Madrid') as delivery_hour_local
            from generate_series(cast(? as timestamp) at time zone 'Europe/Madrid',
                                 cast(? as timestamp) at time zone 'Europe/Madrid'
                                     + interval 26 hour,
                                 interval 1 hour) as t(ts),
                 (values ('ES'), ('FR'), ('DE-LU')) as z(zone_code)
        )
        select *, count(*) over (partition by zone_code, delivery_date_local)
                   as hours_in_delivery_day,
               case delivery_hour_local when 14 then 5 when 21 then 120 else 60 end
                   + dayofyear(delivery_date_local) / 10.0 as price_eur_mwh
        from hours
        where delivery_date_local <= cast(? as date)
        """,
        [first, last, last],
    )
    ensure_raw_tables(con)
    con.execute(
        """
        insert into raw.open_meteo_weather_forecasts by name
        select point_id, 0.0 as latitude, 0.0 as longitude, ? as weather_model,
               ts as valid_hour_utc, 48 as lead_time_hours,
               20 + 10 * sin(epoch(ts) / 90000) as wind_speed_100m_kmh,
               greatest(0, 500 * sin((hour(ts at time zone 'UTC') - 6) * pi() / 12))
                   as shortwave_radiation_wm2,
               12.0 as temperature_2m_c, now() as _loaded_at, 'test' as _source,
               ts as _window_start, ts as _window_end, 'test' as _run_id
        from generate_series(cast(? as timestamp) at time zone 'UTC' - interval 1 day,
                             cast(? as timestamp) at time zone 'UTC' + interval 2 day,
                             interval 1 hour) as t(ts),
             (values ('a'), ('b')) as p(point_id)
        """,
        [load_battery_config().weather.model, first, last],
    )
