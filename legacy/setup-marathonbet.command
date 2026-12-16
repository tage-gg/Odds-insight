#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
if [[ ! -x .venv/bin/python ]]; then
    print 'Python-miljøet mangler. Kjør start-backend.command først.'
    read -r '?Trykk Enter for å lukke.'
    exit 1
fi
print 'Marathonbet: oppsett av lokal saldolesing'
print 'Logg inn i nettleservinduet som åpnes. Ikke del passord eller tofaktorkoder.'
print 'Når du ser saldoen: la vinduet stå åpent og gi beskjed i chatten.'
print 'Vent med å trykke Enter i oppsettet til vi har funnet riktige saldofelt.'
.venv/bin/python -m app.account_sync setup marathonbet
result=$?
if (( result != 0 )); then
    print 'Oppsettet ble ikke fullført. Behold feilmeldingen over for feilsøking.'
fi
read -r '?Trykk Enter for å lukke.'
exit "$result"
