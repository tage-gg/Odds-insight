# Direct bookmaker monitoring

Click **Fetch latest odds** to start one background monitor in the backend. It
fetches the six direct adapters concurrently, then waits 60 seconds
after completion before the next round. Each source retains its own one-minute
rate limit. Repeated start requests reuse the running monitor. A failed source
does not stop the others. The frontend reads saved results every five seconds,
removes expired suggestions, and displays fetch failures.

**Stop monitoring** cancels the monitor. Closing or reloading the page does not
stop it. Restarting the backend stops it and requires another click to start.
Use one backend worker; the monitor is process-local.

## Sources and coverage

- RedDice: existing public Altenar top-event adapter, upcoming football 1X2.
- Betway: all football leagues listed under All, upcoming standard full-time 1X2; requires curl.
  Eight concurrent league requests with compressed responses; the September 29 live test took 14.1 seconds.
  No account session or API key. See [BETWAY_SETUP.md](BETWAY_SETUP.md).
- Marathonbet: existing public top-event adapter, upcoming football 1X2; requires curl.
- Norsk Tipping: existing public daily coupon, football 1X2 for today and tomorrow.
- BetInAsia BLACK: existing price stream, requires `BETINASIA_SESSION_TOKEN` locally.
- Coolbet: backend automatically starts a background Chromium browser for the
  football overview and price feed (first six categories, full-time 1X2). The
  current live test reaches an access-control page; errors are surfaced without
  blocking other sources. Stop monitoring closes the browser. See
  [COOLBET_SETUP.md](COOLBET_SETUP.md). Old Odds API target prices remain excluded.

The adapters retain their existing coverage limits; this is not a complete scrape
of every event and market on each site. BLACK reconnects and takes a bounded
snapshot each round rather than maintaining a continuous socket.

## Edge calculation

Bookmaker snapshots create match identities even when the reference database is
empty. Matching requires the same teams (with the existing explicit language
aliases), home/away order and exact kickoff. Ambiguous matches are excluded.

For each target, the backend compares its price with at least three *other*
bookmaker families. Complete three-way direct snapshots supply de-vigged 1X2
reference probabilities. The target never contributes to its own reference.
Existing fresh Odds API references may supplement this calculation; the frontend,
monitor, startup and recommendation reads never fetch that paid source.

Direct prices expire after five minutes; cached Odds API reference prices after
thirty minutes. Suggestions expire when any participating price expires or the
match starts. Suspended/removed selections disappear on the next successful
snapshot. On fetch failure, the last snapshot retains its original expiry.

Selections require strictly positive edge, no detected reference anomaly, and
edge at most 20% (the existing discrepancy filter). Smaller positive edges and
small/zero rounded suggested stakes are now visible. Stakes remain full Kelly on
the existing €10 reference bankroll; this is not an account balance.

Without three fresh comparison families, there is no calculated suggestion.
In particular, three public adapters without BLACK or cached reference coverage
cannot provide three other sources for each target. Totals still need matching
line-specific reference markets; the automatic direct feeds currently supply 1X2.

## Optional paid reference update

`POST /api/refresh-real-odds` remains a backend-only operation that consumes
credits and updates reference data. It no longer imports target prices. There is
no UI control or automatic schedule calling it. Do not call it as part of the
monitor loop. Existing keys can remain configured without automatic credit use.

## Verification

Run `.venv/bin/python -m unittest discover -s backend/tests -q` and
`npm run build` inside `frontend`. Tests use isolated databases and mocked
transports, including recurring monitoring, failure isolation, source exclusion,
reference freshness, direct-only discovery and positive-edge calculation.
