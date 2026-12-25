"""Battery page: what a simulated battery in Spain would have earned (ADR-013).

Backtest only. Live results, when they exist, get their own section: the two
are never added up or drawn as one line.
"""

import charts
import data
import pandas as pd
import streamlit as st
import theme

REPO_URL = "https://github.com/carlosdmv7/power-market-lens"

PERFECT, NAIVE, FIXED = "Perfect foresight", "Same hour last week", "Fixed hours"
NAMES = {"perfect_foresight": PERFECT, "naive": NAIVE, "fixed_hours": FIXED}
COLORS = {PERFECT: theme.INK_MUTED, NAIVE: theme.RUST_500, FIXED: theme.TEAL_500}

config = data.battery_config()
rules = config["battery"]
size = f"{rules['power_mw']:g} MW / {rules['capacity_mwh']:g} MWh"

TITLE = "What a battery would have earned in Spain"
SUBTITLE = (
    f"A simulated {size} battery buys in the cheap hours and sells in the dear ones, once a "
    "day. Each schedule is made as if before the day-ahead auction, then paid at the published "
    "prices."
)

daily = data.battery_daily()
if daily.empty:
    theme.render_header(TITLE, SUBTITLE)
    st.info("The battery backtest is not in the warehouse yet.")
    theme.render_footer(repo_url=REPO_URL)
    st.stop()

daily["day"] = pd.to_datetime(daily["delivery_date_local"])
daily["name"] = daily["strategy"].map(NAMES)
first, last = daily["day"].min(), daily["day"].max()


def totals(rows: pd.DataFrame) -> pd.DataFrame:
    """Profit and capture ratio per strategy: a ratio of sums, never a mean of
    daily ratios (ADR-013)."""
    sums = rows.groupby("name")[["net_profit_eur", "perfect_foresight_net_profit_eur"]].sum()
    sums["capture"] = sums["net_profit_eur"] / sums["perfect_foresight_net_profit_eur"]
    return sums


overall = totals(daily)

theme.render_header(
    TITLE,
    SUBTITLE,
    facts=[
        theme.StripItem("Backtest", f"{first:%d %b %Y} – {last:%d %b %Y}"),
        theme.StripItem("Days", f"{daily['day'].nunique():,}"),
    ],
)

# ── The answer first ──────────────────────────────────────────────────────────
theme.lede(
    f"Expecting each hour to cost what it did a week earlier, the battery would have earned "
    f"€{overall.loc[NAIVE, 'net_profit_eur']:,.0f}: {overall.loc[NAIVE, 'capture']:.0%} of the "
    f"€{overall.loc[PERFECT, 'net_profit_eur']:,.0f} possible.",
    f"Trading the same hours every day, with no forecast at all, reaches "
    f"{overall.loc[FIXED, 'capture']:.0%}. A forecasting model has to beat both.",
)

EXPLAINED = {
    PERFECT: "Knows the published prices in advance. Nobody can: it is the ceiling.",
    NAIVE: "Expects the price of the same local hour a week earlier.",
    FIXED: "Expects no price: buys and sells at the same local hours every day.",
}
for column, (name, explanation) in zip(st.columns(3), EXPLAINED.items(), strict=True):
    column.metric(name, f"€{overall.loc[name, 'net_profit_eur']:,.0f}", help=explanation)
    column.caption(
        "The most possible"
        if name == PERFECT
        else f"Captures {overall.loc[name, 'capture']:.1%} of the possible profit"
    )

# ── Over time ─────────────────────────────────────────────────────────────────
theme.section("Net profit, added up")
daily["cumulative_eur"] = daily.groupby("name")["net_profit_eur"].cumsum()
theme.altair_chart(charts.battery_profit_chart(daily[["day", "name", "cumulative_eur"]], COLORS))

theme.section("Capture ratio by year")
by_year = pd.concat(
    {year: totals(rows)["capture"] for year, rows in daily.groupby(daily["day"].dt.year)}, axis=1
)
possible = daily[daily["name"] == PERFECT].groupby(daily["day"].dt.year)["net_profit_eur"].sum()
table = pd.DataFrame(
    {
        "Year": [str(year) for year in by_year.columns],
        "Possible profit": [f"€{possible[year]:,.0f}" for year in by_year.columns],
        NAIVE: [f"{by_year.loc[NAIVE, year]:.1%}" for year in by_year.columns],
        FIXED: [f"{by_year.loc[FIXED, year]:.1%}" for year in by_year.columns],
    }
)
st.dataframe(table, hide_index=True, width="stretch")
st.caption(
    "Capture ratio: the strategy's net profit divided by perfect foresight's, both added up "
    f"over the year. {first:%Y} starts on {first.day} {first:%B}, and {last:%Y} runs to "
    f"{last.day} {last:%B}."
)

# ── One day ───────────────────────────────────────────────────────────────────
theme.section("One day, hour by hour")
day_column, strategy_column = st.columns([1, 2])
day = day_column.date_input(
    "Delivery day", value=last.date(), min_value=first.date(), max_value=last.date()
)
strategy = strategy_column.radio(
    "Strategy", list(NAMES), index=1, format_func=NAMES.get, horizontal=True
)
hours = data.battery_day(strategy, day)
if hours.empty:
    st.info("This day was not planned: its prices, or those of a week earlier, are incomplete.")
else:
    hours["time"] = hours["hour_start_utc"].dt.tz_convert("UTC").dt.tz_localize(
        None
    ) + pd.to_timedelta(hours["utc_offset_minutes"], unit="min")
    best = daily.loc[
        (daily["day"] == pd.Timestamp(day)) & (daily["name"] == PERFECT), "net_profit_eur"
    ].iloc[0]
    profit = hours["net_profit_eur"].sum()
    if hours["discharge_mwh"].sum() == 0:
        st.markdown("The battery stayed idle: no pair of hours paid for the losses and the wear.")
    else:
        st.markdown(
            f"{'Earned' if profit >= 0 else 'Lost'} **€{abs(profit):,.2f}**; "
            f"the most possible that day was €{best:,.2f}."
        )
    for chart in charts.battery_day_charts(hours):
        theme.altair_chart(chart)
    st.caption("Spanish local time. Above, the published price; below, energy bought and sold.")

st.markdown("")
with st.expander("What the simulation assumes, and what it leaves out"):
    fixed = config["fixed_hours"]
    st.markdown(
        f"- {rules['round_trip_efficiency']:.0%} of the energy bought can be sold, one full "
        f"cycle a day at most, and €{rules['wear_cost_eur_per_mwh']:g} of wear per MWh sold.\n"
        "- The battery starts and ends every day empty.\n"
        f"- Fixed hours buys from {fixed['charge'][0]}:00 and sells from "
        f"{fixed['discharge'][0]}:00.\n"
        "- It never moves the price and its schedule is always accepted. Grid fees, taxes and "
        "imbalance costs are left out, so this is not what a real battery would take home.\n"
        "- It is a backtest: it was calculated afterwards, using only the prices each strategy "
        "could have known, except for perfect foresight."
    )
theme.render_footer(repo_url=REPO_URL)
