#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
print 'Norsk Tipping: kontrollerer innlogging, valuta og saldo.'
.venv/bin/python -m app.account_sync sync norsk_tipping --inspect-errors
result=$?
read -r '?Trykk Enter for å lukke.'
exit "$result"
