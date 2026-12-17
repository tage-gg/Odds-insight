"""Store raw RedDice prices for the shared bookmaker analysis."""
import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from .database import database
from .providers.reddice import URL, ReddiceQuote, fetch_quotes, normalize_cards

router = APIRouter(prefix='/api/reddice', tags=['RedDice'])
refresh_lock = asyncio.Lock()


def utcnow():
    return datetime.now(timezone.utc)


def is_fresh(quote, now):
    return now - timedelta(minutes=5) < quote.observed_at <= now and quote.kickoff > now


class Snapshot(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_url: str
    observed_at: AwareDatetime
    cards: list[dict] = Field(min_length=1, max_length=500)


@router.post('/import-snapshot')
def import_snapshot(snapshot: Snapshot):
    now = utcnow()
    if refresh_lock.locked():
        raise HTTPException(409, 'En RedDice-henting kjører allerede.')
    if snapshot.source_url != URL or not now - timedelta(minutes=5) < snapshot.observed_at <= now:
        raise HTTPException(400, 'Uttrekket må være fra RedDice og under fem minutter gammelt.')
    quotes, skipped = normalize_cards(snapshot.cards, now=snapshot.observed_at)
    quotes = [quote for quote in quotes if quote.kickoff > now]
    if not quotes:
        raise HTTPException(400, 'Ingen gyldige kommende fotballodds i uttrekket.')
    with database() as connection:
        latest = connection.execute('SELECT payload FROM reddice_quotes LIMIT 1').fetchone()
        if latest and ReddiceQuote.model_validate_json(latest['payload']).observed_at > snapshot.observed_at:
            raise HTTPException(409, 'Uttrekket er eldre enn lagrede odds.')
        connection.execute('DELETE FROM reddice_quotes')
        connection.executemany('INSERT INTO reddice_quotes VALUES (?, ?)', [(q.id, q.model_dump_json()) for q in quotes])
        connection.execute('INSERT INTO reddice_sync(id, last_success, skipped) VALUES (1, ?, ?) '
                           'ON CONFLICT(id) DO UPDATE SET last_success=excluded.last_success, skipped=excluded.skipped, error=NULL',
                           (now.isoformat(), skipped))
    return odds()


@router.get('/odds')
def odds():
    now = utcnow()
    with database() as connection:
        quotes = [ReddiceQuote.model_validate_json(row['payload'])
                  for row in connection.execute('SELECT payload FROM reddice_quotes')]
        status = connection.execute('SELECT * FROM reddice_sync WHERE id = 1').fetchone()
    return {'quotes': [dict(q.model_dump(mode='json'), stale=not is_fresh(q, now))
                       for q in sorted(quotes, key=lambda q: (q.kickoff, q.event_id, q.market, q.selection))],
            'status': dict(status) if status else None,
            'coverage': 'Automatisk: tilgjengelige fotballigaer, fulltid 1X2 · manuell import: også over/under',
            'checked_at': now.isoformat()}


@router.post('/refresh')
async def refresh():
    if refresh_lock.locked():
        raise HTTPException(409, 'En RedDice-henting kjører allerede.')
    async with refresh_lock:
        now = utcnow()
        with database() as connection:
            status = connection.execute('SELECT * FROM reddice_sync WHERE id = 1').fetchone()
            if status and status['last_attempt'] and now - datetime.fromisoformat(status['last_attempt']) < timedelta(seconds=60):
                raise HTTPException(429, 'Vent minst ett minutt mellom RedDice-hentinger.')
            connection.execute('INSERT INTO reddice_sync(id, last_attempt) VALUES (1, ?) '
                               'ON CONFLICT(id) DO UPDATE SET last_attempt=excluded.last_attempt', (now.isoformat(),))
        try:
            quotes, skipped = await fetch_quotes()
            with database() as connection:
                # Replace the overview atomically: removed/suspended prices disappear.
                connection.execute('DELETE FROM reddice_quotes')
                connection.executemany('INSERT INTO reddice_quotes(id, payload) VALUES (?, ?)',
                                       [(q.id, q.model_dump_json()) for q in quotes])
                connection.execute('UPDATE reddice_sync SET last_success=?, error=NULL, skipped=? WHERE id=1',
                                   (utcnow().isoformat(), skipped))
        except RuntimeError as error:
            with database() as connection:
                connection.execute('UPDATE reddice_sync SET error=? WHERE id=1', (str(error),))
            raise HTTPException(502, str(error)) from error
    return odds()


class Note(BaseModel):
    model_config = ConfigDict(extra='forbid')
    note: str = Field(min_length=1, max_length=4000)

    @field_validator('note')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('Skriv din egen anbefaling før du lagrer.')
        return value.strip()


class NewNote(Note):
    quote_id: str = Field(min_length=1, max_length=100)
    quote_observed_at: AwareDatetime | None = None


def saved_note(row):
    return dict(id=row['id'], quote=ReddiceQuote.model_validate_json(row['quote_snapshot']).model_dump(mode='json'),
                note=row['note'], created_at=row['created_at'], updated_at=row['updated_at'])


@router.get('/recommendations')
def notes():
    with database() as connection:
        return [saved_note(row) for row in connection.execute('SELECT * FROM manual_recommendations ORDER BY created_at DESC')]


@router.post('/recommendations', status_code=201)
def create_note(request: NewNote):
    with database() as connection:
        row = connection.execute('SELECT payload FROM reddice_quotes WHERE id=?', (request.quote_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Oddsen finnes ikke lenger. Hent oversikten på nytt.')
        quote = ReddiceQuote.model_validate_json(row['payload'])
        if request.quote_observed_at is not None and quote.observed_at != request.quote_observed_at:
            raise HTTPException(409, 'Oddsen er oppdatert. Velg den på nytt før du lagrer.')
        if not is_fresh(quote, utcnow()):
            raise HTTPException(409, 'Oddsen er utløpt. Hent ferske odds før du legger til en anbefaling.')
        note_id, timestamp = uuid4().hex, utcnow().isoformat()
        connection.execute('INSERT INTO manual_recommendations VALUES (?, ?, ?, ?, ?)',
                           (note_id, quote.model_dump_json(), request.note, timestamp, timestamp))
        return saved_note(connection.execute('SELECT * FROM manual_recommendations WHERE id=?', (note_id,)).fetchone())


@router.put('/recommendations/{note_id}')
def update_note(note_id: str, request: Note):
    with database() as connection:
        if connection.execute('UPDATE manual_recommendations SET note=?, updated_at=? WHERE id=?',
                              (request.note, utcnow().isoformat(), note_id)).rowcount != 1:
            raise HTTPException(404, 'Fant ikke anbefalingen.')
        return saved_note(connection.execute('SELECT * FROM manual_recommendations WHERE id=?', (note_id,)).fetchone())


@router.delete('/recommendations/{note_id}', status_code=204)
def delete_note(note_id: str):
    with database() as connection:
        if connection.execute('DELETE FROM manual_recommendations WHERE id=?', (note_id,)).rowcount != 1:
            raise HTTPException(404, 'Fant ikke anbefalingen.')
