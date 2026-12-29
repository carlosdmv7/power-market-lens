import type { Driver, Plan } from "@/lib/data";
import { eur, num } from "@/lib/format";
import { priceSum } from "@/lib/stats";

const WORDS: Record<Driver, [string, string]> = {
  wind: ["Wind", "forecast at nine places in Spain"],
  sun: ["Sun", "forecast at the same places"],
  temperature: ["Temperature", "heating and cooling need power"],
  neighbours: ["France and Germany", "their prices the day before"],
  calendar: ["Calendar", "hour, weekday and season"],
  recent_prices: ["Recent Spanish prices", "yesterday and the last two weeks"],
};

/** From last week's price to tomorrow's, as a sum the reader can check. */
export function Why({ plan }: { plan: Plan }) {
  const buy = priceSum(plan, plan.charge);
  const sell = priceSum(plan, plan.discharge);
  if (!buy || !sell) return null;
  const rows = (Object.keys(WORDS) as Driver[])
    .map((d) => ({ d, buy: buy.drivers[d], sell: sell.drivers[d] }))
    .sort((a, b) => Math.abs(b.sell) + Math.abs(b.buy) - Math.abs(a.sell) - Math.abs(a.buy));
  const top = Math.max(...rows.flatMap((r) => [Math.abs(r.buy), Math.abs(r.sell)]), 1);
  const cell = (v: number) => (
    <td>
      <div className="bars">
        <svg viewBox="0 0 100 12" preserveAspectRatio="none" style={{ height: 12 }} aria-hidden="true">
          <rect x={v < 0 ? 50 - (50 * -v) / top : 50} width={(50 * Math.abs(v)) / top} height={12} fill={v < 0 ? "var(--teal-500)" : "var(--rust-500)"} />
          <rect x={49.7} width={0.6} height={12} fill="var(--ink-muted)" />
        </svg>
        <span className="num">{Math.abs(v) < 0.05 ? "0.0" : `${v > 0 ? "+" : "−"}${num(Math.abs(v), 1)}`}</span>
      </div>
    </td>
  );
  const total = (name: string, note: string, a: number, b: number) => (
    <tr className="total"><td><b>{name}</b><br /><span className="small muted">{note}</span></td><td className="num">{eur(a, 1)}</td><td className="num">{eur(b, 1)}</td></tr>
  );
  return (
    <div className="why">
      <table>
        <thead><tr><th>€ per MWh</th><th className="r">When it charges</th><th className="r">When it sells</th></tr></thead>
        <tbody>
          {total("Usual price", "average of these hours over the last seven days", buy.usual, sell.usual)}
          {rows.map((r) => (
            <tr key={r.d}><td><b>{WORDS[r.d][0]}</b><br /><span className="small muted">{WORDS[r.d][1]}</span></td>{cell(r.buy)}{cell(r.sell)}</tr>
          ))}
          {total("Expected price", "the sum of the rows above", buy.expected, sell.expected)}
        </tbody>
      </table>
    </div>
  );
}
