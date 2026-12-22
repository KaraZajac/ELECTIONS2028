// @ts-check
import sitemap from "@astrojs/sitemap";
import { defineConfig } from "astro/config";

// Static site over the committed export in ../data/2028/site/*.json (written by
// `elections export`). The server rebuilds it whenever main moves; see
// ../docs/deploy.md. PAGES_SITE overrides the canonical origin for a preview.
export default defineConfig({
  site: process.env.PAGES_SITE || "https://elections.karazajac.io",
  trailingSlash: "ignore",
  integrations: [sitemap({ filter: (page) => !page.endsWith("/404/") })],
  build: { format: "directory" },
  // Scope component styles with a class, not a data-astro-cid attribute:
  // same specificity, a third of the bytes on the table-heavy pages.
  scopedStyleStrategy: "class",
  // The data and docs/method.md are read from ../.
  vite: {
    server: { fs: { allow: [".."] } },
    // Never put a small script inside the page: the policy in src/lib/head.js would block it.
    build: { assetsInlineLimit: 0 },
  },
});
