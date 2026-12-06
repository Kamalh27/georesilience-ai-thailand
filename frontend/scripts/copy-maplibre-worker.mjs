// MapLibre v6 spawns an ES-module web worker relative to import.meta.url, which bundlers
// rewrite. Serve the worker (and the chunk it imports) from /public and point MapLibre at it.
import { copyFileSync, mkdirSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const dist = dirname(require.resolve("maplibre-gl/package.json")) + "/dist";
const out = new URL("../public/maplibre/", import.meta.url).pathname;
mkdirSync(out, { recursive: true });
for (const f of readdirSync(dist)) {
  if (/^maplibre-gl-(worker|shared)\.mjs$/.test(f)) copyFileSync(join(dist, f), join(out, f));
}
console.log("maplibre worker copied to public/maplibre/");
