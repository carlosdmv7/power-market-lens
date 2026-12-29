"use client";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import type { Rules } from "@/lib/battery";
import { load, toDays, type Day, type Meta, type ZonePrices } from "@/lib/data";
import { eur, fullDay, num } from "@/lib/format";
import { fullYear, simulate, type Year } from "@/lib/stats";
import { ticks, useWidth } from "./chart";
import { Page } from "./Page";

type Zones = Record<string, Day[]>;

function Months({ year }: { year: Year }) {
  const [ref, width] = useWidth(600);
  const [left, top, bottom, height] = [58, 22, 26, 240];
  const values = year.months.map((m) => m.eur);
  const axis = ticks(0, Math.max(...values, 1), 4);
  const w = (width - left) / values.length;
  const y = (v: number) => top + (1 - v / axis.at(-1)!) * (height - top - bottom);
  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={year.months.map((m) => `${m.month}: ${eur(m.eur)}`).join(", ")}>
        {axis.map((v) => <g key={v}><line className="grid" x1={left} x2={width} y1={y(v)} y2={y(v)} /><text x={left - 8} y={y(v) + 4} textAnchor="end">{eur(v)}</text></g>)}
        {year.months.map((m, i) => (
          <g key={m.month}>
            <rect x={left + i * w + w * 0.14} width={w * 0.72} y={y(Math.max(0, m.eur))} height={Math.max(0, y(0) - y(Math.max(0, m.eur)))} fill="var(--rust-500)" rx={3}><title>{m.month}: {eur(m.eur)}</title></rect>
            {(width > 520 || i % 2 === 0) && <text x={left + (i + 0.5) * w} y={height - 8} textAnchor="middle">{new Date(`${m.month}-15`).toLocaleDateString("en-GB", { month: "short" })}</text>}
          </g>
        ))}
      </svg>
    </div>
  );
}

export function Simulator({ meta }: { meta: Meta }) {
  const [zones, setZones] = useState<Zones>({});
  const [failed, setFailed] = useState(false);
  const [zone, setZone] = useState("ES");
  const [power, setPower] = useState(1);
  const [hours, setHours] = useState(2);
  const [eff, setEff] = useState(85);
  const [wear, setWear] = useState(10);

  useEffect(() => {
    // Spain first, so the page answers at once; the other zones fill the ranking.
    const get = async (code: string) => {
      const days = fullYear(toDays(await load<ZonePrices>(`prices/${code}`)));
      setZones((z) => ({ ...z, [code]: days }));
    };
    get("ES").then(() => Promise.all(meta.zones.filter((z) => z.code !== "ES").map((z) => get(z.code)))).catch(() => setFailed(true));
  }, [meta]);

  // The zones' order never depends on power: profit grows in proportion to it at
  // a fixed duration. So everything is solved for 1 MW and multiplied.
  const rules: Rules = useMemo(() => ({ power_mw: 1, capacity_mwh: hours, round_trip_efficiency: eff / 100, wear_cost_eur_per_mwh: wear }), [hours, eff, wear]);
  const slow = useDeferredValue(rules);
  const mine = useMemo(() => (zones[zone] ? simulate(zones[zone], rules) : null), [zones, zone, rules]);
  const ranking = useMemo(
    () => meta.zones.filter((z) => zones[z.code]).map((z) => ({ ...z, eur: simulate(zones[z.code]!, slow).total })).sort((a, b) => b.eur - a.eur),
    [meta, zones, slow],
  );
  const top = Math.max(1, ...ranking.map((r) => r.eur));
  const name = (code: string) => meta.zones.find((z) => z.code === code)!.name;
  const scaled = mine && { ...mine, total: mine.total * power, months: mine.months.map((m) => ({ ...m, eur: m.eur * power })) };
  const energy = power * hours;
  const slider = (id: string, label: string, value: number, text: string, set: (v: number) => void, min: number, max: number, step: number) => (
    <div className="control">
      <label htmlFor={id}>{label}<span className="num">{text}</span></label>
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={(e) => set(Number(e.target.value))} aria-valuetext={text} />
    </div>
  );

  return (
    <Page hero={<>
      <h1>What would <em style={{ whiteSpace: "normal" }}>your battery</em> earn?</h1>
      <p className="lead">Move a slider and the last twelve full months are planned again, day by day, in twelve European markets. The result is the maximum, as if every price were known. In Spain, plans made without knowing the prices reached about 95% of it in the backtest.</p>
    </>}>
      <section className="sim">
        <div className="card controls">
          <div className="control"><label htmlFor="zone">Market</label>
            <select id="zone" value={zone} onChange={(e) => setZone(e.target.value)}>{meta.zones.map((z) => <option key={z.code} value={z.code}>{z.name}</option>)}</select></div>
          {slider("power", "Power", power, `${num(power, power % 1 ? 1 : 0)} MW`, setPower, 0.5, 20, 0.5)}
          {slider("hours", "Hours at full power", hours, `${num(hours, hours % 1 ? 1 : 0)} h`, setHours, 0.5, 8, 0.5)}
          {slider("eff", "Energy kept after losses", eff, `${eff}%`, setEff, 60, 100, 1)}
          {slider("wear", "Wear per MWh sold", wear, `€${wear}`, setWear, 0, 60, 1)}
          <button className="btn" onClick={() => { setPower(1); setHours(2); setEff(85); setWear(10); }}>Reset</button>
          <p className="small muted">One full cycle a day at most, empty at midnight. Grid fees, taxes and the cost of the battery are not included.</p>
        </div>
        <div style={{ display: "grid", gap: 20, minWidth: 0 }}>
          <div className="card" aria-live="polite">
            {failed ? <p>The prices could not be loaded. Reload the page to try again.</p> : !scaled ? <p>Loading prices…</p> : <>
              <p className="muted">{num(power, power % 1 ? 1 : 0)} MW / {num(energy, energy % 1 ? 1 : 0)} MWh in {name(zone)}, {fullDay(scaled.first)} to {fullDay(scaled.last)}, at most</p>
              <p className="big" data-testid="total">{eur(scaled.total)}</p>
              <p style={{ margin: "10px 0 18px" }}>{eur(scaled.total / energy / 1000, 1)} a year for each kWh of battery. Best day: {fullDay(scaled.best.day)}, {eur(scaled.best.eur * power)}.</p>
              <Months year={scaled} />
            </>}
          </div>
          <div className="card">
            <h2 style={{ marginBottom: 4 }}>Where this battery earns most</h2>
            <p className="muted" style={{ marginBottom: 14 }}>A year in each market. Choose one to see it above.</p>
            <ol className="rank">{ranking.map((r, i) => (
              <li key={r.code}><button aria-pressed={r.code === zone} onClick={() => setZone(r.code)}>
                <span className="num muted">{i + 1}</span><span>{r.name}</span>
                <span className="track"><span className="fill" style={{ width: `${Math.max(0, (100 * r.eur) / top)}%` }} /></span>
                <span className="num">{eur(r.eur * power)}</span></button></li>))}
            </ol>
          </div>
        </div>
      </section>
    </Page>
  );
}
