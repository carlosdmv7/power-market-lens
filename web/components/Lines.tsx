"use client";
import { useState } from "react";
import type { Series, Strategy } from "@/lib/data";
import { eur, fullDay } from "@/lib/format";
import { COLOURS, cumulative, NAMES } from "@/lib/stats";
import { ticks, useWidth } from "./chart";

/** Each plan's money added up: what it missed of the maximum, or what it earned. */
export function Lines({ series, shown, gap }: { series: Series; shown: Strategy[]; gap: boolean }) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const [left, right, top, bottom, height] = [66, 10, 26, 28, width < 560 ? 300 : 380];
  const best = cumulative(series.profit.perfect_foresight!);
  const lines = shown.map((name) => {
    const own = cumulative(series.profit[name]!);
    return { name, values: gap ? own.map((v, i) => best[i]! - v) : own };
  });
  const all = lines.flatMap((l) => l.values);
  const axis = ticks(Math.min(0, ...all), Math.max(0, ...all));
  const n = series.days.length;
  const x = (i: number) => left + (i / Math.max(1, n - 1)) * (width - left - right);
  const y = (v: number) => top + ((axis.at(-1)! - v) / (axis.at(-1)! - axis[0]!)) * (height - top - bottom);
  const quarters = series.days.map((d, i) => ({ d, i })).filter(({ d }) => /-(01|04|07|10)-01$/.test(d)).filter((_, k) => width > 560 || k % 2 === 0);
  const move = (e: React.PointerEvent<SVGSVGElement>) => {
    const share = (e.clientX - e.currentTarget.getBoundingClientRect().left - left) / (width - left - right);
    setAt(Math.max(0, Math.min(n - 1, Math.round(share * (n - 1)))));
  };
  const i = at ?? n - 1;
  return (
    <div>
      <ul className="legend">{lines.map((l) => <li key={l.name}><i className={l.name === "perfect_foresight" ? "dash" : ""} style={{ borderColor: COLOURS[l.name] }} />{NAMES[l.name]}</li>)}</ul>
      <div className="chart" ref={ref}>
        <svg viewBox={`0 0 ${width} ${height}`} role="img" onPointerMove={move} onPointerDown={move} onPointerLeave={() => setAt(null)}
          aria-label={lines.map((l) => `${NAMES[l.name]}: ${eur(l.values.at(-1)!)}`).join(", ")}>
          {axis.map((v) => <g key={v}><line className="grid" x1={left} x2={width - right} y1={y(v)} y2={y(v)} /><text x={left - 8} y={y(v) + 4} textAnchor="end">{eur(v)}</text></g>)}
          {quarters.map(({ d, i: q }) => <text key={d} x={x(q)} y={height - 8} textAnchor={q ? "middle" : "start"}>{fullDay(d).slice(2)}</text>)}
          {lines.map((l) => <path key={l.name} d={"M" + l.values.map((v, k) => `${x(k).toFixed(1)} ${y(v).toFixed(1)}`).join("L")} fill="none" stroke={COLOURS[l.name]} strokeWidth={l.name === "model" ? 3 : 2} strokeDasharray={l.name === "perfect_foresight" ? "5 5" : undefined} strokeLinejoin="round" />)}
          {at !== null && <line x1={x(at)} x2={x(at)} y1={top} y2={height - bottom} stroke="var(--ink-muted)" />}
          {lines.map((l) => <circle key={l.name} cx={x(i)} cy={y(l.values[i]!)} r={4.5} fill={COLOURS[l.name]} stroke="#fff" strokeWidth={2} />)}
        </svg>
      </div>
      <p className="readout">By <b>{fullDay(series.days[i]!)}</b>: {lines.map((l, k) => <span key={l.name}>{k > 0 && " · "}{NAMES[l.name]} <b className="num">{eur(l.values[i]!)}</b></span>)}</p>
    </div>
  );
}
