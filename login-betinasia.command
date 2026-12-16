#!/bin/zsh
set -e
cd "$(dirname "$0")"
umask 077
unset DEBUG PWDEBUG
export PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/odds-insight-$UID/pycache"
if [[ ! -x .venv/bin/python ]]; then
    print 'Kjør start-backend.command først.'
    exit 1
fi
if ! .venv/bin/python -c 'import playwright.async_api' 2>/dev/null; then
    .venv/bin/python -m pip install 'playwright>=1.55,<2'
fi
exec .venv/bin/python -m backend.app.black_login
