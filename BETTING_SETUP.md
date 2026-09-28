> **Workflow updated:** The current direct-data workflow is documented in
> [DIRECT_DATA_SETUP.md](DIRECT_DATA_SETUP.md). The historical UI instructions below
> about paid fetching, expired-price scans and Coolbet via The Odds API are superseded.
> The frontend now starts direct bookmaker monitoring and never refreshes The Odds API.

# Odds Insight: your five-bookmaker setup

This is a Markdown-formatted setup guide saved with the requested `.mp` extension.
Updated: 11 September 2026.

## What is ready, and what still needs access

The local app now prepares a manual-review shortlist specifically for:

- Reddice — https://reddice.com/
- Marathonbet — https://marathonbet.com/
- BetInAsia BLACK — https://black.betinasia.com/
- Coolbet — https://coolbet.com/
- Norsk Tipping — https://www.norsk-tipping.no/

The Odds API supplies the reference market. A separate quote from one of these
five destinations is required before the app can calculate an edge at that site.
It never substitutes Pinnacle, Betsson or another reference bookmaker's price
for a price available in your funded account.

Implemented now:

1. Use **Fetch latest odds** to request current reference markets with your existing The Odds API key. Use **Scan saved odds** to recalculate locally without provider requests.
2. Import Coolbet target prices when the provider returns them.
3. Optionally import Marathon Bet prices after you confirm the regional match.
4. Accept authenticated, normalized target quotes for all five destinations.
5. Compare target prices with an independent-of-target market consensus.
6. Show match, kickoff, market, selection, bookmaker and connection status.
7. Open the bookmaker directly from each selection card with one click.
8. Open a supplied event/market/betslip link when available; otherwise explicitly
   show that only the bookmaker homepage can be opened.

Not implemented or connected:

- Login, balances, stake limits or account-specific offers at any bookmaker.
- A scraper or official data adapter for Reddice, BetInAsia BLACK or Norsk Tipping.
- Guaranteed prefilled betslips for any of the sites.
- Submitting wagers from this app, or detecting a bookmaker's acceptance receipt.
- Scheduled background provider scans. Provider requests run only through **Fetch latest odds**.

**Opening a link does not place a bet.** You must verify
the current price, enter your stake and make the final confirmation on the
bookmaker's own site. Only its accepted-bet receipt confirms placement.

## 1. Check the integrations for your actual accounts

| Destination | Current integration | What you need to do |
| --- | --- | --- |
| Coolbet | The Odds API lists `coolbet` in region `eu`; adapter implemented | Ensure your feed returns it for your competitions. Compare the quoted event, rules and prices with your actual account. No account credentials are required by this app. |
| Marathonbet.com | Direct public JSON integration from `new.marathonbet.com`, verified 26 September 2026 | Fetch latest odds includes upcoming football top events, full-time 1X2. Requires system curl. See README. The separate Odds API Marathonbet mapping remains disabled unless account compatibility is confirmed. |
| Reddice | No suitable public integration verified during this work | Confirm the exact site address with your account support. Request a permitted odds feed and event/selection links, with documentation. A destination link alone is not a price connection. |
| BetInAsia BLACK | No currently usable account API verified during this work | Ask BLACK support about current API access for your account, including documentation, credentials and effective prices/commission. Do not assume historical broker API products still operate. |
| Norsk Tipping | Public Oddsen daily-coupon JSON adapter, live-tested 28 September 2026 | Upcoming football, full-time 1X2, today and tomorrow. Included in Fetch latest odds; no token needed. See NORSK_TIPPING_SETUP.md. No bet placement. |

Official sources checked:

- [The Odds API bookmaker list](https://the-odds-api.com/sports-odds-data/bookmaker-apis.html)
- [The Odds API v4 documentation](https://the-odds-api.com/liveapi/guides/v4/)
- [Norsk Tipping API portal](https://api-portal.norsk-tipping.no/)

The provider documents optional `includeLinks=true` and `includeSids=true`.
The app requests them. Links are not promised for every bookmaker or selection.
Only HTTPS links on the destination's configured domain/subdomains are accepted.
For example, a Marathon `.co.uk` link will not silently become a `.com` event URL.
Coverage can change and depends on sport, region and plan; consult the sources
before buying any additional feed subscription.

### Message you can send to each support team

> I want to build a personal, local football odds comparison tool for my existing
> account. It will compare your available prices with a separate reference feed,
> prepare selections, and leave final bet confirmation to me on your website.
> Do you offer or permit an API or licensed data feed for this use? Please send
> the current documentation, access requirements, rate limits, event/market/
> selection IDs, timestamps, effective prices including commission, and supported
> event or betslip links. Does the feed match my account's country and product?
> Can the link prepare a selection without submitting a wager?

No messages have been sent on your behalf.

## 2. Configure the reference feed

Use the existing `backend/.env`. Do not overwrite a working API key.
Copy from `backend/.env.example` only if `.env` does not already exist.

Relevant values:

```dotenv
ODDS_API_KEY=YOUR_EXISTING_THE_ODDS_API_KEY
ODDS_API_REGIONS=uk,eu
ODDS_API_MARKETS=h2h,totals
ODDS_API_TOTAL_LINE=2.5
MARATHONBET_FEED_MATCHES_ACCOUNT=false
TARGET_QUOTES_IMPORT_TOKEN=
```

Keep `eu` included for Coolbet and Marathon coverage. Preserve your configured
`ODDS_API_SPORTS`; reducing it to competitions you actually use reduces requests.
The configured service is **the-odds-api.com**, not similarly named providers.
No bookmaker login or password belongs in this configuration.

Set `MARATHONBET_FEED_MATCHES_ACCOUNT=true` only after you have confirmed that
the returned Marathon feed is appropriate for your `.com` account. Restart the
backend after changing `.env` values.

The app makes one provider request per configured competition per fetch, requesting
both markets and the configured regions. The provider's quota formula is documented
in its v4 guide. Avoid repeatedly clicking Fetch latest odds while troubleshooting missing feeds.
A paid plan is not proof that a particular bookmaker/market is available.

## 3. Start the app and check connections

In a terminal at the repository root:

```bash
./start-backend.command
```

In another terminal at the repository root:

```bash
./start-frontend.command
```

Open http://localhost:5173/ and click **Fetch latest odds** once to save current markets. After that, use **Scan saved odds** for local testing without consuming API credits.

The five-bookmaker panel distinguishes:

- **Prices available:** valid, recent mapped prices are present. This does not mean
  an account is logged in or that any selection meets the screening rules.
- **Awaiting provider prices:** the automatic mapping is enabled, but no recent
  quotes were returned for it. Check coverage, timestamps and configured regions.
- **Adapter required:** obtain a permitted feed and connect it using the contract
  below. Marathon also has this status while its regional mapping is disabled.

Existing cached odds from before this update do not create target quotes.
Fetch latest odds once after installing the update. Local scans never renew quote timestamps or automatically fetch expired data.

## 4. Connect the remaining price feeds

This is the remaining integration work for Reddice, BetInAsia BLACK and Norsk
Tipping (and Marathon if its provider feed is not appropriate). It requires real
provider documentation and access, not merely an API key placeholder.

A permitted feed adapter must:

1. Read available prices from the destination or its licensed provider.
2. Match the event to the reference fixture ID. Use the same home/away ordering,
   competition, kickoff time and market period. Build and verify an explicit
   event-ID mapping. Do not silently use fuzzy team-name matches.
3. Normalize to full-time, 90-minute football match result or half-goal totals.
   Do not map qualification, extra-time, half-time, handicaps, Asian quarter
   lines, boosts or parlays into these markets.
4. Emit the actual observation timestamp with timezone, never refresh an old
   timestamp to make data appear current.
5. Emit an optional supplied HTTPS link for the exact destination. Preserve a
   selection-specific link if supported; otherwise supply an event link or omit it.
6. Send the records to the local authenticated import endpoint.
7. Stop publishing quotes when their market is suspended. Quotes expire within
   five minutes; immediate suspension removal needs an adapter enhancement or
   final-site verification. The current import API only upserts quotes.

Reference fixture IDs, teams and kickoff are available in
`GET http://127.0.0.1:8000/api/fixtures` (backend analysis endpoint).
The app validates that the submitted team names and kickoff match that record
exactly. This check catches mismatches; it cannot prove that a manually asserted
cross-provider mapping is correct.

### Enable authenticated imports

Generate a random token locally:

```bash
backend/.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Save the value in `backend/.env` as `TARGET_QUOTES_IMPORT_TOKEN`, then restart the
backend. This token protects local quote imports; it is not a bookmaker API key.
Keep it out of Git, screenshots, frontend code and shared sample files.
The backend binds to localhost through the provided launcher. Do not expose this
development server publicly; the other existing analysis endpoints are not an
authenticated hosted service.

### JSON contract

Save a file such as `/private/tmp/target-quotes.json`. This is a template, not live
data: replace **every** example identity, timestamp, price and URL with verified
values from the actual event/feed before importing.

```json
{
  "quotes": [
    {
      "bookmaker_id": "norsk_tipping",
      "fixture_id": "REPLACE_WITH_REFERENCE_FIXTURE_ID",
      "home_team": "EXACT_REFERENCE_HOME_TEAM",
      "away_team": "EXACT_REFERENCE_AWAY_TEAM",
      "kickoff": "2026-09-12T16:00:00Z",
      "market": "h2h",
      "outcome": "home",
      "line": null,
      "decimal_odds": 2.4,
      "observed_at": "2026-09-11T18:00:00Z",
      "event_url": null,
      "source_reference": "your-approved-feed:event-and-selection-id"
    }
  ]
}
```

Allowed `bookmaker_id` values: `reddice`, `marathonbet`, `betinasia`, `coolbet`,
`norsk_tipping`.

- `h2h`: outcome `home`, `draw` or `away`; `line` must be null.
- `totals`: outcome `over` or `under`; `line` must be a nonnegative half-goal value,
  e.g. 2.5. The reference feed must contain the exact same line at three bookmakers.
- `decimal_odds`: actual offered decimal odds, greater than 1 and finite.
- `observed_at`: actual timezone-aware observation, less than five minutes old.
- `source_reference`: traceable non-secret provider/event/selection identifier.
- `event_url`: null or a supplied link on that bookmaker's configured domain.
- Maximum 500 records per request. A failed validation rolls back the whole batch.

The comparison assumes zero commission and a standard cash single. For broker or
exchange prices with commission, this contract currently needs an extension for
fee-aware expected returns before those offers can be treated as usable targets.
Do not import raw commission-bearing odds and assume their calculated edge is net.

From the **backend directory**:

```bash
.venv/bin/python -m app.import_target_quotes /private/tmp/target-quotes.json --validate-only
.venv/bin/python -m app.import_target_quotes /private/tmp/target-quotes.json
```

The first command checks structure only. The second sends the data to the local
server, which also checks fixture identity and freshness. The helper reads the
local token without putting it in command-line arguments.

For an adapter, the equivalent HTTP interface is:

```text
POST http://127.0.0.1:8000/api/import/target-quotes
Content-Type: application/json
X-Import-Token: YOUR_LOCAL_IMPORT_TOKEN
Body: the JSON contract above
```

Fresh imported quotes enter the shortlist on its next automatic reload (within a
minute). The reload reads stored data and does not spend provider API credits.
Use **Scan saved odds** to reload imported records immediately without provider requests. Only **Fetch latest odds** consumes provider credits.

## 5. Review and place a selection

1. Check that your bookmaker has recent prices in the connection panel.
2. Read the match, kickoff, full market description and selection.
3. Click **Open [bookmaker]** to go directly to the bookmaker in a new tab.
   There is no checkbox, intermediate review panel or extra API request.
4. If the card says the link opens the homepage, find the match yourself.
5. In your account, check the selection, current offered price, market rules,
   available stake and currency. Enter the amount you choose there.
6. If you choose to proceed, confirm on the bookmaker site and check its receipt.

Do not interpret a link click, HTTP 200 or
`bet_placed: false` as an accepted bet. There is no placement endpoint.
The app cannot detect odds changes after the saved quote, partial acceptance,
account limits, rejected bets or a receipt at the destination.

## 6. Current screening policy and limitations

Defined in `backend/app/recommendations.py`:

- At least three distinct reference bookmaker families; regional copies of known
  brands are collapsed. These families are not necessarily statistically independent.
- All five target brands are excluded from the reference consensus.
- Margins are removed separately per reference bookmaker and probabilities averaged.
- Estimated edge = reference probability × actual target decimal odds − 1.
- Edges from 3% to 20% qualify; larger discrepancies are excluded for investigation.
- Reference prices/fetches expire after 30 minutes; target quotes after five minutes;
  all selections expire at kickoff.
- Suspicious reference markets, mismatched goal lines and non-live reference imports
  are excluded. Demo data and generic CSV imports cannot stand in for live references.
- All qualifying selections per fixture are shown, across markets and bookmakers, with no overall limit.
- Suggested stake uses a €10 total reference bankroll (not €10 per bet):
  `floor(100 × 10 × min(1, max(0, edge / (decimal_odds − 1)))) / 100` euros.
  This is full Kelly, rounded down to cents, with no 2% cap.
  Only selections with a rounded suggested stake strictly above €0.10 are shown; bookmaker minimums never increase the suggestion.
- Estimated edge and suggested stake appear on the card and in copied details. The €10 reference is not a connected balance and is not debited.
- No bankroll access, bet submission, execution retries or bet tracking.

This is a market-comparison heuristic, not a validated profitable betting model.
A target price may change before you open the site. Showing an estimated edge and suggested stake does not remove the need to check
the actual price at placement.

## 7. Verification and troubleshooting

From the repository root:

```bash
backend/.venv/bin/python -m unittest discover -s backend/tests -v
```

From `frontend/`:

```bash
npm run build
```

- **No picks:** check all five connection statuses. A working reference feed alone
  is insufficient. Missing target data intentionally produces no target suggestions.
- **Import HTTP 503:** set the local import token and restart the backend.
- **Import HTTP 401:** sender and backend token must match.
- **Import HTTP 400:** check event mapping and timestamps; observations must be recent.
- **Import HTTP 422:** check the JSON types, allowed markets, line and URL host.
- **Review HTTP 409:** quote/reference changed or expired; reload and review again.
- **Homepage instead of betslip:** no accepted direct link was supplied. No deep-link
  format was invented. Ask the source for supported links.
- **Marathon absent:** its regional mapping is disabled by default; see section 1.
- **Provider errors:** confirm the key, coverage and quota with The Odds API.

## 8. What to provide for the next integration step

For each unconnected destination, obtain its current API/feed documentation,
access scope, a sanitized example response, event and market mapping information,
link format, and whether fees/commission apply. Store credentials privately in the
backend environment; share documentation and redacted responses, not passwords.

With those details, a concrete source adapter can be added to emit `TargetQuote`
records. Automatic prefilled betslips depend on the destination supporting them.
Any future bet-submission integration additionally needs documented quote checking,
explicit stake/currency confirmation, idempotency, rejection handling and an
accepted-bet receipt before the frontend may ever label a wager “placed”.


## Testing saved odds after a restart

Odds persist in SQLite across backend/frontend restarts. Normal loading excludes
target prices older than five minutes and references older than thirty minutes.
Click **Scan saved odds** to inspect expired saved prices without provider requests.
Expired cards show historical edge/stake calculations, an explicit testing label
and a disabled bookmaker link. Their original timestamps are not changed, and
the preparation endpoint continues to reject expired selections. Already-started
fixtures and selections failing the other screening rules remain excluded.
The page keeps this inspection mode for local polling until you fetch new odds
or reload the page. No bets are simulated or placed.
