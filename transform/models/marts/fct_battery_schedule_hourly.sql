-- What each battery strategy did in each hour, and what it earned at the
-- published price (ADR-013). Grain: strategy × run type × UTC hour.
-- This is the only place where the battery's money is calculated.

with schedules as (
    select * from {{ ref('stg_battery__schedules') }}
),

prices as (
    select * from {{ ref('fct_day_ahead_price_hourly') }}
    where zone_code = 'ES'
),

spain as (
    select * from {{ ref('bidding_zones') }}
    where zone_code = 'ES'
),

priced as (
    select
        schedules.strategy,
        schedules.run_type,
        spain.zone_code,
        schedules.hour_start_utc,
        {{ local_time_columns('schedules.hour_start_utc', 'spain.timezone') }},
        schedules.charge_mwh,
        schedules.discharge_mwh,
        schedules.soc_mwh,
        schedules.price_forecast_eur_mwh,
        prices.price_eur_mwh,
        schedules.discharge_mwh * prices.price_eur_mwh as sales_eur,
        schedules.charge_mwh * prices.price_eur_mwh as purchases_eur,
        schedules.discharge_mwh * schedules.wear_cost_eur_per_mwh as wear_cost_eur
    from schedules
    cross join spain
    -- Left join: a live schedule exists before its prices are published. Its
    -- money stays null until then, never zero.
    left join prices
        on schedules.hour_start_utc = prices.hour_start_utc
)

select
    *,
    sales_eur - purchases_eur - wear_cost_eur as net_profit_eur
from priced
