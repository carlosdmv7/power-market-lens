import { Home } from "@/components/Home";
import type { Plan, Track } from "@/lib/data";
import { readData } from "@/lib/files";
import { capture } from "@/lib/stats";

export default function Page() {
  const { backtest } = readData<Track>("track");
  return <Home plans={readData<{ plans: Plan[] }>("plans").plans}
    captured={{ model: capture(backtest, "model"), average: capture(backtest, "week_average"), days: backtest.days.length }} />;
}
