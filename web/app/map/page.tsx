import type { Metadata } from "next";
import { PriceMap } from "@/components/PriceMap";
import type { Meta } from "@/lib/data";
import { readData } from "@/lib/files";

export const metadata: Metadata = { title: "Europe map" };
export default function Page() { return <PriceMap meta={readData<Meta>("meta")} />; }
