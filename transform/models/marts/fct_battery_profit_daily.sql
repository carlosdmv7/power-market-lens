-- Net profit of each battery strategy per local delivery day, beside what
-- perfect foresight earned that day (ADR-013). Grain: strategy × run type × day.
--
-- There is no daily capture ratio on purpose. Over any period it is
-- sum(net_profit_eur) / sum(perfect_foresight_net_profit_eur): a mean of daily
-- ratios would weigh a day worth 5 EUR like one worth 300, and is undefined
-- when perfect foresight earns nothing.

with hourly as (
    select * from {{ ref('fct_battery_schedule_hourly') }}
),

daily as (
    select
        strategy,
        run_type,
        zone_code,
        delivery_date_local,
        sum(charge_mwh) as charged_mwh,
        sum(discharge_mwh) as discharged_mwh,
        sum(sales_eur) as sales_eur,
        sum(purchases_eur) as purchases_eur,
        sum(wear_cost_eur) as wear_cost_eur,
        sum(net_profit_eur) as net_profit_eur,
        avg(abs(price_forecast_eur_mwh - price_eur_mwh)) as mae_eur_mwh
    from hourly
    group by strategy, run_type, zone_code, delivery_date_local
    -- A day counts once every hour is planned and priced: sum() skips nulls, so
    -- half a day would otherwise pass as a poor one.
    having count(net_profit_eur) = any_value(hours_in_delivery_day)
),

-- Perfect foresight only exists afterwards, so it is always a backtest, and it
-- is the yardstick for live days too.
perfect_foresight as (
    select
        delivery_date_local,
        net_profit_eur
    from daily
    where
        strategy = 'perfect_foresight'
        and run_type = 'backtest'
)

select
    daily.strategy,
    daily.run_type,
    daily.zone_code,
    daily.delivery_date_local,
    daily.charged_mwh,
    daily.discharged_mwh,
    daily.sales_eur,
    daily.purchases_eur,
    daily.wear_cost_eur,
    daily.net_profit_eur,
    perfect_foresight.net_profit_eur as perfect_foresight_net_profit_eur,
    daily.mae_eur_mwh
from daily
-- Inner join: a live day is priced by the pipeline some hours before the
-- backtest adds its yardstick. Until then it is not scored.
inner join perfect_foresight
    on daily.delivery_date_local = perfect_foresight.delivery_date_local
