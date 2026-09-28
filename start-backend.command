#!/bin/zsh
cd "$(dirname "$0")/backend" || exit 1
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt || exit 1
# Install the matching browser once; later starts reuse it automatically.
if ! python -c 'from pathlib import Path; from playwright.sync_api import sync_playwright; p = sync_playwright().start(); ready = Path(p.chromium.executable_path).exists(); p.stop(); raise SystemExit(0 if ready else 1)'; then
    python -m playwright install chromium || exit 1
fi
python -m uvicorn app.main:app --reload --reload-exclude ".venv/*" --port 8000
