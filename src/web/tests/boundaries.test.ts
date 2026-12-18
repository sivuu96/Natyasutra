import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** The plan's lint rule: blocks and UI primitives only render the slots they are given. They hold no journey logic,
 * so they may not fetch (lib/api), read the request (next/headers), know the visitor or preview state, or reach
 * into the page route. Everything they need comes in through props from the registry. */
const GUARDED = ["src/components/blocks", "src/components/ui"];
const FORBIDDEN = [/^@\/lib\/(api|preview|visitor|seo)$/, /^@\/app\//, /^next\/(headers|navigation|server)$/,
  /^server-only$/, /^@\/components\/layout\//];

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? files(join(dir, e.name)) : /\.tsx?$/.test(e.name) ? [join(dir, e.name)] : []);
}

describe("module boundaries", () => {
  const sources = GUARDED.flatMap((dir) => files(join(__dirname, "..", dir)));

  it("finds the block and UI sources", () => {
    expect(sources.length).toBeGreaterThan(20);
  });

  it("keeps blocks and UI primitives free of data fetching and request state", () => {
    const offending = sources.flatMap((file) =>
      [...readFileSync(file, "utf8").matchAll(/(?:from|import)\s*\(?\s*["']([^"']+)["']/g)]
        .map((m) => m[1])
        .filter((spec) => FORBIDDEN.some((rule) => rule.test(spec)))
        .map((spec) => `${file.split("/src/").pop()} imports ${spec}`));
    expect(offending).toEqual([]);
  });
});
