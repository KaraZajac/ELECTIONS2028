# How elections.karazajac.io runs

The site in `site/` is a static Astro build over the committed files in `data/2028/site/`
(contract: [site-data.md](site-data.md)) and `docs/method.md`. Building it takes Node 22.12 or
later, and no Python, database or secret. The chat is one small Python server beside it.

## Build

```sh
git clone https://github.com/KaraZajac/ELECTIONS2028
cd ELECTIONS2028/site
npm ci
npm run build          # -> site/dist/, about 2 s
```

`astro.config.mjs` sets the canonical address; `PAGES_SITE` overrides it for a preview.

## Staying current

It is served from the same machine as karazajac.io, behind Cloudflare, with a mirror on Tor.
The server keeps a clone in `/srv/src/elections.karazajac.io`.

`elections-sync.timer` runs every 10 minutes. It compares `main` on GitHub with the `commit` in
the live `/build.json`, and when they differ runs `site-deploy elections.karazajac.io site`
(pull, `npm ci`, build, copy to the web root, refresh the onion mirror). So a commit is live
within about 10 minutes. A failed build leaves the last good site up.

- Now: `systemctl start elections-sync.service`
- Logs: `journalctl -u elections-sync.service`

Open pages ask `/build.json` every 5 minutes, and offer a reload when there is newer data.

## The chat

`elections-chat.service` runs `chat/server.py` from the server's clone, on 127.0.0.1:8028. It has
a user of its own, can write only to `/var/lib/elections-chat/` (the messages, in
`chat.sqlite3`), and can reach nothing outside the machine. `elections-sync` restarts it when
`chat/server.py` changes; open pages reconnect by themselves and miss nothing.

Caddy passes it three paths, `/chat/stream`, `/chat/send` and `/chat/delete`. `/chat/` itself is
a page of the site. For the limits per visitor, Caddy sets `X-Forwarded-For`:

- on the website, to `CF-Connecting-IP`, but only for requests that come from Cloudflare's own
  addresses. The server can be reached without Cloudflare, and there anyone could write anything
  in that header, so such a visitor counts as the address they connect from;
- on the onion, to the word `onion`: visitors there can't be told apart.

**The host.** `CHAT_HOST_KEY` in `/etc/elections-chat/env` (root only) lets its holder delete
any message and shut someone out. `https://elections.karazajac.io/chat/#host=KEY`, opened once,
makes a browser the host's. To change the key, edit that file and restart the service.

- Off: `systemctl stop elections-chat` (until the next boot), or `systemctl disable --now
  elections-chat`. The rest of the site carries on, and the chat says it isn't answering.
- Empty it: stop the service, delete `/var/lib/elections-chat/chat.sqlite3`, start it.
- Logs: `journalctl -u elections-chat`. Errors only: nobody's messages or addresses are logged.

## What may run in a page

Every page carries a security policy (`site/src/lib/head.js`) that lets the browser run only the
site's own script files. Caddy adds `frame-ancestors 'none'`, so no other site can put these
pages in a frame.
