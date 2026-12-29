"use client";
import { useEffect, useMemo, useState } from "react";
import { load, type Meta, type Replay } from "@/lib/data";
import { clock, eur, num, pct } from "@/lib/format";
import map from "@/lib/map.json";
import { ticks, useWidth } from "./chart";
import { Page } from "./Page";

const RAMP: [number, [number, number, number]][] = [[0, [127, 179, 164]], [0.25, [246, 226, 179]], [0.5, [231, 168, 78]], [0.75, [217, 108, 44]], [1, [110, 47, 16]]];
function colour(share: number): string {
  const t = Math.max(0, Math.min(1, share));
  const k = Math.max(1, RAMP.findIndex(([stop]) => stop >= t));
  const [[a, from], [b, to]] = [RAMP[k - 1]!, RAMP[k]!];
  return `rgb(${from.map((c, i) => Math.round(c + ((to[i]! - c) * (t - a)) / (b - a))).join(" ")})`;
}
const places = new Map(map.shapes.filter((s) => s.code && s.at).map((s) => [s.code!, s.at as [number, number]]));
// One label for the seven Italian zones is enough on a small map.
// Prices are known here for these zones only. Lines to other countries would point at nothing.
const PRICED = new Set(map.shapes.filter((s) => s.role === "modelled").map((s) => s.code!));
const LABELLED = new Set(["ES", "PT", "FR", "DE-LU", "NL", "IT-NORD", "IT-SUD", "IT-SARD", "IT-SICI"]);
const local = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Brussels", weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const localHour = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Brussels", hour: "2-digit", hourCycle: "h23" });

/** The hour of the last two measured days when prices were furthest apart. */
function widestHour(data: Replay): number {
  const flows = Object.values(data.flows);
  let end = data.hours;
  while (end > 0 && !flows.some((mw) => mw[end - 1] != null)) end--;
  let widest = { hour: 0, gap: -1 };
  for (let h = Math.max(0, end - 48); h < end; h++) {
    const prices = Object.values(data.prices).flatMap((p) => p[h] ?? []);
    const gap = Math.max(...prices) - Math.min(...prices);
    if (gap > widest.gap) widest = { hour: h, gap };
  }
  return widest.hour;
}

function Trace({ data, zone, at, onPick }: { data: Replay; zone: string; at: number; onPick: (h: number) => void }) {
  const [ref, width] = useWidth(480);
  const from = Math.max(0, Math.min(data.hours - 48, at - 24));
  const values = data.prices[zone]!.slice(from, from + 48);
  const nums = values.filter((v) => v !== null);
  const axis = ticks(Math.min(0, ...nums), Math.max(...nums), 4);
  const [left, top, bottom, height] = [44, 20, 24, 210];
  const w = (width - left) / 48;
  const y = (v: number) => top + ((axis.at(-1)! - v) / (axis.at(-1)! - axis[0]!)) * (height - top - bottom);
  const start = Date.parse(data.start);
  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Price over 48 hours around the hour shown" style={{ cursor: "pointer" }}
        onClick={(e) => onPick(from + Math.max(0, Math.min(47, Math.floor((e.clientX - e.currentTarget.getBoundingClientRect().left - left) / w))))}>
        {axis.map((v) => <g key={v}><line className="grid" x1={left} x2={width} y1={y(v)} y2={y(v)} /><text x={left - 8} y={y(v) + 4} textAnchor="end">{v}</text></g>)}
        <text x={0} y={11}>€/MWh</text>
        <rect x={left + (at - from) * w} width={w} y={top} height={height - top - bottom} fill="var(--petrol-900)" opacity={0.15} />
        <path d={values.map((v, i) => v === null ? "" : `${i && values[i - 1] !== null ? "L" : "M"}${left + i * w} ${y(v)}H${left + (i + 1) * w}`).join("")} fill="none" stroke="var(--rust-500)" strokeWidth={2.5} strokeLinejoin="round" />
        {values.map((_, i) => { const h = Number(localHour.format(start + (from + i) * 3_600_000)); return h % 12 === 0 && <text key={i} x={left + i * w} y={height - 6} textAnchor={i > 45 ? "end" : "middle"}>{clock(h)}</text>; })}
      </svg>
    </div>
  );
}

