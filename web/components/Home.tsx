"use client";
import Link from "next/link";
import { useState } from "react";
import { profit } from "@/lib/battery";
import type { Plan } from "@/lib/data";
import { eur, longDay, num, pct, shortDay, spans } from "@/lib/format";
import { DayChart } from "./DayChart";
import { Page } from "./Page";
import { Why } from "./Why";

export function Home({ plans, captured }: { plans: Plan[]; captured: { model: number; average: number; days: number } }) {
  const [index, setIndex] = useState(0);
  const plan = plans[index]!;
  // Real money comes from dbt. Only the expectation is worked out here.
  const expected = profit(plan, plan.forecast, plan.wear);
  const { model: real, average, best } = plan.profit;
  const known = real !== null && average !== null && best !== null;
  const buys = spans(plan.hour, plan.charge);
  const sells = spans(plan.hour, plan.discharge);

  return (
    <Page hero={
      <div className="herogrid">
        <div>
          <p className="kicker">
            <span>{longDay(plan.day)} · Spain</span>
            <span className="tag">{plan.run_type === "live" ? `Recorded ${plan.recorded_at!.slice(11, 16)} UTC, before the auction` : "Reconstructed: planned with only what was known the day before"}</span>
          </p>
          <h1>{buys ? <>Charge the battery <em>{buys}</em>, sell <em>{sells}</em></> : <>Stay out: <em style={{ whiteSpace: "normal" }}>no trade is worth it</em></>}</h1>
          <p className="lead">
            Electricity often costs far more in the evening than at midday. A battery can buy it cheap and sell it dear, but it has to choose its hours the day before, when the prices are not known yet. Every morning this site chooses them for a simulated 1 MW / 2 MWh battery, and then shows how it went.
          </p>
        </div>
        <dl className="figures">
          <div><dt>Expected profit</dt><dd>{eur(expected)}</dd></div>
          <div><dt>Real profit</dt><dd>{!known ? "—" : eur(real)}</dd><small>{!known ? "Prices come out after the auction" : `at most ${eur(best!)} that day`}</small></div>
          <div><dt>Of the maximum, {num(captured.days)} days</dt><dd>{pct(captured.model)}</dd><small>what the plans earned, against knowing every price</small></div>
          <div><dt>The rule to beat</dt><dd>{pct(captured.average)}</dd><small>expecting the last seven days&apos; average</small></div>
        </dl>
      </div>
    }>
      <section aria-labelledby="day">
        <div className="head">
          <div><h2 id="day">Price through the day</h2><p>The battery charges when the forecast is low and sells when it is high.</p></div>
          <div className="row">
            <button className="btn" aria-label="Previous day" disabled={index === plans.length - 1} onClick={() => setIndex(index + 1)}>←</button>
            <select aria-label="Day" value={index} onChange={(e) => setIndex(Number(e.target.value))}>
              {plans.map((p, i) => <option key={p.day} value={i}>{shortDay(p.day)}{i === 0 ? " (latest)" : ""}</option>)}
            </select>
            <button className="btn" aria-label="Next day" disabled={index === 0} onClick={() => setIndex(index - 1)}>→</button>
          </div>
        </div>
        <div className="card"><DayChart plan={plan} /></div>
      </section>

      {known && (
        <section aria-labelledby="score">
          <div className="head"><div><h2 id="score">How the plan did</h2><p>Every plan is paid at the real prices.</p></div></div>
          <div className="card scroll">
            <table>
              <thead><tr><th>Plan</th><th>Charges</th><th>Sells</th><th className="r">Profit</th></tr></thead>
              <tbody>
                <tr><td>The maximum (knowing the prices)</td><td>{spans(plan.hour, plan.best_charge) || "–"}</td><td>{spans(plan.hour, plan.best_discharge) || "–"}</td><td className="num">{eur(best!, 2)}</td></tr>
                <tr><td><b>The model</b></td><td>{buys || "–"}</td><td>{sells || "–"}</td><td className="num"><b>{eur(real!, 2)}</b></td></tr>
                <tr><td>7-day average</td><td>{spans(plan.hour, plan.average_charge) || "–"}</td><td>{spans(plan.hour, plan.average_discharge) || "–"}</td><td className="num">{eur(average!, 2)}</td></tr>
              </tbody>
            </table>
          </div>
        </section>
      )}

      {plan.why && (
        <section aria-labelledby="why">
          <div className="head"><div><h2 id="why">Why the model expects these prices</h2>
            <p>The forecast starts at the usual price and each input moves it up or down. It explains the model, not the market.</p></div></div>
          <div className="card"><Why plan={plan} /></div>
        </section>
      )}

      <section className="two">
        <Link href="/simulator/" className="card" style={{ textDecoration: "none", color: "inherit" }}>
          <h3>What would your battery earn?</h3><p className="muted">Change the battery&apos;s size, its losses and the country, and see a whole year recalculated.</p></Link>
        <Link href="/record/" className="card" style={{ textDecoration: "none", color: "inherit" }}>
          <h3>Does it really work?</h3><p className="muted">All {num(captured.days)} days scored against the real prices, and its ten worst.</p></Link>
      </section>
    </Page>
  );
}
