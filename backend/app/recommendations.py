"""Compare funded-bookmaker quotes with a separate reference consensus."""
import hashlib
from datetime import datetime, timedelta, timezone
from math import floor, isfinite

from .analysis import analyse_fixture
from .bookmakers import BOOKMAKERS, is_funded_bookmaker, reference_family
from .database import database
from .models import Recommendation, RecommendationFeed
from .target_quotes import TargetQuote, TARGET_MAX_AGE, revision
from .providers.reddice_mapping import map_quotes
from .providers.betinasia import session_token

MINIMUM_EDGE = 0.03
MAXIMUM_EDGE = 0.20  # Quarantine extreme discrepancies pending manual investigation.
MINIMUM_BOOKMAKERS = 3
MAX_FETCH_AGE = timedelta(minutes=30)
REFERENCE_BANKROLL_EUR = 10.0
MINIMUM_STAKE_EUR = 0.10


def suggested_stake(edge, decimal_odds):
    fraction = min(1.0, max(0.0, edge / (decimal_odds - 1)))
    # Full Kelly, rounded down. Do not raise a sub-minimum stake to €0.10.
    stake = floor(REFERENCE_BANKROLL_EUR * fraction * 100 + 1e-9) / 100
    return stake if stake >= MINIMUM_STAKE_EUR else 0.0



