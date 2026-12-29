import type { Metadata } from "next";
import { Simulator } from "@/components/Simulator";
import type { Meta } from "@/lib/data";
import { readData } from "@/lib/files";

export const metadata: Metadata = { title: "Your battery" };
export default function Page() { return <Simulator meta={readData<Meta>("meta")} />; }
