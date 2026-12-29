import { readFileSync } from "node:fs";
import { join } from "node:path";

/** Read a data file while the site is being built, so pages arrive already filled. */
export const readData = <T>(name: string): T =>
  JSON.parse(readFileSync(join(process.cwd(), "public/data", `${name}.json`), "utf8")) as T;
