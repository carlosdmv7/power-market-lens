import { optimise, profit, type Rules } from "./battery";
import type { Day, Series, Strategy } from "./data";

export const NAMES: Record<Strategy, string> = {
  perfect_foresight: "Perfect foresight",
  model: "The model",
  week_average: "7-day average",
  naive: "Same hour last week",
  fixed_hours: "Same hours every day",
};
export const COLOURS: Record<Strategy, string> = {
  perfect_foresight: "var(--ink-muted)",
  model: "var(--rust-500)",
  week_average: "var(--teal-500)",
  naive: "var(--amber-500)",
  fixed_hours: "var(--petrol-900)",
};

export const sum = (values: readonly (number | null | undefined)[]): number =>
  values.reduce<number>((total, v) => total + (v ?? 0), 0);

/** Profit over profit with perfect foresight, both summed first (ADR-013). */
export function capture(series: Series, strategy: Strategy, keep: (day: string) => boolean = () => true) {
  const pick = (name: Strategy) => sum(series.days.map((d, i) => (keep(d) ? series.profit[name]?.[i] : 0)));
  const best = pick("perfect_foresight");
  return best > 0 ? pick(strategy) / best : 0;
}

export const cumulative = (values: readonly (number | null)[]) => {
  let total = 0;
  return values.map((v) => (total += v ?? 0));
};

export type Year = { total: number; months: { month: string; eur: number }[]; days: number; best: Day & { eur: number } };

/** What a battery with perfect foresight earns on these days. */
export function simulate(days: Day[], rules: Rules): Year {
  const months = new Map<string, number>();
  let total = 0;
  let best = { ...days[0]!, eur: -Infinity };
  for (const day of days) {
    const eur = profit(optimise(day.prices, rules), day.prices, rules.wear_cost_eur_per_mwh);
    total += eur;
    const month = day.day.slice(0, 7);
    months.set(month, (months.get(month) ?? 0) + eur);
    if (eur > best.eur) best = { ...day, eur };
  }
  return { total, days: days.length, best, months: [...months].map(([month, eur]) => ({ month, eur })) };
}
