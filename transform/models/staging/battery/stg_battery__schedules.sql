-- One row per strategy, run type and hour: the latest version of each schedule.
-- Raw holds a row per version (append-only, ADR-011); the newest load wins.

with source as (
    select * from {{ source('battery', 'schedules') }}
),

latest as (
    select *
    from source
    qualify row_number() over (
        partition by strategy, run_type, hour_start_utc
        order by _loaded_at desc
    ) = 1
)

select
    strategy,
    run_type,
    hour_start_utc,
    charge_mwh,
    discharge_mwh,
    soc_mwh,
    price_forecast_eur_mwh,
    wear_cost_eur_per_mwh,
    _loaded_at as loaded_at
from latest
