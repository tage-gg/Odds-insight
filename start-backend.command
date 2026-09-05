#!/bin/zsh
cd "$(dirname "$0")/backend" || exit 1
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --reload-exclude ".venv/*" --port 8000
