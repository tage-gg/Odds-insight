"""Run from backend: python -m app.import_target_quotes /path/to/quotes.json."""
import argparse
import json
import os
from pathlib import Path

import httpx

from . import config  # Loads the local backend .env without exposing its values.
from .target_quotes import TargetQuote


def main():
    parser = argparse.ArgumentParser(description='Send authorised target prices to the local bot')
    parser.add_argument('file', type=Path)
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    try:
        payload = json.loads(args.file.read_text())
        quotes = [TargetQuote.model_validate(item) for item in payload['quotes']]
        if not 1 <= len(quotes) <= 500:
            raise ValueError('Provide between 1 and 500 quotes')
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(1, 'Invalid quote file. Check the contract in BETTING_SETUP.mp.\n')
    if args.validate_only:
        print(f'Validated {len(quotes)} quote records. Server checks fixture matching and freshness on import.')
        return
    token = os.getenv('TARGET_QUOTES_IMPORT_TOKEN', '')
    if not token:
        parser.exit(1, 'Set TARGET_QUOTES_IMPORT_TOKEN in backend/.env first.\n')
    try:
        response = httpx.post('http://127.0.0.1:8000/api/import/target-quotes',
                              headers={'X-Import-Token': token},
                              json={'quotes': [quote.model_dump(mode='json') for quote in quotes]}, timeout=15)
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        parser.exit(1, f'Import rejected (HTTP {error.response.status_code}). Check token, fixture mapping and quote freshness.\n')
    except httpx.RequestError:
        parser.exit(1, 'Local backend unavailable. Start it on port 8000.\n')
    print(f"Imported {response.json()['imported']} quote records. No bets placed.")


if __name__ == '__main__':
    main()
