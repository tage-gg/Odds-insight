#!/bin/zsh
set -e
umask 077
unset DEBUG PWDEBUG
cd "$(dirname "$0")"
# Keep bytecode in the local temporary folder, outside iCloud Desktop.
export PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/odds-insight-$UID/pycache"
if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import sys, fastapi, uvicorn, pydantic, httpx, dotenv, websockets, certifi, playwright; assert sys.version_info >= (3, 11) and int(websockets.__version__.split(".")[0]) >= 15'; then
    .venv/bin/python -m pip install -r backend/requirements.txt
fi
if [[ ! -f frontend/dist/index.html ]] || [[ -n "$(find frontend/src frontend/index.html frontend/package-lock.json -newer frontend/dist/index.html -print -quit)" ]]; then
    (cd frontend && { [[ -x node_modules/.bin/vite ]] || npm ci; } && npm run build)
fi
echo 'Åpne http://127.0.0.1:8000 – Ctrl+C stopper oddsinnhentingen.'
exec .venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log --loop asyncio --http h11 --ws none
