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
  const known = plan.price.every((p) => p !== null);
  const earn = (charge: number[], discharge: number[], prices: (number | null)[]) => profit({ charge, discharge }, prices as number[], plan.wear);
  const expected = earn(plan.charge, plan.discharge, plan.forecast);
  const real = known ? earn(plan.charge, plan.discharge, plan.price) : null;
  const best = known ? earn(plan.best_charge, plan.best_discharge, plan.price) : null;
  const average = known ? earn(plan.average_charge, plan.average_discharge, plan.price) : null;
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
          <h1>{buys ? <>Buy at <em>{buys}</em>, sell at <em>{sells}</em></> : <>Stay out: <em>no trade is worth it</em></>}</h1>
          <p className="lead">
            Spanish power is priced one day ahead, hour by hour. This is what a 1 MW / 2 MWh battery should do with it, decided from the weather forecast and past prices.
          </p>
        </div>
        <dl className="figures">
          <div><dt>Expected profit</dt><dd>{eur(expected)}</dd></div>
          <div><dt>Real profit</dt><dd>{real === null ? "—" : eur(real)}</dd><small>{real === null ? "Prices come out after the auction" : `of ${eur(best!)} possible that day`}</small></div>
          <div><dt>Model, all days</dt><dd>{pct(captured.model)}</dd><small>of the possible profit, {num(captured.days)} days tested</small></div>
          <div><dt>7-day average, all days</dt><dd>{pct(captured.average)}</dd><small>the simple rule it has to beat</small></div>
        </dl>
      </div>
    }>
      <section aria-labelledby="day">
        <div className="head">
          <div><h2 id="day">The day, hour by hour</h2></div>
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
          <div className="head"><h2 id="score">How the plan did</h2></div>
          <div className="card scroll">
            <table>
              <thead><tr><th>Plan</th><th>Buys</th><th>Sells</th><th className="r">Profit</th></tr></thead>
              <tbody>
                <tr><td>Knowing the prices (impossible)</td><td>{spans(plan.hour, plan.best_charge) || "–"}</td><td>{spans(plan.hour, plan.best_discharge) || "–"}</td><td className="num">{eur(best!, 2)}</td></tr>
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
            <p>How far each input moves the forecast above or below that hour&apos;s average of the last seven days. It explains the model, not the market.</p></div></div>
          <div className="card"><Why plan={plan} /></div>
        </section>
      )}

      <section className="two">
        <Link href="/simulator/" className="card" style={{ textDecoration: "none", color: "inherit" }}>
          <h3>Would yours pay off?</h3><p className="muted">Change the battery&apos;s size, its losses and the country, and see a year of profit recalculated.</p></Link>
        <Link href="/record/" className="card" style={{ textDecoration: "none", color: "inherit" }}>
          <h3>Where it went wrong</h3><p className="muted">All {num(captured.days)} days scored against the real prices, and its ten worst.</p></Link>
      </section>
    </Page>
  );
}
