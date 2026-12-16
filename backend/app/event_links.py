"""Verified provider navigation routes. Never construct wager submission links."""
import re
from urllib.parse import quote as encode_path

from .bookmakers import safe_link


def marathon_event_url(event):
    seo = event.get('seo', {})
    parts = [seo.get(key) for key in ('sportSlug', 'champSlug', 'matchSlug')]
    if not all(isinstance(p, str) and re.fullmatch(r'[a-z0-9-]+', p) for p in parts):
        return None
    return 'https://new.marathonbet.com/en/betting/event/' + '/'.join(parts)


def event_link(bookmaker_id, quote):
    """Also resolve stable IDs in already saved snapshots, without refreshing odds."""
    if quote.event_url:
        link = safe_link(bookmaker_id, quote.event_url)
        if link:
            return link
    link = None
    if bookmaker_id == 'betway':
        match = re.fullmatch(r'betway:([1-9][0-9]*)', quote.event_id)
        if match:
            link = 'https://betway.com/g/en/sports/event/' + match[1]
    elif bookmaker_id == 'norsk_tipping':
        match = re.fullmatch(r'nt:([0-9]+\.[0-9]+)', quote.event_id)
        if match:
            link = 'https://www.norsk-tipping.no/sport/oddsen?event=' + match[1]
    elif bookmaker_id == 'betinasia':
        # BLACK's own Share Event action uses this event-feed fragment.
        match = re.fullmatch(r'black:(.{1,200})', quote.event_id)
        if match and not any(ord(c) < 33 for c in match[1]):
            link = 'https://black.betinasia.com/sportsbook#event-feed=' + encode_path(match[1], safe='')
    elif bookmaker_id == 'polymarket':
        if quote.source_url.startswith('https://polymarket.com/event/'):
            link = quote.source_url
    return safe_link(bookmaker_id, link)
