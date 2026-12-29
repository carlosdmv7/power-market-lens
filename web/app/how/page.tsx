import type { Metadata } from "next";
import { Page } from "@/components/Page";
import type { Track } from "@/lib/data";
import { readData } from "@/lib/files";
import { num, pct } from "@/lib/format";
import { capture } from "@/lib/stats";

export const metadata: Metadata = { title: "How it works" };
const REPO = "https://github.com/carlosdmv7/power-market-lens";

export default function How() {
  const { backtest } = readData<Track>("track");
  const share = (name: "model" | "week_average") => pct(capture(backtest, name));
  return (
    <Page hero={<><h1>How it works, and <em>what it leaves out</em></h1>
      <p className="lead">One decision a day, made before the price exists and scored after it is published.</p></>}>
      <section>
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
          <p>Profit divided by the profit of a battery that knew every price, both added up first. Over {num(backtest.days.length)} tested days the model gets {share("model")} and a plain seven-day average {share("week_average")}. The gap is small, and it is the honest measure of what the model adds.</p>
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
      <section className="prose"><h2>What runs it</h2>
        <p>A daily pipeline loads twelve bidding zones from ENTSO-E into MotherDuck, dbt models and tests them, and a job writes this site&apos;s data as static files. There is no server or database behind the page, so it opens fast and stays up if the pipeline fails. The battery on the simulator page is solved in your browser and tested against the Python version.</p>
        <p><a href={REPO}>Read the code</a> or the <a href={`${REPO}/tree/main/docs/adr`}>decisions behind it</a>.</p></section>
    </Page>
  );
}
