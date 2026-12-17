"""Allowed hosts for event links and account checks."""
from urllib.parse import urlsplit

HOSTS = {
    'polymarket': 'polymarket.com',
    'betway': 'betway.com',
    'reddice': 'reddice.com',
    'marathonbet': 'marathonbet.com',
    'betinasia': 'black.betinasia.com',
    'norsk_tipping': 'norsk-tipping.no',
}


def safe_link(bookmaker_id, value):
    """Accept only HTTPS links at the destination's exact host or subdomains."""
    if not isinstance(value, str) or any(ord(char) < 33 for char in value) or '\\' in value:
        return None
    try:
        parsed = urlsplit(value)
        host = HOSTS[bookmaker_id]
        if (parsed.scheme == 'https' and parsed.hostname
                and (parsed.hostname == host or parsed.hostname.endswith('.' + host))
                and not parsed.username and not parsed.password and parsed.port in (None, 443)):
            return value
    except (ValueError, KeyError):
        pass
    return None
