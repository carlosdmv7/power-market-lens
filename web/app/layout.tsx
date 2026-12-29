import "./globals.css";
import type { Metadata, Viewport } from "next";
import { fontClasses } from "./fonts";
import { readData } from "@/lib/files";
import { fullDay } from "@/lib/format";
import type { Meta } from "@/lib/data";

const about = "When should a battery buy and sell electricity tomorrow? A daily plan for Spain, made before the prices are known and scored afterwards.";
export const metadata: Metadata = {
  title: { default: "Power Market Lens: what should a battery do tomorrow?", template: "%s · Power Market Lens" },
  description: about,
  openGraph: { title: "What should a battery do tomorrow?", description: about, type: "website" },
};
export const viewport: Viewport = { themeColor: "#274C56" };

export default function Layout({ children }: { children: React.ReactNode }) {
  const meta = readData<Meta>("meta");
  return (
    <html lang="en" className={fontClasses}>
      <body>
        <a className="skip" href="#content">Skip to content</a>
        {children}
        <footer>
          <div className="wrap">
            <span>
              Built by <a href="https://carlosdmv7.github.io/personal-portfolio/">Carlos De Manuel</a>, Data &amp; Analytics Engineer ·{" "}
              <a href="https://www.linkedin.com/in/carlos-de-manuel/">LinkedIn</a> ·{" "}
              <a href="https://github.com/carlosdmv7/power-market-lens">Source</a>
            </span>
            <span>
              Prices through {fullDay(meta.prices_through)}. Data: ENTSO-E Transparency Platform; weather by{" "}
              <a href="https://open-meteo.com/">Open-Meteo</a> (CC BY 4.0).
            </span>
          </div>
        </footer>
      </body>
    </html>
  );
}
