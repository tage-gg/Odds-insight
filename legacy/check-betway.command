#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
print 'Betway: kontrollerer innlogging, valuta og saldo.'
.venv/bin/python -m app.account_sync sync betway --inspect-errors
result=$?
read -r '?Trykk Enter for å lukke.'
exit "$result"
