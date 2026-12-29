import type { Metadata } from "next";
import { Page } from "@/components/Page";
import type { Track } from "@/lib/data";
import { readData } from "@/lib/files";
import { num, pct } from "@/lib/format";
import { capture } from "@/lib/stats";

export const metadata: Metadata = { title: "How it works" };
const REPO = "https://github.com/carlosdmv7/power-market-lens";

const STACK = [
  ["Collect", "Python, Prefect, GitHub Actions", "Loads prices, flows and weather forecasts every day, and retries when a source fails"],
  ["Store", "MotherDuck (DuckDB)", "A cloud warehouse that needs no server and runs the same SQL on a laptop"],
  ["Transform and test", "dbt", "Turns raw data into clean tables. A failed test stops the update"],
  ["Forecast", "LightGBM, SHAP", "Learns from little data, trains in seconds and can explain each price"],
  ["Plan", "SciPy", "Finds the best possible schedule for the prices expected, not an approximation"],
  ["Show", "Next.js on GitHub Pages", "Static files. The simulator solves the battery in your browser, checked against the Python version"],
] as const;

export default function How() {
  const { backtest } = readData<Track>("track");
  const share = (name: "model" | "week_average") => pct(capture(backtest, name));
  return (
    <Page hero={<><h1>How it works, and <em style={{ whiteSpace: "normal" }}>what it leaves out</em></h1>
      <p className="lead">One decision a day, made before the price exists and scored after it is published.</p></>}>
      <section className="prose"><h2>The problem</h2>
        <p>Electricity is sold a day ahead. At 12:00 an auction closes and sets a price for every hour of tomorrow, the same for everyone in the country. On a sunny day power can be almost free at 13:00 and expensive at 20:00.</p>
        <p>A battery lives from that difference: it charges in cheap hours and sells in expensive ones. But it has to bid before the auction, when nobody knows the prices. So the whole problem is a forecast, and the fairest way to judge a forecast is by the money its plan makes.</p></section>
      <section><h2 style={{ marginBottom: 16 }}>One day, step by step</h2>
        <ol className="steps">
          <li><h3>Morning</h3><p className="small">Load the weather forecast for tomorrow and every price published so far.</p></li>
          <li><h3>Before 12:00</h3><p className="small">Forecast tomorrow&apos;s 24 prices, find the best schedule, save it. After 12:00 the job refuses to save anything.</p></li>
          <li><h3>Early afternoon</h3><p className="small">The European auction publishes the real prices.</p></li>
          <li><h3>Then</h3><p className="small">The plan is paid at the real prices and compared with simpler plans and with a perfect one.</p></li>
        </ol>
      </section>
      <section className="two">
        <div className="prose"><h2>The forecast</h2>
          <p>A LightGBM model, retrained on the first of each month with only earlier days. It predicts how far each hour will be from that hour&apos;s average of the last seven days, using wind, sun and temperature forecasts for nine places in Spain, recent prices, the previous day in France and Germany, and the calendar.</p>
          <p>The weather used is the forecast issued 48 hours ahead, never the weather that happened. The grid operator&apos;s own wind and solar forecasts are left out, because they can be published after the auction.</p></div>
        <div className="prose"><h2>The score</h2>
          <p>The profit of the plans, divided by the profit of a battery that knew every price. Over {num(backtest.days.length)} tested days the model gets {share("model")} and a plain seven-day average {share("week_average")}. The gap is small, and it is the honest measure of what the model adds.</p>
          <p>The schedule is the exact best one for the prices given, for every plan alike, so any difference comes from the prices each plan expected.</p></div>
      </section>
      <section className="prose"><h2>What it leaves out</h2>
        <ul>
          <li>It is a simulation. The battery never moves the price and its bids are always accepted.</li>
          <li>Grid fees, taxes, imbalance costs and the price of the battery are not included, so this is not an investment case.</li>
          <li>The battery starts and ends each day empty and does one cycle at most. Real batteries also earn from grid services.</li>
          <li>It trades hourly averages. Since October 2025 the market is priced every 15 minutes, where a real battery could earn more.</li>
          <li>Backtest and live days are never added together.</li>
        </ul></section>
      <section>
        <div className="head"><div><h2>What it is built with</h2><p>All of it runs on free plans. There is no server or database behind this page, so it opens fast and stays up if the pipeline fails.</p></div></div>
        <div className="card scroll"><table>
          <thead><tr><th>Step</th><th>Tool</th><th>Why</th></tr></thead>
          <tbody>{STACK.map(([step, tool, why]) => <tr key={step}><td><b>{step}</b></td><td>{tool}</td><td>{why}</td></tr>)}</tbody>
        </table></div>
        <p style={{ marginTop: 16 }}><a href={REPO}>Read the code</a> or the <a href={`${REPO}/tree/main/docs/adr`}>decisions behind it</a>.</p>
      </section>
    </Page>
  );
}
