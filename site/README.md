# site/: elections.karazajac.io

Astro 7, static output, in the design of [midterms.karazajac.io](https://midterms.karazajac.io).
It reads `../data/2028/site/*.json` (the contract is [docs/site-data.md](../docs/site-data.md))
and `../docs/method.md`, nothing else.

```sh
npm ci
npm run dev      # http://localhost:4321, without the chat
npm run build    # -> dist/
```

- `src/lib/`: `data.js` (loads the files), `primaries.js` (parties, candidates' colours, and
  the `ODDS` switch), `format.js`, `head.js` (the script that runs before first paint, and the
  security policy), `scale.js`.
- `src/components/`: `Standing` (polls and odds), `TrendLines`, `ElectoralMap`, `PollTable`,
  `Chat`, `TestNote`.
- `src/pages/`: `/`, `/democrats/` and `/republicans/` (`[party].astro`), `/calendar/`, `/map/`,
  `/polls/`, `/methods/`, `/data/`, `/chat/`.
- `src/scripts/`: `page.js` on every page, `chat.js`, and one each for the map, the lines and
  the poll filters. Pages work without JavaScript, except the chat.

**To take the primary odds off the site,** set `ODDS` to `false` in `src/lib/primaries.js`.

**A new leading candidate** is grey until they get a colour in `COLOURS`, in the same file. A
candidate keeps their colour whatever their place in the polls.

**Nothing may run inside a page** but the one script in `src/lib/head.js`: anyone can write in
the chat, so the security policy blocks every other inline script. Put scripts in `src/scripts/`.

The chat's server is `../chat/server.py`. How it all runs: [docs/deploy.md](../docs/deploy.md).
