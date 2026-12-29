import type { Rules } from "./battery";

export type Plan = {
  day: string;
  run_type: "live" | "backtest";
  recorded_at: string | null;
  hour: number[];
  forecast: number[];
  low: number[];
  high: number[];
  price: (number | null)[];
  charge: number[];
  discharge: number[];
  best_charge: number[];
  best_discharge: number[];
  average_charge: number[];
  average_discharge: number[];
  wear: number;
  profit: { model: number | null; average: number | null; best: number | null };
  why?: Record<Driver, number[]>;
};
export type Driver = "wind" | "sun" | "temperature" | "neighbours" | "calendar" | "recent_prices";
export type Strategy = "perfect_foresight" | "model" | "week_average" | "naive" | "fixed_hours";
export type Series = {
  days: string[];
  profit: Partial<Record<Strategy, (number | null)[]>>;
  error: Partial<Record<Strategy, (number | null)[]>>;
};
export type Track = { backtest: Series; live: Series };
export type Meta = {
  generated_at: string;
  prices_through: string;
  zones: { code: string; name: string; country: string }[];
  battery: Rules;
};
export type ZonePrices = {
  zone: string;
  first_day: string;
  odd_days: Record<string, number>;
  cents: (number | null)[];
};
export type Replay = {
  start: string;
  hours: number;
  prices: Record<string, (number | null)[]>;
  renewable: Record<string, (number | null)[]>;
  flows: Record<string, (number | null)[]>;
};

export type Day = { day: string; prices: number[] };

export const addDays = (day: string, count: number) =>
  new Date(Date.parse(day) + count * 86_400_000).toISOString().slice(0, 10);

/** Split the flat list of cents into local days; incomplete days are left out. */
export function toDays(file: ZonePrices): Day[] {
  const days: Day[] = [];
  let at = 0;
  for (let day = file.first_day; at < file.cents.length; day = addDays(day, 1)) {
    const hours = file.odd_days[day] ?? 24;
    const cents = file.cents.slice(at, at + hours);
    if (cents.every((c) => c !== null)) days.push({ day, prices: cents.map((c) => c / 100) });
    at += hours;
  }
  return days;
}

export async function load<T>(name: string): Promise<T> {
  const reply = await fetch(`${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/data/${name}.json`);
  if (!reply.ok) throw new Error(`${name}: ${reply.status}`);
  return reply.json() as Promise<T>;
}
