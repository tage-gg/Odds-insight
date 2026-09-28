# Coolbet direct integration

The parser, automatically managed Chromium browser, snapshot storage, refresh
endpoint and background monitor integration are implemented. The schema was verified against sports
responses in the user's 28 September 2026 HAR capture. The full capture produced
22 eligible upcoming 1X2 matches and 45 skipped events at its original timestamp.
The capture itself is not imported as current odds.

**Live test result:** Chromium starts automatically, but Coolbet currently shows
an Incapsula access-control page in that browser in this environment. No fresh
sports data was collected in this test. The collector reports this accurately,
retains previous prices with their original expiry and lets other sources continue.

## Automatic browser lifecycle

**Fetch latest odds** starts monitoring. On Coolbet's first refresh, the backend
starts a headless Chromium browser with an isolated temporary profile and opens
`https://www.coolbet.com/en/sports/football`. Subsequent successful refreshes reuse
that browser. The page's own browser context requests the verified sports JSON
with same-origin session handling and caching disabled. No standalone HTTP client
or replayed HAR cookies are used for this path.

**Stop monitoring**, backend shutdown and cancelled fetches close the browser and
Playwright driver. Failed fetches close the browser; the next scheduled round
tries a clean launch. A complete round has a 75-second timeout. The monitor retains
its 60-second pause between rounds, so this is periodic fetching, not tick-by-tick
streaming. Run one backend worker.

The browser does not use your Safari/Chrome profile, save account logins, import
cookies, disable TLS validation or solve access challenges. Its own ephemeral
session lasts only while the collector is running. No manual page opening is
required, but automatic access still depends on Coolbet accepting this browser.

`start-backend.command` installs the matching Chromium binary if it is missing.
For a manual setup, run `python -m playwright install chromium` with the backend
virtual environment active. Playwright is already listed in requirements.

## Verified request and response shape

- GET `https://www.coolbet.com/s/sbgate/sports/fo-category/`
  with `categoryId=62`, `country=NO`, `isMobile=0`, `language=en`,
  `layout=EUROPEAN`, `limit=6`, `matchTypeFilter=all`.
- POST `https://www.coolbet.com/s/sb-odds/odds/current/fo-line/`
  with `{"marketIds": [[market_id], ...]}`; requests are bounded to 60 markets.
- Category `sport_id=1`, `sport_icon=football`; event sport category 62.
- Full-time `Match Result (1X2)`, market type 81, no line or sequence.
- Outcomes `[Home]`, `Draw`, `[Away]` join to prices by outcome ID; both
  `match_id` and `market_id` must also match. `value` contains decimal odds.
- Live, started, closed and suspended markets are excluded. Missing prices,
  ambiguous IDs or unexpected formats reject the snapshot rather than silently
  replacing it with partial data.

Coverage is the observed **six-category football overview**, not all Coolbet
leagues. There is no invented pagination. A successful snapshot replaces this
bounded overview atomically, including a verified empty result. Each source is
subject to the existing one-minute cooldown and five-minute quote expiry.

## Backend integration

`POST /api/coolbet/refresh` fetches through the automatically started browser. The shared monitor calls it alongside
the other four providers. `GET /api/coolbet/odds` returns snapshots, source status,
coverage and timestamps. A configured transport does not mean its latest request
succeeded; consult `status.error` and `last_success`.

Snapshots discover matches independently of The Odds API and participate in the
existing positive-edge analysis. The target's own price never contributes to its
comparison market. Coolbet never falls back to Odds API target prices.

## Data handling and validation

Only whitelisted public sports fields from two captured match examples are saved
in `backend/tests/fixtures/coolbet_football.json`. No HAR headers, cookies,
authorization data or account records are stored in the repository. Tests cover
ID joins, unsupported markets, live/suspended prices, malformed responses, atomic
replacement, HTTP failures, rate limiting, automatic browser launch/reuse,
cancellation cleanup, blocked pages and sanitized errors. Mocked browser tests
verify orchestration; they do not imply successful live Coolbet access.

Run `.venv/bin/python -m unittest discover -s backend/tests -q` from the repo root,
and `npm run build` in `frontend`.