export function PriceMap({ meta }: { meta: Meta }) {
  const [data, setData] = useState<Replay | null>(null);
  const [failed, setFailed] = useState(false);
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [zone, setZone] = useState("ES");
  useEffect(() => {
    load<Replay>("replay").then((r) => { setData(r); setAt(widestHour(r)); }).catch(() => setFailed(true));
  }, []);
  useEffect(() => {
    if (!playing || !data) return;
    const timer = setInterval(() => setAt((h) => (h + 1) % data.hours), 450);
    return () => clearInterval(timer);
  }, [playing, data]);

  const scale = useMemo(() => {
    if (!data) return { low: 0, high: 1 };
    const all = Object.values(data.prices).flat().filter((v) => v !== null).sort((a, b) => a - b);
    // 2% at each end share the last colour, so one spike does not flatten the rest.
    return { low: Math.min(0, Math.floor(all[Math.floor(all.length * 0.02)]!)), high: Math.ceil(all[Math.floor(all.length * 0.98)]!) };
  }, [data]);
  const share = (v: number) => (v - scale.low) / (scale.high - scale.low);
  const now = data ? Date.parse(data.start) + at * 3_600_000 : 0;
  const zones = data ? meta.zones.map((z) => ({ ...z, price: data.prices[z.code]?.[at] ?? null })).filter((z) => z.price !== null).sort((a, b) => b.price! - a.price!) : [];
  const flows = data ? Object.entries(data.flows).flatMap(([edge, mw]) => {
    const [source, target] = edge.split(">") as [string, string];
    const v = mw[at];
    const [a, b] = [places.get(source), places.get(target)];
    return v && Math.abs(v) >= 50 && a && b && PRICED.has(source) && PRICED.has(target) ? [{ edge, mw: Math.abs(v), from: v > 0 ? a : b, to: v > 0 ? b : a }] : [];
  }) : [];
  const [dear, cheap] = [zones[0], zones.at(-1)];
  const selected = meta.zones.find((z) => z.code === zone)!;
  const net = data ? Object.entries(data.flows).reduce((total, [edge, mw]) => { const [s, t] = edge.split(">"); return total + (t === zone ? mw[at] ?? 0 : s === zone ? -(mw[at] ?? 0) : 0); }, 0) : 0;
  const green = data?.renewable[zone]?.[at];
  const measured = flows.length > 0;

  return (
    <Page hero={<>
      <h1>The same hour, <em style={{ whiteSpace: "normal" }}>very different prices</em></h1>
      <p className="lead">Power is traded between countries through cables. When a cable is full, the prices on its two sides separate. Press play to see two weeks, hour by hour. {dear && cheap && !playing && <>At this hour it costs {eur(dear.price!)} in {dear.name} and {eur(cheap.price!)} in {cheap.name}.</>}</p>
    </>}>
      <section>
        {failed ? <p>The map&apos;s data could not be loaded. Reload the page to try again.</p> : <>
          <div className="card time" style={{ marginBottom: 20 }}>
            <button className="btn main" onClick={() => setPlaying(!playing)} disabled={!data} style={{ minWidth: 92 }}>{playing ? "Pause" : "Play"}</button>
            <div>
              <label htmlFor="hour" style={{ fontWeight: 600 }} data-testid="hour">{data ? local.format(now) : "Loading…"}</label>
              <input id="hour" type="range" min={0} max={(data?.hours ?? 2) - 1} value={at} onChange={(e) => { setPlaying(false); setAt(Number(e.target.value)); }} aria-valuetext={data ? local.format(now) : ""} />
            </div>
          </div>
          <div className="mapgrid">
            <div className="card mapcard">
              <svg viewBox={`0 0 ${map.width} ${map.height}`} role="img" aria-label="Map of day-ahead prices by zone. The table beside it has the same prices.">
                <defs><marker id="to" viewBox="0 0 10 10" refX={5} refY={5} markerWidth={26} markerHeight={26} markerUnits="userSpaceOnUse" orient="auto"><path d="M0 0L10 5L0 10Z" style={{ fill: "var(--petrol-900)", stroke: "none" }} /></marker></defs>
                {map.shapes.map((s, i) => {
                  const price = s.role === "modelled" && data ? data.prices[s.code!]?.[at] : null;
                  return <path key={i} d={s.d} className={s.role === "modelled" ? `zone${s.code === zone ? " on" : ""}` : ""} fill={price == null ? "#d8dcd8" : colour(share(price))} onClick={s.role === "modelled" ? () => setZone(s.code!) : undefined} />;
                })}
                {flows.map((f) => <path key={f.edge} className="flow" markerMid="url(#to)" d={`M${f.from.join(" ")}L${(f.from[0] + f.to[0]) / 2} ${(f.from[1] + f.to[1]) / 2}L${f.to.join(" ")}`} style={{ strokeWidth: 2 + Math.min(9, f.mw / 500) }} />)}
                {zones.filter((z) => LABELLED.has(z.code)).map((z) => { const p = places.get(z.code)!; return <text key={z.code} x={p[0]} y={p[1] - 10}>{num(z.price!)}</text>; })}
              </svg>
              <div style={{ padding: "12px 16px 16px" }}>
                <div className="ramp" /><div className="row small num" style={{ justifyContent: "space-between" }}><span>{eur(scale.low)}</span><span>€/MWh</span><span>{eur(scale.high)}+</span></div>
                <p className="small" style={{ marginTop: 6 }}>{measured ? "Arrows point to the importer; thicker lines carry more power. Lines to grey countries are left out." : "No flows for this hour yet: they are measured as they happen."}</p>
              </div>
            </div>
            <div style={{ display: "grid", gap: 20, minWidth: 0 }}>
              <div className="card">
                <h2>{selected.name}</h2>
                <p style={{ margin: "6px 0 12px" }}><span className="num" style={{ fontSize: "1.6rem" }}>{data?.prices[zone]?.[at] == null ? "—" : eur(data.prices[zone]![at]!, 1)}</span> per MWh
                  {green != null && <> · {pct(green, 0)} renewable</>}{measured && Math.abs(net) >= 50 && <> · {net > 0 ? "importing" : "exporting"} {num(Math.abs(net))} MW</>}</p>
                {data && <Trace data={data} zone={zone} at={at} onPick={(h) => { setPlaying(false); setAt(h); }} />}
              </div>
              <div className="card"><ol className="rank">{zones.map((z, i) => (
                <li key={z.code}><button aria-pressed={z.code === zone} onClick={() => setZone(z.code)} style={{ minHeight: 36 }}>
                  <span className="num muted">{i + 1}</span><span>{z.name}</span>
                  <span className="track"><span className="fill" style={{ width: `${Math.max(1, 100 * Math.min(1, share(z.price!)))}%`, background: colour(share(z.price!)) }} /></span>
                  <span className="num">{eur(z.price!, 1)}</span></button></li>))}</ol></div>
            </div>
          </div>
        </>}
      </section>
    </Page>
  );
}
