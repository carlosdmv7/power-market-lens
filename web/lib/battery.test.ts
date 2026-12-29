import { expect, test } from "vitest";
import cases from "./battery.cases.json";
import { optimise, profit } from "./battery";

test("earns what the Python optimiser earns, on 400 days and batteries", () => {
  for (const { prices, rules, profit: expected } of cases) {
    const found = profit(optimise(prices, rules), prices, rules.wear_cost_eur_per_mwh);
    expect(Math.abs(found - expected)).toBeLessThan(0.02);
  }
});

test("every schedule respects the battery", () => {
  for (const { prices, rules } of cases) {
    const { charge, discharge } = optimise(prices, rules);
    let level = 0;
    charge.forEach((bought, h) => {
      const sold = discharge[h]!;
      expect(Math.min(bought, sold)).toBeLessThan(1e-6);
      expect(Math.max(bought, sold)).toBeLessThanOrEqual(rules.power_mw + 1e-6);
      level += bought * rules.round_trip_efficiency - sold;
      expect(level).toBeGreaterThan(-1e-6);
      expect(level).toBeLessThanOrEqual(rules.capacity_mwh + 1e-6);
    });
    expect(level).toBeLessThan(1e-6);
  }
});

test("a flat day is not worth trading", () => {
  const day = new Array(24).fill(50);
  expect(Math.max(...optimise(day, cases[0]!.rules).discharge)).toBe(0);
});
