#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
print 'Reddice: kontrollerer innlogging, valuta og saldo.'
.venv/bin/python -m app.account_sync sync reddice --inspect-errors
result=$?
read -r '?Trykk Enter for å lukke.'
exit "$result"
