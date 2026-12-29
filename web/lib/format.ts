const number = (digits: number) =>
  new Intl.NumberFormat("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });

const signed = (value: number, digits: number, unit: string) => {
  const text = number(digits).format(Math.abs(value));
  const zero = Number(Math.abs(value).toFixed(digits)) === 0;
  return `${value < 0 && !zero ? "−" : ""}${unit}${text}`;
};
export const eur = (value: number, digits = 0) => signed(value, digits, "€");
export const num = (value: number, digits = 0) => signed(value, digits, "");
export const pct = (share: number, digits = 1) => `${num(share * 100, digits)}%`;

const at = (day: string) => new Date(`${day.slice(0, 10)}T12:00:00Z`);
export const longDay = (day: string) =>
  at(day).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
export const shortDay = (day: string) =>
  at(day).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
export const fullDay = (day: string) =>
  at(day).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
export const clock = (hour: number) => `${String(hour % 24).padStart(2, "0")}:00`;

/** The stretches of hours where a schedule does something, `to` not included. */
export function runs(amounts: number[]): { from: number; to: number }[] {
  const out: { from: number; to: number }[] = [];
  amounts.forEach((v, i) => {
    if (v <= 1e-6) return;
    const last = out.at(-1);
    if (last?.to === i) last.to = i + 1;
    else out.push({ from: i, to: i + 1 });
  });
  return out;
}

/** "12:00–14:00" for the hours where a schedule does something. */
export function spans(hours: number[], amounts: number[]): string {
  return runs(amounts).map((r) => `${clock(hours[r.from]!)}–${clock(hours[r.to - 1]! + 1)}`).join(" and ");
}
