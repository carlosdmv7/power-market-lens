import { expect, test } from "vitest";
import { addDays, toDays } from "./data";
import { eur, spans } from "./format";
import type { Plan } from "./data";
import plans from "../fixtures/sample/plans.json";
import { capture, fullYear, priceSum } from "./stats";

test("days keep their real length and incomplete ones are dropped", () => {
  const cents = [...Array(23).fill(100), ...Array(24).fill(null), ...Array(24).fill(250)];
  const days = toDays({ zone: "ES", first_day: "2026-03-29", odd_days: { "2026-03-29": 23 }, cents });
  expect(days.map((d) => [d.day, d.prices.length, d.prices[0]])).toEqual([
    ["2026-03-29", 23, 1],
    ["2026-03-31", 24, 2.5],
  ]);
});

test("capture is a ratio of sums, not a mean of ratios", () => {
  const series = { days: ["a", "b"], profit: { perfect_foresight: [100, 10], model: [100, 0] }, error: {} };
  expect(capture(series, "model")).toBeCloseTo(100 / 110);
});

test("hours read as spans, and midnight ends a day", () => {
  expect(spans([11, 12, 13, 22, 23], [0.4, 1, 0, 1, 1])).toBe("11:00–13:00 and 22:00–00:00");
});

test("money never reads as minus zero", () => {
  expect([eur(-0.2), eur(-1234.5, 2)]).toEqual(["€0", "−€1,234.50"]);
});

test("a year is twelve complete months", () => {
  const until = (last: string) => Array.from({ length: 420 }, (_, i) => ({ day: addDays(last, i - 419), prices: [] }));
  const ends = (last: string) => { const y = fullYear(until(last)); return [y[0]!.day, y.at(-1)!.day]; };
  expect(ends("2026-12-29")).toEqual(["2025-12-01", "2026-11-30"]);
  expect(ends("2026-12-31")).toEqual(["2026-01-01", "2026-12-31"]);
  expect(ends("2028-02-28")).toEqual(["2027-02-01", "2028-01-31"]);
  expect(fullYear([])).toEqual([]);
});

test("the explained prices add up to the forecast", () => {
  const explained = (plans.plans as unknown as Plan[]).filter((p) => p.why);
  expect(explained.length).toBeGreaterThan(5);
  for (const plan of explained) {
    const sell = priceSum(plan, plan.discharge);
    if (!sell) continue;
    const total = sell.usual + Object.values(sell.drivers).reduce((a, b) => a + b, 0);
    expect(total).toBeCloseTo(sell.expected, 6);
  }
  expect(priceSum(explained[0]!, explained[0]!.charge.map(() => 0))).toBeNull();
});
