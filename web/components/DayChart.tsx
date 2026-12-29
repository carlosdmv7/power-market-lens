"use client";
import { useState } from "react";
import type { Plan } from "@/lib/data";
import { clock, eur } from "@/lib/format";
import { ticks, useWidth } from "./chart";

/** Expected and real price per hour, with the hours the plan buys and sells. */
export function DayChart({ plan }: { plan: Plan }) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const n = plan.hour.length;
  const [left, right, top, bottom, height] = [44, 6, 26, 28, width < 560 ? 300 : 360];
  const known = plan.price.every((p) => p !== null);
  const values = [...plan.low, ...plan.high, ...plan.price.filter((p) => p !== null), 0];
  const axis = ticks(Math.min(...values), Math.max(...values));
  const [lo, hi] = [axis[0]!, axis.at(-1)!];
  const w = (width - left - right) / n;
  const x = (i: number) => left + i * w;
  const y = (v: number) => top + ((hi - v) / (hi - lo)) * (height - top - bottom);
  const steps = (v: (number | null)[]) => v.map((p, i) => `${i ? "L" : "M"}${x(i)} ${y(p!)}H${x(i + 1)}`).join("");
  const band = steps(plan.high) + [...plan.low].map((_, k) => { const i = n - 1 - k; return `L${x(i + 1)} ${y(plan.low[i]!)}H${x(i)}`; }).join("") + "Z";
  const move = (e: React.PointerEvent<SVGSVGElement>) => {
    const i = Math.floor((e.clientX - e.currentTarget.getBoundingClientRect().left - left) / w);
    setAt(i >= 0 && i < n ? i : null);
  };
  const action = (i: number) =>
    plan.charge[i]! > 1e-6 ? `buys ${plan.charge[i]!.toFixed(2)} MWh` : plan.discharge[i]! > 1e-6 ? `sells ${plan.discharge[i]!.toFixed(2)} MWh` : "waits";

  return (
    <div>
      <ul className="legend">
        <li><i style={{ borderColor: "var(--rust-500)" }} />Expected price</li>
        <li><i className="box" style={{ background: "var(--rust-050)" }} />Where 8 in 10 prices fell</li>
        {known && <li><i style={{ borderColor: "var(--petrol-900)" }} />Real price</li>}
        <li><i className="box" style={{ background: "var(--teal-200)" }} />Buys</li>
        <li><i className="box" style={{ background: "var(--sand-100)" }} />Sells</li>
      </ul>
      <div className="chart" ref={ref}>
        <svg viewBox={`0 0 ${width} ${height}`} role="img" onPointerMove={move} onPointerDown={move} onPointerLeave={() => setAt(null)}
          aria-label={`Hourly prices for ${plan.day}, from ${eur(Math.min(...plan.forecast))} to ${eur(Math.max(...plan.forecast))} per MWh expected`}>
          {plan.hour.map((_, i) => {
            const fill = plan.charge[i]! > 1e-6 ? "var(--teal-200)" : plan.discharge[i]! > 1e-6 ? "var(--sand-100)" : null;
            return fill && <rect key={i} x={x(i) + 1} width={w - 2} y={top} height={height - top - bottom} fill={fill} opacity={0.6} rx={4} />;
          })}
          {axis.map((v) => (<g key={v}><line className="grid" x1={left} x2={width - right} y1={y(v)} y2={y(v)} /><text x={left - 8} y={y(v) + 4} textAnchor="end">{v}</text></g>))}
          <text x={0} y={12}>€/MWh</text>
          <path d={band} fill="var(--rust-500)" opacity={0.13} />
          <path d={steps(plan.forecast)} fill="none" stroke="var(--rust-500)" strokeWidth={2.5} strokeLinejoin="round" />
          {known && <path d={steps(plan.price)} fill="none" stroke="var(--petrol-900)" strokeWidth={2.5} strokeLinejoin="round" />}
          {plan.hour.map((h, i) => i % (width < 560 ? 6 : 3) === 0 && <text key={i} x={x(i)} y={height - 8} textAnchor={i ? "middle" : "start"}>{clock(h)}</text>)}
          {at !== null && <rect x={x(at)} width={w} y={top} height={height - top - bottom} fill="var(--petrol-900)" opacity={0.08} />}
        </svg>
      </div>
      <p className="readout" aria-live="off">
        {at === null ? "Hover or tap an hour to read it." : (
          <><b>{clock(plan.hour[at]!)}–{clock(plan.hour[at]! + 1)}</b>: expects <b className="num">{eur(plan.forecast[at]!, 2)}</b>
            {plan.price[at] !== null && <>, really cost <b className="num">{eur(plan.price[at]!, 2)}</b></>}. The battery {action(at)}.</>
        )}
      </p>
    </div>
  );
}
