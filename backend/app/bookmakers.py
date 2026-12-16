"""Funded destinations; reference bookmakers never become placement targets."""
from urllib.parse import urlsplit

from .config import MARATHONBET_FEED_MATCHES_ACCOUNT

BOOKMAKERS = {
    'polymarket': {'name': 'Polymarket', 'url': 'https://polymarket.com/sports/soccer/games', 'host': 'polymarket.com', 'provider_key': None},
    'betway': {'name': 'Betway', 'url': 'https://betway.com/g/en/sports', 'host': 'betway.com', 'provider_key': None},
    'reddice': {'name': 'Reddice', 'url': 'https://reddice.com/', 'host': 'reddice.com', 'provider_key': None},
    'marathonbet': {'name': 'Marathonbet', 'url': 'https://new.marathonbet.com/en/betting', 'host': 'marathonbet.com', 'provider_key': 'marathonbet' if MARATHONBET_FEED_MATCHES_ACCOUNT else None},
    'betinasia': {'name': 'BetInAsia BLACK', 'url': 'https://black.betinasia.com/', 'host': 'black.betinasia.com', 'provider_key': None},
    'coolbet': {'name': 'Coolbet', 'url': 'https://coolbet.com/', 'host': 'coolbet.com', 'provider_key': 'coolbet'},
    'norsk_tipping': {'name': 'Norsk Tipping', 'url': 'https://www.norsk-tipping.no/sport/oddsen', 'host': 'norsk-tipping.no', 'provider_key': None},
}


def safe_link(bookmaker_id, value):
    """Accept only HTTPS links at the destination's exact host or subdomains."""
    if not isinstance(value, str) or any(ord(char) < 33 for char in value) or '\\' in value:
        return None
    try:
        parsed = urlsplit(value)
        host = BOOKMAKERS[bookmaker_id]['host']
        if (parsed.scheme == 'https' and parsed.hostname
                and (parsed.hostname == host or parsed.hostname.endswith('.' + host))
                and not parsed.username and not parsed.password and parsed.port in (None, 443)):
            return value
    except (ValueError, KeyError):
        pass
    return None


def reference_family(name):
    """Conservatively collapse regional labels from the same provider family."""
    normalized = ''.join(c for c in name.casefold() if c.isalnum())
    for family in ('pinnacle', 'polymarket', 'betway', 'coolbet', 'marathon', 'reddice', 'betinasia', 'norsktipping',
                   'unibet', 'betfair', 'williamhill', 'betvictor', 'leovegas', 'betsson', 'nordicbet'):
        if normalized.startswith(family):
            return family
    return normalized


def is_funded_bookmaker(name):
    return reference_family(name) in {'polymarket', 'betway', 'coolbet', 'marathon', 'reddice', 'betinasia', 'norsktipping'}
