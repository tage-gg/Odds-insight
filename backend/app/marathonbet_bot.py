"""Auditable Marathonbet planning and opt-in browser submission."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from threading import Lock
import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from typing import Literal

from .accounts import list_accounts
from .database import database
from .direct_markets import add_direct_fixtures
from .providers.reddice_mapping import map_quotes
from .providers.marathonbet import MarathonQuote
from .recommendations import get_recommendations
from .team_names import team_key
from .marathonbet_live import submit_single

router = APIRouter(prefix='/api/marathonbet-bot', tags=['Marathonbet bot'])
_scan_lock = Lock()


def settings():
    """The interval is zero to disable it; caps are in account currency."""
    interval = int(os.getenv('MARATHONBET_BOT_INTERVAL_SECONDS', '600'))
    maximum = {currency: Decimal(os.getenv(f'MARATHONBET_BOT_MAX_STAKE_{currency}', default))
               for currency, default in (('EUR', '10'), ('NOK', '100'))}
    minimum = {currency: Decimal(os.getenv(f'MARATHONBET_BOT_MIN_STAKE_{currency}', default))
               for currency, default in (('EUR', '0.10'), ('NOK', '2.16'))}
    if (interval < 0 or any(value <= 0 or not value.is_finite() for value in maximum.values())
            or any(value <= 0 or not value.is_finite() or value > maximum[currency]
                   for currency, value in minimum.items())):
        raise ValueError('Ugyldige Marathonbet-botinnstillinger.')
    return interval, maximum, minimum


def live_enabled():
    return (os.getenv('MARATHONBET_BOT_LIVE_ENABLED', 'false').lower() == 'true'
            and os.getenv('MARATHONBET_BOT_ONE_CLICK_DISABLED_CONFIRMED', 'false').lower() == 'true')


def full_kelly_stake(bankroll, edge, odds, maximum):
    bankroll, edge, odds, maximum = map(lambda x: Decimal(str(x)), (bankroll, edge, odds, maximum))
    if not all(value.is_finite() for value in (bankroll, edge, odds, maximum)) or bankroll <= 0 or edge <= 0 or odds <= 1 or maximum <= 0:
        return Decimal('0.00')
    fraction = min(Decimal('1'), edge / (odds - 1))
    return min(bankroll * fraction, maximum, bankroll).quantize(Decimal('0.01'), rounding=ROUND_DOWN)


def _latest_events(connection, limit=30):
    return [dict(row) for row in connection.execute(
        'SELECT * FROM marathonbet_bot_events ORDER BY id DESC LIMIT ?', (limit,))]


def _record_scan(now, result):
    with database() as connection:
        connection.execute('''INSERT INTO marathonbet_bot_state(id, last_scan_at, last_result)
            VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET
            last_scan_at=excluded.last_scan_at, last_result=excluded.last_result''',
            (now.isoformat(), result))


def status(now=None):
    now = now or datetime.now(timezone.utc)
    interval, maximum, minimum = settings()
    account = next(item for item in list_accounts(now) if item['id'] == 'marathonbet')
    with database() as connection:
        events = _latest_events(connection)
        scan = connection.execute('SELECT * FROM marathonbet_bot_state WHERE id=1').fetchone()
        unresolved = connection.execute("SELECT id FROM marathonbet_bot_events WHERE status IN ('unknown', 'attempting') ORDER BY id DESC LIMIT 1").fetchone()
    last = events[0] if events else None
    due = datetime.fromisoformat(last['created_at']) + timedelta(seconds=interval) if last and interval else None
    next_at = due.isoformat() if due and due > now and not unresolved else None
    currency = account['currency']
    ready = account['status'] == 'fresh' and account['checks_passed'] and currency in maximum
    if live_enabled() and unresolved:
        reason = (f'Innsendingforsøk #{unresolved["id"]} er uavklart. '
                  'Nye live-forsøk er sperret til spillhistorikken er kontrollert.')
    elif account['status'] == 'not_connected':
        reason = 'Ingen Marathonbet-saldo er lagret.'
    elif account['status'] == 'error':
        reason = 'Siste saldosynkronisering feilet. Kontroller kontotilkoblingen.'
    elif account['status'] == 'stale':
        reason = 'Marathonbet-saldoen er lagret, men eldre enn fem minutter.'
    elif not account['checks_passed']:
        reason = 'Marathonbet-saldoen er lagret, men ikke automatisk verifisert.'
    elif currency not in maximum:
        reason = f'Marathonbet-saldoen er i {currency}; innsatsgrense mangler for denne valutaen.'
    else:
        reason = (f'Verifisert saldo: {account["amount"]} {currency}. '
                  + ('Live innsending er aktiv.' if live_enabled() else 'Ekte ordreinnsending er ikke aktivert.'))
    last_result = scan['last_result'] if scan else 'Har ikke skannet ennå.'
    if ready and account.get('observed_at') and (not scan or datetime.fromisoformat(account['observed_at']) > datetime.fromisoformat(scan['last_scan_at'])):
        last_result = 'Ny saldo er lagret; venter på neste skann.'
    return {'mode': 'live' if live_enabled() else 'planning_only',
            'submission_enabled': live_enabled(), 'account_ready': ready,
            'needs_reconciliation': bool(unresolved),
            'reason': reason, 'kelly_fraction': 1, 'interval_seconds': interval,
            'currency': currency, 'max_stake_amount': str(maximum[currency]) if currency in maximum else None,
            'min_stake_amount': str(minimum[currency]) if currency in minimum else None,
            'next_plan_at': next_at,
            'last_scan_at': scan['last_scan_at'] if scan else None,
            'last_result': last_result,
            'events': events}


def scan_once(now=None, *, cancel_event=None):
    now = now or datetime.now(timezone.utc)
    if not _scan_lock.acquire(blocking=False):
        return status(now)
    try:
        interval, maximum, minimum = settings()
        account = next(item for item in list_accounts(now) if item['id'] == 'marathonbet')
        if live_enabled():
            with database() as connection:
                unresolved = connection.execute("SELECT id FROM marathonbet_bot_events WHERE status IN ('unknown', 'attempting') ORDER BY id DESC LIMIT 1").fetchone()
            if unresolved:
                _record_scan(now, f'Nye live-forsøk er sperret: innsendingforsøk #{unresolved["id"]} er uavklart.')
                return status(now)
        if account['status'] != 'fresh' or not account['checks_passed'] or account['currency'] not in maximum:
            _record_scan(now, 'Venter på fersk, automatisk verifisert Marathonbet-saldo i en støttet valuta.')
            return status(now)
        bankroll = Decimal(account['amount'])
        currency = account['currency']
        feed = get_recommendations(now)
        with database() as connection:
            fixtures = {row['fixture_id']: dict(row) for row in connection.execute('SELECT * FROM fixtures')}
            raw = connection.execute('SELECT payload FROM marathonbet_quotes').fetchall()
            last = connection.execute('SELECT created_at FROM marathonbet_bot_events ORDER BY id DESC LIMIT 1').fetchone()
            prior_events = [dict(row) for row in connection.execute(
                'SELECT id, fixture_id, event_id, selection FROM marathonbet_bot_events')]
        # Recommendations also contain synthetic IDs for matches without a saved
        # reference fixture. Rebuild those same identities from the public quotes.
        add_direct_fixtures(fixtures, raw, lambda value: datetime.fromisoformat(value.replace('Z', '+00:00')))
        if interval and last and now < datetime.fromisoformat(last['created_at']) + timedelta(seconds=interval):
            _record_scan(now, 'Venter på tidsgrensen mellom planene.')
            return status(now)
        mapped = map_quotes(raw, fixtures, bookmaker_id='marathonbet', source_reference='marathonbet:public-api')
        prices = {(q.fixture_id, q.outcome, q.observed_at.isoformat()): q.decimal_odds
                  for q in mapped if q.market == 'h2h'}
        provider_events = {}
        for row in raw:
            try:
                quote = MarathonQuote.model_validate_json(row['payload'])
                if quote.market != '1X2':
                    continue
                outcome = ('home' if quote.selection == quote.home_team else
                           'away' if quote.selection == quote.away_team else
                           'draw' if quote.selection == 'Uavgjort' else None)
                key = (team_key(quote.home_team), team_key(quote.away_team),
                       quote.kickoff, outcome, quote.observed_at)
                provider_events.setdefault(key, set()).add(quote.event_id)
            except (ValueError, KeyError, TypeError):
                continue

        def provider_id(home, away, kickoff, outcome, observed_at):
            key = (team_key(home), team_key(away), datetime.fromisoformat(kickoff),
                   outcome, datetime.fromisoformat(observed_at))
            matches = provider_events.get(key, set())
            return next(iter(matches)) if len(matches) == 1 else None

        # Upgrade earlier plans before checking a new recommendation. The provider's
        # event ID remains stable if our reference fixture ID changes later.
        for event in prior_events:
            if event['event_id'] or event['fixture_id'] not in fixtures:
                continue
            fixture = fixtures[event['fixture_id']]
            outcome = ('home' if event['selection'] == f'{fixture["home_team"]} to win' else
                       'away' if event['selection'] == f'{fixture["away_team"]} to win' else
                       'draw' if event['selection'] == 'Draw' else None)
            matching_ids = set()
            for key, ids in provider_events.items():
                if (key[:4] == (team_key(fixture['home_team']), team_key(fixture['away_team']),
                                 datetime.fromisoformat(fixture['kickoff']), outcome)):
                    matching_ids.update(ids)
            if len(matching_ids) == 1:
                event_id = next(iter(matching_ids))
                with database() as connection:
                    connection.execute('UPDATE OR IGNORE marathonbet_bot_events SET event_id=? WHERE id=?',
                                       (event_id, event['id']))
                event['event_id'] = event_id
        existing = {row['fixture_id'] for row in prior_events}
        existing_provider = {row['event_id'] for row in prior_events if row['event_id']}
        planned = False
        for pick in feed.recommendations:
            if cancel_event is not None and cancel_event.is_set():
                _record_scan(now, 'Overvåkingen ble stoppet før neste innsending.')
                return status(now)
            if (pick.bookmaker_id != 'marathonbet' or pick.market != 'Match result · 90 minutes'
                    or pick.quote_source != 'marathonbet:public-api'):
                continue
            if pick.fixture_id in existing or datetime.fromisoformat(pick.expires_at) <= now:
                continue
            outcome = 'home' if pick.selection == f'{pick.home_team} to win' else 'away' if pick.selection == f'{pick.away_team} to win' else 'draw' if pick.selection == 'Draw' else None
            odds = prices.get((pick.fixture_id, outcome, pick.quote_observed_at))
            event_id = provider_id(pick.home_team, pick.away_team, pick.kickoff, outcome, pick.quote_observed_at)
            if odds is None or event_id is None or event_id in existing_provider:
                continue
            stake = full_kelly_stake(bankroll, pick.edge, odds, maximum[currency])
            # Never round a sub-minimum Kelly amount up to the bookmaker minimum.
            if stake < minimum[currency]:
                continue
            with database() as connection:
                connection.execute('BEGIN IMMEDIATE')
                current = connection.execute('SELECT created_at FROM marathonbet_bot_events ORDER BY id DESC LIMIT 1').fetchone()
                if interval and current and now < datetime.fromisoformat(current['created_at']) + timedelta(seconds=interval):
                    inserted = 0
                else:
                    inserted = connection.execute('''INSERT OR IGNORE INTO marathonbet_bot_events
                        (created_at, recommendation_id, fixture_id, event_id, selection, decimal_odds,
                         edge, bankroll_amount, stake_amount, currency, status, detail)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        (now.isoformat(), pick.id, pick.fixture_id, event_id, pick.selection, odds,
                         pick.edge, str(bankroll), str(stake), currency, 'planned',
                         'Full Kelly beregnet. Innsending avhenger av aktiv driftsmodus.')).rowcount
            planned = bool(inserted)
            if planned and live_enabled():
                with database() as connection:
                    connection.execute("UPDATE marathonbet_bot_events SET status='attempting', detail=? WHERE fixture_id=?",
                                       ('Åpner Marathonbet-kupongen for ett innsendingforsøk.', pick.fixture_id))
                try:
                    result = submit_single(
                        event_url=pick.bookmaker_url, home=pick.home_team,
                        away=pick.away_team, selection=pick.selection,
                        expected_odds=Decimal(str(odds)), stake=stake, currency=currency,
                        cancel_event=cancel_event)
                    state, detail = result.status, result.detail
                except Exception:
                    # A browser failure around the final click has an uncertain result.
                    # Never retry this provider event without checking bet history.
                    state, detail = 'unknown', 'Nettleserflyten feilet eller ga uklart svar. Sjekk spillhistorikken manuelt; ingen automatisk ny innsending.'
                with database() as connection:
                    connection.execute('UPDATE marathonbet_bot_events SET status=?, detail=? WHERE fixture_id=?',
                                       (state, detail, pick.fixture_id))
            break
        _record_scan(now, ('Ett innsendingforsøk er fullført eller krever avklaring.' if live_enabled() else
                           'Ny innsatsplan beregnet; ingen ekte ordre sendt.') if planned else
                     f'Ingen ny kvalifisert Marathonbet-kamp med innsats på minst {minimum[currency]} {currency}.')
        return status(now)
    finally:
        _scan_lock.release()


def _local_only(request):
    if not request.client or request.client.host not in {'127.0.0.1', '::1', 'testclient'}:
        raise HTTPException(403, 'Botstatus er kun tilgjengelig lokalt.')


class Reconciliation(BaseModel):
    result: Literal['placed', 'not_placed']


@router.post('/events/{event_id}/reconcile')
def reconcile_event(request: Request, event_id: int, report: Reconciliation):
    _local_only(request)
    status_value, detail = (
        ('reconciled_placed', 'Brukeren bekreftet at spillet finnes i Marathonbets spillhistorikk.')
        if report.result == 'placed' else
        ('reconciled_not_placed', 'Brukeren bekreftet at spillet ikke finnes i Marathonbets spillhistorikk. Ingen automatisk nytt forsøk på denne kampen.'))
    with database() as connection:
        updated = connection.execute('''UPDATE marathonbet_bot_events SET status=?,
            detail=COALESCE(detail || ' ', '') || ?
            WHERE id=? AND status IN ('unknown', 'attempting')''',
            (status_value, detail, event_id)).rowcount
    if not updated:
        raise HTTPException(409, 'Forsøket finnes ikke eller er allerede avklart.')
    return status()


@router.get('')
def bot_status(request: Request):
    _local_only(request)
    return status()


@router.post('/scan')
def bot_scan(request: Request):
    _local_only(request)
    return scan_once()
