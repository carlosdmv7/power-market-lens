import { expect, test } from "vitest";
import { toDays } from "./data";
import { eur, spans } from "./format";
import { capture } from "./stats";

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
