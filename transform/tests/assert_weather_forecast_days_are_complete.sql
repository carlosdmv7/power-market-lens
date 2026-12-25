-- Every UTC day between a series' first and newest has its 24 hours. The newest
-- day is left out: the model run its last hours come from may not be published
-- yet when the pipeline runs. Returns the incomplete days.

with hours_per_day as (
    select
        point_id,
        weather_model,
        lead_time_hours,
        cast(valid_hour_utc at time zone 'UTC' as date) as utc_day,
        count(*) as n_hours
    from {{ ref('stg_open_meteo__weather_forecasts') }}
    group by all
),

bounds as (
    select
        point_id,
        weather_model,
        lead_time_hours,
        min(utc_day) as first_day,
        max(utc_day) as newest_day
    from hours_per_day
    group by all
),

calendar as (
    select
        point_id,
        weather_model,
        lead_time_hours,
        cast(
            unnest(
                generate_series(
                    cast(first_day as timestamp),
                    cast(newest_day - 1 as timestamp),
                    interval 1 day
                )
            ) as date
        ) as utc_day
    from bounds
)

select
    calendar.point_id,
    calendar.weather_model,
    calendar.lead_time_hours,
    calendar.utc_day,
    coalesce(hours_per_day.n_hours, 0) as n_hours
from calendar
left join hours_per_day
    on
        calendar.point_id = hours_per_day.point_id
        and calendar.weather_model = hours_per_day.weather_model
        and calendar.lead_time_hours = hours_per_day.lead_time_hours
        and calendar.utc_day = hours_per_day.utc_day
where coalesce(hours_per_day.n_hours, 0) != 24
