// Read-only access to the export in <repo>/data/2028/site/*.json, written by
// `elections export`. Resolved from process.cwd(), never import.meta.url:
// Astro emits prerender chunks a directory deeper than their source, which
// silently moves any module-relative path.
import fs from "node:fs";
import path from "node:path";
import { execSync } from "node:child_process";

const SITE = path.join("data", "2028", "site");

function findRepo(start) {
  let dir = path.resolve(start);
  for (let i = 0; i < 6; i++) {
    if (fs.existsSync(path.join(dir, SITE))) return dir;
    dir = path.dirname(dir);
  }
  throw new Error(`${SITE}/ not found walking up from ${start}`);
}

export const REPO = findRepo(process.cwd());
const cache = new Map();

function load(name) {
  if (!cache.has(name)) cache.set(name, JSON.parse(fs.readFileSync(path.join(REPO, SITE, name), "utf8")));
  return cache.get(name);
}

export const meta = () => load("meta.json");
export const primaries = () => load("primaries.json");
export const primaryPolls = () => load("primary_polls.json").polls;
export const map = () => load("map.json");
export const seats = () => load("seats.json");

/** The commit this build is made from: the deploy timer compares it with main. */
export function buildCommit() {
  try {
    return execSync("git rev-parse HEAD", { cwd: REPO, stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
  } catch {
    return "unknown";
  }
}
