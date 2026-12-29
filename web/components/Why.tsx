import type { Driver, Plan } from "@/lib/data";
import { num } from "@/lib/format";

const WORDS: Record<Driver, [string, string]> = {
  wind: ["Wind", "forecast wind at nine points in Spain"],
  sun: ["Sun", "forecast solar radiation"],
  temperature: ["Temperature", "heating and cooling demand"],
  neighbours: ["France and Germany", "their prices the day before"],
  calendar: ["Time and calendar", "hour, weekday and season"],
  recent_prices: ["Recent Spanish prices", "yesterday and the last two weeks"],
};

/** What pushes the forecast in the hours bought and in the hours sold. */
export function Why({ plan }: { plan: Plan }) {
  if (!plan.why) return null;
  const mean = (values: number[], amounts: number[]) => {
    const on = values.filter((_, i) => amounts[i]! > 1e-6);
    return on.reduce((a, b) => a + b, 0) / (on.length || 1);
  };
  const rows = (Object.keys(WORDS) as Driver[])
    .map((d) => ({ d, buy: mean(plan.why![d], plan.charge), sell: mean(plan.why![d], plan.discharge) }))
    .sort((a, b) => Math.abs(b.sell) + Math.abs(b.buy) - Math.abs(a.sell) - Math.abs(a.buy));
  const top = Math.max(...rows.flatMap((r) => [Math.abs(r.buy), Math.abs(r.sell)]), 1);
  const cell = (v: number) => (
    <td style={{ width: "34%" }}>
      <div className="bars">
        <svg viewBox="0 0 100 12" preserveAspectRatio="none" style={{ height: 12 }} aria-hidden="true">
          <rect x={v < 0 ? 50 - (50 * -v) / top : 50} width={(50 * Math.abs(v)) / top} height={12} fill={v < 0 ? "var(--teal-500)" : "var(--rust-500)"} />
          <rect x={49.7} width={0.6} height={12} fill="var(--ink-muted)" />
        </svg>
        <span className="num small" style={{ textAlign: "right" }}>{Math.abs(v) < 0.05 ? "0.0" : `${v > 0 ? "+" : "−"}${num(Math.abs(v), 1)}`}</span>
      </div>
    </td>
  );
  return (
    <div className="why">
      <table>
        <thead><tr><th>What the model looked at</th><th>In the hours it buys, €/MWh</th><th>In the hours it sells, €/MWh</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.d}><td><b>{WORDS[r.d][0]}</b><br /><span className="small muted">{WORDS[r.d][1]}</span></td>{cell(r.buy)}{cell(r.sell)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
