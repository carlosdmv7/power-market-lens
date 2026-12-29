"use client";
import { useState } from "react";
import type { Strategy, Track } from "@/lib/data";
import { eur, fullDay, num, pct } from "@/lib/format";
import { capture, MEANING, NAMES, sum } from "@/lib/stats";
import { Lines } from "./Lines";
import { Page } from "./Page";

const PLANS: Strategy[] = ["model", "week_average", "naive", "fixed_hours"];

export function Record({ track }: { track: Track }) {
  const [gap, setGap] = useState(true);
  const series = track.backtest;
  const n = series.days.length;
  const [model, average, best] = [series.profit.model!, series.profit.week_average!, series.profit.perfect_foresight!];
  const extra = sum(model) - sum(average);
  const wins = model.filter((v, i) => v! > average[i]! + 0.01).length;
  const losses = model.filter((v, i) => v! < average[i]! - 0.01).length;
  const years = [...new Set(series.days.map((d) => d.slice(0, 4)))];
  const worst = series.days.map((day, i) => ({ day, model: model[i]!, best: best[i]!, average: average[i]!, missed: best[i]! - model[i]! })).sort((a, b) => b.missed - a.missed).slice(0, 10);
  const error = (name: Strategy) => sum(series.error[name]!) / n;
  const live = track.live.days.length;

  return (
    <Page hero={
      <div className="herogrid">
        <div>
          <p className="kicker"><span>{fullDay(series.days[0]!)} to {fullDay(series.days.at(-1)!)}</span><span className="tag">Backtest</span></p>
          <h1>The model earns <em>{pct(capture(series, "model"))}</em> of the maximum</h1>
          <p className="lead">The maximum is what a battery would earn if it knew every price in advance. Simply expecting the average of the last seven days earns {pct(capture(series, "week_average"))}. The model is much better at predicting prices, but only a little better at earning money, because a battery needs the right hours more than the right price.</p>
        </div>
        <dl className="figures">
          <div><dt>Extra profit over the average</dt><dd>{eur(extra)}</dd><small>in {num(n)} days, per MW</small></div>
          <div><dt>Typical price error</dt><dd>€{num(error("model"), 1)}</dd><small>per MWh; the average misses by €{num(error("week_average"), 1)}</small></div>
          <div><dt>Days it beat the average</dt><dd>{num(wins)}</dd><small>it did worse on {num(losses)}</small></div>
          <div><dt>Days it lost money</dt><dd>{num(model.filter((v) => v! < 0).length)}</dd><small>of {num(n)}</small></div>
        </dl>
      </div>
    }>
      <section aria-labelledby="race">
        <div className="head">
          <div><h2 id="race">{gap ? "Money missed, added up" : "Profit, added up"}</h2>
            <p>{gap ? "The maximum profit minus what each plan earned. The lowest line is the best plan." : "Net profit of a 1 MW / 2 MWh battery in Spain since the start."}</p></div>
          <div className="row" role="group" aria-label="Chart">
            <button className="btn" aria-pressed={gap} onClick={() => setGap(true)}>Money missed</button>
            <button className="btn" aria-pressed={!gap} onClick={() => setGap(false)}>Total profit</button>
          </div>
        </div>
        <div className="card"><Lines series={series} gap={gap} shown={gap ? PLANS : ["perfect_foresight", ...PLANS]} /></div>
      </section>
      <section className="two">
        <div>
          <div className="head"><div><h2>Share of the maximum profit</h2></div></div>
          <div className="card scroll"><table>
            <thead><tr><th>Plan</th>{years.map((y) => <th className="r" key={y}>{y}</th>)}<th className="r">All</th></tr></thead>
            <tbody>{PLANS.map((name) => <tr key={name}><td>{name === "model" ? <b>{NAMES[name]}</b> : NAMES[name]}<br /><span className="small muted">{MEANING[name]}</span></td>
              {years.map((y) => <td className="num" key={y}>{pct(capture(series, name, (d) => d.startsWith(y)))}</td>)}<td className="num"><b>{pct(capture(series, name))}</b></td></tr>)}</tbody>
          </table></div>
          <p className="small muted" style={{ marginTop: 12 }}>The model was chosen looking at 2025 only. 2026 was scored once, afterwards, so it is the fairer number.</p>
        </div>
        <div>
          <div className="head"><div><h2>Live record</h2></div></div>
          <div className="card">
            {live === 0 ? <p>No live days yet. From launch, each plan is saved before the auction closes at 12:00 and never changed. Those days are counted here, apart from the backtest, because a backtest can always be run again and a published plan cannot.</p>
              : <table><thead><tr><th>Plan</th><th className="r">Profit</th><th className="r">Of the maximum</th></tr></thead><tbody>
                {PLANS.map((name) => <tr key={name}><td>{NAMES[name]}</td><td className="num">{eur(sum(track.live.profit[name]!))}</td><td className="num">{pct(capture(track.live, name))}</td></tr>)}
              </tbody></table>}
            {live > 0 && <p className="small muted" style={{ marginTop: 10 }}>{num(live)} {live === 1 ? "day" : "days"} since {fullDay(track.live.days[0]!)}.</p>}
          </div>
        </div>
      </section>
      <section aria-labelledby="worst">
        <div className="head"><div><h2 id="worst">Its ten worst days</h2><p>The days the model left the most money behind.</p></div></div>
        <div className="card scroll"><table>
          <thead><tr><th>Day</th><th className="r">Maximum</th><th className="r">Model</th><th className="r">7-day average</th><th className="r">Missed</th></tr></thead>
          <tbody>{worst.map((w) => <tr key={w.day}><td>{fullDay(w.day)}</td><td className="num">{eur(w.best)}</td><td className="num">{eur(w.model)}</td><td className="num">{eur(w.average)}</td><td className="num down">↓ {eur(w.missed)}</td></tr>)}</tbody>
        </table></div>
      </section>
    </Page>
  );
}
