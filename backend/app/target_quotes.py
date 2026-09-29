"""Validated target-price adapter contract and provider-feed implementation."""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .bookmakers import BOOKMAKERS, safe_link
from .database import database

TARGET_MAX_AGE = timedelta(minutes=5)


class TargetQuote(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    bookmaker_id: Literal['polymarket', 'betway', 'reddice', 'marathonbet', 'betinasia', 'coolbet', 'norsk_tipping']
    fixture_id: str = Field(min_length=1, max_length=200)
    home_team: str = Field(min_length=1, max_length=200)
    away_team: str = Field(min_length=1, max_length=200)
    kickoff: AwareDatetime
    market: Literal['h2h', 'totals']
    outcome: Literal['home', 'draw', 'away', 'over', 'under']
    line: float | None = None
    decimal_odds: float = Field(gt=1, le=1000)
    observed_at: AwareDatetime
    event_url: str | None = Field(default=None, max_length=2048)
    source_reference: str = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def validate_market(self):
        if self.market == 'h2h':
            if self.outcome not in ('home', 'draw', 'away') or self.line is not None:
                raise ValueError('Match result requires home/draw/away and no line')
        elif self.outcome not in ('over', 'under') or self.line is None or self.line < 0 or self.line % 1 != .5:
            raise ValueError('Totals require over/under and a non-negative half-goal line')
        if self.event_url is not None and not safe_link(self.bookmaker_id, self.event_url):
            raise ValueError('Link must use HTTPS on the selected bookmaker domain')
        return self

    @property
    def identity(self):
        key = f'{self.bookmaker_id}|{self.fixture_id}|{self.market}|{self.outcome}|{self.line}'
        return hashlib.sha256(key.encode()).hexdigest()


def store_quotes(quotes, *, connection=None, source='adapter', now=None):
    now = now or datetime.now(timezone.utc)
    if connection is None:
        with database() as current:
            return store_quotes(quotes, connection=current, source=source, now=now)
    for quote in quotes:
        if not (now - TARGET_MAX_AGE < quote.observed_at <= now) or quote.kickoff <= now:
            raise ValueError('Quote must be less than five minutes old and before kickoff')
        fixture = connection.execute('SELECT * FROM fixtures WHERE fixture_id = ?', (quote.fixture_id,)).fetchone()
        if (not fixture or fixture['home_team'] != quote.home_team or fixture['away_team'] != quote.away_team
                or datetime.fromisoformat(fixture['kickoff'].replace('Z', '+00:00')) != quote.kickoff):
            raise ValueError('Quote does not match the reference fixture teams and kickoff exactly')
        # An older adapter response must not replace a newer quote.
        existing = connection.execute('SELECT payload FROM target_quotes WHERE id = ?', (quote.identity,)).fetchone()
        if existing and TargetQuote.model_validate_json(existing['payload']).observed_at > quote.observed_at:
            continue
        connection.execute('INSERT OR REPLACE INTO target_quotes(id, fixture_id, bookmaker_id, source, payload) VALUES (?, ?, ?, ?, ?)',
                           (quote.identity, quote.fixture_id, quote.bookmaker_id, source, quote.model_dump_json()))
    return len(quotes)


def provider_quotes(events, now=None):
    now = now or datetime.now(timezone.utc)
    result = []
    for event in events:
        for book in event.get('bookmakers', []):
            book_id = next((key for key, config in BOOKMAKERS.items()
                            if config['provider_key'] and config['provider_key'] == book.get('key')), None)
            if not book_id:
                continue
            for market in book.get('markets', []):
                if market.get('key') not in ('h2h', 'totals'):
                    continue
                for outcome in market.get('outcomes', []):
                    name = outcome.get('name')
                    label = ({event.get('home_team'): 'home', event.get('away_team'): 'away', 'Draw': 'draw'}.get(name)
                             if market['key'] == 'h2h' else {'Over': 'over', 'Under': 'under'}.get(name))
                    if not label:
                        continue
                    # Links are optional. Never manufacture bookmaker event URLs.
                    link = next((valid for item in (outcome, market, book)
                                 if (valid := safe_link(book_id, item.get('link')))), None)
                    try:
                        quote = TargetQuote(
                            bookmaker_id=book_id, fixture_id=event['id'], home_team=event['home_team'],
                            away_team=event['away_team'], kickoff=event['commence_time'], market=market['key'],
                            outcome=label, line=outcome.get('point'), decimal_odds=outcome['price'],
                            observed_at=market.get('last_update') or book.get('last_update'),
                            event_url=link, source_reference='the-odds-api:' + book['key'],
                        )
                        if now - TARGET_MAX_AGE < quote.observed_at <= now and quote.kickoff > now:
                            result.append(quote)
                    except (ValueError, KeyError, TypeError):
                        continue
    return result


def revision(quote):
    # Any quote change invalidates an already displayed review ticket.
    return hashlib.sha256(quote.model_dump_json().encode()).hexdigest()[:24]
