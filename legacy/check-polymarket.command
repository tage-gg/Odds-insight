#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
print 'Polymarket: kontrollerer innlogging, valuta og tilgjengelig saldo.'
.venv/bin/python -m app.account_sync sync polymarket --inspect-errors
result=$?
read -r '?Trykk Enter for å lukke.'
exit "$result"
