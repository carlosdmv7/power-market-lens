import { optimise, profit, type Rules } from "./battery";
import { addDays } from "./data";
import type { Day, Driver, Plan, Series, Strategy } from "./data";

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

/** What each plan does, for a reader who has not seen the method. */
export const MEANING: Record<Strategy, string> = {
  perfect_foresight: "impossible: it knows every price",
  model: "forecasts prices from weather and recent prices",
  week_average: "expects the average of the last seven days",
  naive: "expects last week's prices again",
  fixed_hours: "never looks at a price",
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

/**
 * The mean price in the hours a schedule uses, taken apart: the usual price,
 * what each driver adds and the expected price. "Usual" is what is left after
 * the drivers: the seven-day average and a constant of about one euro.
 */
export function priceSum(plan: Plan, amounts: number[]) {
  const on = amounts.flatMap((v, i) => (v > 1e-6 ? [i] : []));
  if (!plan.why || !on.length) return null;
  const mean = (values: number[]) => on.reduce((total, i) => total + values[i]!, 0) / on.length;
  const drivers = Object.fromEntries(Object.entries(plan.why).map(([d, v]) => [d, mean(v)])) as Record<Driver, number>;
  const expected = mean(plan.forecast);
  return { usual: expected - sum(Object.values(drivers)), drivers, expected };
}

/** The last twelve complete months, so no bar of the chart is half a month. */
export function fullYear(days: Day[]): Day[] {
  const last = days.at(-1)?.day;
  if (!last) return [];
  const monthOver = addDays(last, 1).endsWith("-01");
  const end = monthOver ? addDays(last, 1) : `${last.slice(0, 7)}-01`;
  const start = `${Number(end.slice(0, 4)) - 1}${end.slice(4)}`;
  return days.filter((d) => d.day >= start && d.day < end);
}

export type Year = { total: number; months: { month: string; eur: number }[]; first: string; last: string; best: Day & { eur: number } };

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
  return { total, first: days[0]?.day ?? "", last: days.at(-1)?.day ?? "", best, months: [...months].map(([month, eur]) => ({ month, eur })) };
}
