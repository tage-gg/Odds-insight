"""Local read-only feed check. Print field summaries only, never HTTP data or credentials."""
import asyncio
from collections import Counter
from datetime import datetime, timezone, timedelta

from . import config  # Load backend/.env before checking the feed key.
from .providers import cloudbet as feed


async def check():
    stamp = datetime.now(timezone.utc)
    async with feed.client() as api:
        data = await feed.get(api, 'v2/odds/events', sport='soccer', markets=feed.MARKET, limit=1000,
                              **{'from': int(stamp.timestamp()), 'to': int((stamp+timedelta(days=3)).timestamp())})
    reasons = Counter()
    for event, league in feed.events(data):
        market = (event.get('markets') or {}).get(feed.MARKET) or {}
        rows = market.get('submarkets', {}).get('period=ft', {}).get('selections', [])
        selected = [r for r in rows if r.get('status') == 'SELECTION_ENABLED']
        if not selected:
            continue
        fields = [event.get('status'), (event.get('sport') or {}).get('key'),
                  str([r.get('outcome') for r in selected]), str([r.get('side') for r in selected])]
        for key in ('startTime','cutoffTime'):
            try:
                fields.append(key + (' future' if datetime.fromisoformat(event.get(key)) > stamp else ' past'))
            except (ValueError, TypeError):
                fields.append(key + ' missing/invalid')
        try:
            fields.append('quotes=' + str(len(feed.parse_event(event, stamp, league))))
        except KeyError as exc:
            fields.append('Missing ' + str(exc))
        except Exception as exc:
            fields.append(type(exc).__name__)
        reasons[tuple(fields)] += 1
    for reason, count in reasons.most_common(6):
        print(count, *reason, sep=' | ')
    if not reasons:
        print('Ingen åpne utfall.')


if __name__ == '__main__':
    try:
        asyncio.run(check())
    except feed.CloudbetError as exc:
        print(str(exc))
    except Exception as exc:
        print(type(exc).__name__)
