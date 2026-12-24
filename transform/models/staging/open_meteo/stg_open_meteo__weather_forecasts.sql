-- One row per point, hour and lead time: the latest version of each forecast.
-- Raw holds a row per version (append-only, ADR-011); the newest load wins.
-- The weather model is part of the key, so changing it adds rows instead of
-- silently replacing the history a forecast was trained on.

with source as (
    select * from {{ source('open_meteo', 'weather_forecasts') }}
),

latest as (
    select *
    from source
    qualify row_number() over (
        partition by point_id, weather_model, valid_hour_utc, lead_time_hours
        order by _loaded_at desc
    ) = 1
)

select
    point_id,
    latitude,
    longitude,
    weather_model,
    valid_hour_utc,
    lead_time_hours,
    valid_hour_utc - lead_time_hours * interval 1 hour as nominal_issue_utc,
    wind_speed_100m_kmh,
    shortwave_radiation_wm2,
    temperature_2m_c,
    _loaded_at as loaded_at
from latest
