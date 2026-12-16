#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
if [[ ! -x .venv/bin/python ]]; then
    print 'Python-miljøet mangler. Kjør start-backend.command først.'
    read -r '?Trykk Enter for å lukke.'
    exit 1
fi
print 'BLACK: leser Funds og kontrollerer innlogging og EUR.'
.venv/bin/python -m app.account_sync sync betinasia --inspect-errors
result=$?
read -r '?Trykk Enter for å lukke.'
exit "$result"
