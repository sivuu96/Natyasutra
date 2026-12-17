import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Block, ComposeResponse } from "@/lib/contract.gen";

/** Real API responses for the demo site (written by src/api/tests/test_web_fixtures.py). */
export function fixture(name: "home" | "class" | "dance-classes"): ComposeResponse {
  return JSON.parse(readFileSync(join(__dirname, "fixtures", `${name}.json`), "utf-8")) as ComposeResponse;
}

export function blockOf(page: ComposeResponse, slug: string, n = 0): Block {
  const found = page.blocks.filter((b) => b.block_slug === slug);
  if (!found[n]) throw new Error(`no ${slug} #${n} in ${page.blocks.map((b) => b.block_slug).join(", ")}`);
  return found[n];
}
