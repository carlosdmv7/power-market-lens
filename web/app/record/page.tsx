import type { Metadata } from "next";
import { Record } from "@/components/Record";
import type { Track } from "@/lib/data";
import { readData } from "@/lib/files";

export const metadata: Metadata = { title: "Track record" };
export default function Page() { return <Record track={readData<Track>("track")} />; }