def parse_time(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (AttributeError, TypeError, ValueError):
        return None


def get_recommendations(now=None, *, include_expired=False):
    now = now or datetime.now(timezone.utc)
    with database() as connection:
        connection.execute('BEGIN')
        fixtures = {row['fixture_id']: dict(row) for row in connection.execute('SELECT * FROM fixtures')}
        all_rows = connection.execute("SELECT * FROM odds WHERE source = 'live'").fetchall()
        saved_quotes = connection.execute('SELECT payload FROM target_quotes').fetchall()
        reddice_rows = connection.execute('SELECT payload FROM reddice_quotes').fetchall()
        reddice_status = connection.execute('SELECT * FROM reddice_sync WHERE id = 1').fetchone()

        marathon_rows = connection.execute('SELECT payload FROM marathonbet_quotes').fetchall()
        marathon_status = connection.execute('SELECT * FROM marathonbet_sync WHERE id = 1').fetchone()

        black_rows = connection.execute('SELECT payload FROM betinasia_quotes').fetchall()
        black_status = connection.execute('SELECT * FROM betinasia_sync WHERE id = 1').fetchone()

        nt_rows = connection.execute('SELECT payload FROM norsk_tipping_quotes').fetchall()
        nt_status = connection.execute('SELECT * FROM norsk_tipping_sync WHERE id = 1').fetchone()

    mapped_nt = map_quotes(nt_rows, fixtures, bookmaker_id='norsk_tipping', source_reference='norsk_tipping:public-api')
    mapped_black = map_quotes(black_rows, fixtures, bookmaker_id='betinasia', source_reference='betinasia:cpricefeed')
    mapped_marathon = map_quotes(marathon_rows, fixtures, bookmaker_id='marathonbet', source_reference='marathonbet:public-api')
    mapped_reddice = map_quotes(reddice_rows, fixtures)
    # Re-match on every local scan so reference refreshes cannot leave stale mappings.
    candidates = {}
    for saved in [*saved_quotes, *({'payload': q.model_dump_json()} for q in [*mapped_reddice, *mapped_marathon, *mapped_black, *mapped_nt])]:
        try:
            quote = TargetQuote.model_validate_json(saved['payload'])
        except ValueError:
            continue
        old = candidates.get(quote.identity)
        if old is None or quote.observed_at > old.observed_at:
            candidates[quote.identity] = quote

    reference_rows = {}
    latest = None
    for row in all_rows:
        fetched, updated = parse_time(row['captured_at']), parse_time(row['quote_updated_at'])
        if fetched and fetched <= now:
            latest = max(latest, fetched) if latest else fetched
        if (fetched is None or updated is None or fetched > now or updated > now
                or (not include_expired and (now - fetched >= MAX_FETCH_AGE or now - updated >= MAX_FETCH_AGE))
                or is_funded_bookmaker(row['bookmaker'])):
            continue
        family = reference_family(row['bookmaker'])
        # Regional copies of a bookmaker do not count as separate references.
        group = reference_rows.setdefault(row['fixture_id'], {})
        old = group.get(family)
        if old is None or updated > parse_time(old['quote_updated_at']):
            group[family] = dict(row)

    quotes = []
    for quote in candidates.values():
        fixture = fixtures.get(quote.fixture_id)
        if (not fixture or fixture['home_team'] != quote.home_team or fixture['away_team'] != quote.away_team
                or parse_time(fixture['kickoff']) != quote.kickoff or quote.kickoff <= now
                or quote.observed_at > now
                or (not include_expired and now - quote.observed_at >= TARGET_MAX_AGE)):
            continue
        quotes.append(quote)

    ranked = []
    checked = {key for key, rows in reference_rows.items() if len(rows) >= MINIMUM_BOOKMAKERS
               and key in fixtures and (parse_time(fixtures[key]['kickoff']) or now) > now}
    for quote in quotes:
        rows = list(reference_rows.get(quote.fixture_id, {}).values())
        if quote.market == 'totals':
            rows = [row for row in rows if row['total_line'] == quote.line
                    and row['over_odds'] and row['under_odds']]
        if len(rows) < MINIMUM_BOOKMAKERS:
            continue
        analysis = analyse_fixture(fixtures[quote.fixture_id], rows)
        outcomes = analysis.outcomes if quote.market == 'h2h' else analysis.totals
        if any(item.anomaly for item in outcomes):
            continue
        outcome = next((item for item in outcomes if item.outcome == quote.outcome), None)
        if outcome is None:
            continue
        edge = outcome.consensus_probability * quote.decimal_odds - 1
        if not isfinite(edge) or not MINIMUM_EDGE <= edge <= MAXIMUM_EDGE:
            continue
        stake = suggested_stake(edge, quote.decimal_odds)
        if stake <= MINIMUM_STAKE_EUR:
            continue
        config = BOOKMAKERS[quote.bookmaker_id]
        selection = ({'home': f'{quote.home_team} to win', 'away': f'{quote.away_team} to win', 'draw': 'Draw'}[quote.outcome]
                     if quote.market == 'h2h' else f'{quote.outcome.title()} {quote.line:g} goals')
        fetched = min(parse_time(row['captured_at']) for row in rows)
        updated = min(parse_time(row['quote_updated_at']) for row in rows)
        # Bind the ticket to both target quote and reference calculation.
        identity = hashlib.sha256(f'{revision(quote)}:{outcome.consensus_probability:.12f}:{updated.isoformat()}:full-kelly:{REFERENCE_BANKROLL_EUR}:{MINIMUM_STAKE_EUR}'.encode()).hexdigest()
        ranked.append((edge, Recommendation(
            id=identity, fixture_id=quote.fixture_id, league=analysis.league,
            kickoff=quote.kickoff.isoformat(), home_team=quote.home_team, away_team=quote.away_team,
            market='Match result · 90 minutes' if quote.market == 'h2h' else 'Total goals · 90 minutes',
            selection=selection, bookmaker=config['name'], bookmaker_id=quote.bookmaker_id, edge=edge,
            suggested_stake_eur=stake,
            reference_bankroll_eur=REFERENCE_BANKROLL_EUR,
            bookmaker_url=quote.event_url or config['url'], link_type='provider_link' if quote.event_url else 'homepage',
            quote_source=quote.source_reference, quote_observed_at=quote.observed_at.isoformat(),
            fetched_at=fetched.isoformat(),
            expires_at=min(quote.kickoff, quote.observed_at + TARGET_MAX_AGE,
                           fetched + MAX_FETCH_AGE, updated + MAX_FETCH_AGE).isoformat(),
        )))
    ranked.sort(key=lambda item: (-item[0], item[1].kickoff, item[1].id))
    selected = [pick for _, pick in ranked]
    statuses = []
    for key, config in BOOKMAKERS.items():
        saved_count = sum(quote.bookmaker_id == key for quote in quotes)
        count = sum(quote.bookmaker_id == key and now - quote.observed_at < TARGET_MAX_AGE for quote in quotes)
        statuses.append({'id': key, 'name': config['name'], 'url': config['url'],
                         'fresh_quotes': count, 'saved_quotes': saved_count, 'feed_available': bool(config['provider_key']),
                         'status': 'Prices available' if count else 'Saved prices expired' if saved_count else 'Awaiting provider prices' if config['provider_key'] else 'Adapter required'})
        if key == 'reddice':
            statuses[-1]['feed_available'] = True
            statuses[-1]['status'] = ('Prices available' if count else
                'Saved prices expired' if saved_count else
                'Stored odds need matching reference fixtures' if reddice_rows else 'Awaiting RedDice prices')
            if reddice_status and reddice_status['error']:
                statuses[-1]['status'] += ' · Last RedDice fetch failed'
        if key == 'marathonbet':
            statuses[-1]['feed_available'] = True
            statuses[-1]['status'] = ('Prices available' if count else
                'Saved prices expired' if saved_count else
                'Stored odds need matching reference fixtures' if marathon_rows else 'Awaiting Marathonbet prices')
            if marathon_status and marathon_status['error']:
                statuses[-1]['status'] += ' · Last Marathonbet fetch failed'
        if key == 'betinasia':
            statuses[-1]['feed_available'] = bool(session_token())
            statuses[-1]['status'] = ('Prices available' if count else
                'Stored odds need matching reference fixtures' if black_rows else
                ('Awaiting fresh BLACK prices' if black_status and black_status['last_success'] else
                 'BLACK session configured · awaiting first fetch') if session_token() else
                'Set BETINASIA_SESSION_TOKEN locally')
            if black_status and black_status['error']:
                statuses[-1]['status'] += ' · Last BLACK fetch failed'
        if key == 'norsk_tipping':
            statuses[-1]['feed_available'] = True
            statuses[-1]['status'] = ('Prices available' if count else
                'Saved prices expired' if saved_count else
                'Stored odds need matching reference fixtures' if nt_rows else 'Awaiting Norsk Tipping prices')
            if nt_status and nt_status['error']:
                statuses[-1]['status'] += ' · Last Norsk Tipping fetch failed'
    return RecommendationFeed(
        checked_at=now.isoformat(), last_fetched_at=latest.isoformat() if latest else None,
        fixtures_checked=len(checked), needs_refresh=not bool(checked), recommendations=selected, bookmakers=statuses,
        includes_expired=include_expired, saved_fixtures=len(fixtures),
    )
