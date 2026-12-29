/**
 * The battery's best schedule for one day, in the browser.
 *
 * The same problem as src/power_market_lens/battery/optimiser.py, which solves it
 * as a mixed-integer program with SciPy. One cycle a day makes it simpler: the
 * energy sold never exceeds the capacity, so the battery can never overfill and
 * only "never sell what is not stored yet" is left. That is a flow along the
 * day's hours, solved exactly by always adding the most profitable buy-sell pair.
 * battery.cases.json holds Python's answers, and the tests compare the two.
 */

export type Rules = {
  power_mw: number;
  capacity_mwh: number;
  round_trip_efficiency: number;
  wear_cost_eur_per_mwh: number;
};

export type Schedule = { charge: number[]; discharge: number[] };

const TIE_BREAK = 1e-5; // same as Python: the earliest of equal schedules wins
const EPS = 1e-9;

/** Add the best pair until none earns money. `buy`/`sell` false forbids an hour. */
function solve(prices: number[], rules: Rules, buy: boolean[], sell: boolean[]) {
  const n = prices.length;
  const { power_mw: power, capacity_mwh: capacity, round_trip_efficiency: eff } = rules;
  const stored = new Array<number>(n).fill(0); // charged, after losses
  const sold = new Array<number>(n).fill(0);
  const level = new Array<number>(n).fill(0); // stored at the end of each hour
  let left = capacity;
  let value = 0;

  while (left > EPS) {
    let best = EPS, from = -1, to = -1, room = 0;
    for (let s = 0; s < n; s++) {
      if (!buy[s] || power * eff - stored[s]! <= EPS) continue;
      const cost = (prices[s]! + TIE_BREAK * (s + 1)) / eff;
      const gain = (t: number) =>
        prices[t]! - rules.wear_cost_eur_per_mwh - TIE_BREAK * (t + 1) - cost;
      const free = Math.min(left, power * eff - stored[s]!);
      for (let t = s + 1; t < n; t++) {
        if (sell[t] && power - sold[t]! > EPS && gain(t) > best) {
          best = gain(t); from = s; to = t; room = Math.min(free, power - sold[t]!);
        }
      }
      // Selling earlier than this purchase works if enough was stored in between:
      // the energy sold then is replaced now.
      let slack = Infinity;
      for (let t = s - 1; t >= 0; t--) {
        slack = Math.min(slack, level[t]!);
        if (slack <= EPS) break;
        if (sell[t] && power - sold[t]! > EPS && gain(t) > best) {
          best = gain(t); from = s; to = t; room = Math.min(free, power - sold[t]!, slack);
        }
      }
    }
    if (from < 0) break;
    stored[from]! += room;
    sold[to]! += room;
    for (let h = Math.min(from, to); h < Math.max(from, to); h++) level[h]! += from < to ? room : -room;
    left -= room;
    value += best * room;
  }
  return { stored, sold, value };
}

export function optimise(prices: number[], rules: Rules): Schedule {
  const all = prices.map(() => true);
  let best = { stored: prices.map(() => 0), sold: prices.map(() => 0), value: 0 };
  // Buying and selling in the same hour is impossible, yet very negative prices
  // would pay for it. Where a solution does it, try the hour as one, then the other.
  const open = [{ buy: all, sell: all }];
  while (open.length > 0) {
    const node = open.pop()!;
    const found = solve(prices, rules, node.buy, node.sell);
    if (found.value <= best.value + EPS) continue;
    const both = found.stored.findIndex((c, h) => c > EPS && found.sold[h]! > EPS);
    if (both < 0) { best = found; continue; }
    open.push({ ...node, buy: node.buy.with(both, false) }, { ...node, sell: node.sell.with(both, false) });
  }
  return {
    charge: best.stored.map((mwh) => mwh / rules.round_trip_efficiency),
    discharge: best.sold,
  };
}

/** What a schedule earns at these prices, after wear, EUR. */
export function profit(schedule: Schedule, prices: number[], wear: number): number {
  return prices.reduce(
    (sum, price, h) => sum + price * (schedule.discharge[h]! - schedule.charge[h]!) - wear * schedule.discharge[h]!,
    0,
  );
}
