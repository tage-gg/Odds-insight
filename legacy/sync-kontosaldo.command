#!/bin/zsh
cd "$(dirname "$0")/../backend" || exit 1
if [[ ! -x .venv/bin/python ]]; then
    print 'Python-miljøet mangler. Kjør start-backend.command først.'
    read -r '?Trykk Enter for å lukke.'
    exit 1
fi

accounts=()
for account in marathonbet betinasia reddice polymarket betway norsk_tipping coolbet pinnacle betfair; do
    if [[ -f "data/accounts/$account/config.json" ]]; then
        accounts+=("$account")
    fi
done
if (( ${#accounts[@]} == 0 )); then
    print 'Ingen kontoer er konfigurert ennå. Se ACCOUNT_BALANCES_SETUP.md.'
    read -r '?Trykk Enter for å lukke.'
    exit 1
fi

print "Oppdaterer konfigurerte kontoer: ${(j:, :)accounts}."
print 'Neste kontroll kjøres hvert 5. minutt. La vinduet stå åpent; Ctrl+C stopper.'
print 'Stopp eldre synkroniseringsvinduer før du starter denne filen.'
print 'Start filen på nytt når en ny konto er konfigurert.'
if (( ${#accounts[@]} == 1 )); then
    .venv/bin/python -m app.account_sync sync "$accounts[1]" --watch
else
    .venv/bin/python -m app.account_sync sync "$accounts[1]" --additional "${accounts[@]:1}" --watch
fi
result=$?
read -r '?Trykk Enter for å lukke.'
exit "$result"
