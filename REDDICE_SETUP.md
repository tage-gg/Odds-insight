# RedDice-odds i samme anbefalingsliste som Coolbet

Denne veiledningen gjelder appen i `/Users/tagepedersen/Desktop/odds-insight`.

Integrasjonen er allerede koblet til den eksisterende analysen. Når appen har gyldige RedDice-odds og referanseodds for samme kamp, vurderer den RedDice med de samme filtrene som Coolbet. Resultatene vises i de vanlige kortene med RedDice som bookmaker. Du trenger ikke lage en ny UI eller skrive anbefalingene manuelt.

**Status 29. september 2026:** Direkte API-henting bruker Altenars `GetEvents` med `sportId=66` og `timePeriod=0`, uten liga- eller datofilter, cookies, tokens eller nettleser. Dette erstatter `GetTopEvents`, som bare ga 24 priser fra åtte toppkamper. Live-test av den brede oversikten ga 2 964 gyldige fulltid 1X2-priser fra 988 kamper i 140 ligaer/turneringer. Antallet varierer med tilbudet; livekamper, ugyldige/suspenderte markeder og andre markedstyper utelates. API-et kan endres; dette er ikke en dokumentert eller garantert komplett feed. Uventet paginering avvises for å unngå å lagre bare en del av oversikten. Manuell eksport/import nedenfor er fortsatt tilgjengelig.

## 1. Start hele appen fra bunnen

Bruk **to terminalvinduer**: ett til backend og ett til frontend. Kommandoene nedenfor bruker `backend/.venv`, samme miljø som prosjektets `start-backend.command`.

Den tidligere veiledningen startet backend fra prosjektmappen med `backend.app.main:app`. Det fungerer også, men når du står i `backend`, skal modulnavnet være **`app.main:app`**. Ikke bland de to variantene. Fremgangsmåten nedenfor bruker konsekvent `cd backend`.

### Første oppsett: backend (terminal 1)

Du må ha Python 3 og Node.js/npm installert. Kjør kommandoene én linje om gangen og stopp hvis en kommando feiler:

```sh
cd /Users/tagepedersen/Desktop/odds-insight/backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Hvis `backend/.venv` allerede finnes og fungerer, hopp over `python3 -m venv .venv`. Det er ikke nødvendig å slette et eksisterende miljø eller databasen.

Lag konfigurasjonsfilen hvis den ikke allerede finnes:

```sh
if [ ! -f .env ]; then cp .env.example .env; fi
```

Åpne `backend/.env` i teksteditoren og sett din egen nøkkel i `ODDS_API_KEY`. Behold eksisterende konfigurasjon hvis den allerede er satt opp. Appen kan starte uten gyldig nøkkel, men kan da ikke hente nye referanseodds/Coolbet-data fra Odds API. Se punkt 2 for ligaer og referanseodds.

Start backend:

```sh
python -m uvicorn app.main:app --reload --reload-exclude '.venv/*' --host 127.0.0.1 --port 8000
```

La terminalen stå åpen. [Helsesjekken](http://127.0.0.1:8000/api/health) skal vise `{"status":"ok"}`. Databasen opprettes automatisk ved behov; eksisterende data beholdes ved vanlig oppstart.

### Første oppsett: frontend (terminal 2)

Åpne et nytt terminalvindu og kjør:

```sh
cd /Users/tagepedersen/Desktop/odds-insight/frontend
npm install
npm run dev -- --host 127.0.0.1
```

Frontend bruker `http://localhost:8000` som standard backend-adresse. Du trenger normalt ikke en egen `frontend/.env`. Hvis du allerede har en slik fil, kontroller at `VITE_API_URL` peker til backend på port 8000.

Åpne [appen](http://127.0.0.1:5173/). Dersom Vite skriver ut en annen port, bruk adressen i terminalen. La begge terminalene stå åpne mens du bruker appen.

### Vanlig oppstart senere

Du trenger ikke installere alt på nytt hver gang.

**Terminal 1 – backend:**

```sh
cd /Users/tagepedersen/Desktop/odds-insight/backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --reload-exclude '.venv/*' --host 127.0.0.1 --port 8000
```

**Terminal 2 – frontend:**

```sh
cd /Users/tagepedersen/Desktop/odds-insight/frontend
npm run dev -- --host 127.0.0.1
```

Etter første oppsett kan du også bruke prosjektets `start-backend.command` og `start-frontend.command`. Disse kjører installasjon av avhengigheter ved oppstart; Chromium må være installert som vist over.

Stopp serverne med **Ctrl+C** i hvert terminalvindu. Ved «address already in use» kjører det allerede en server på porten: bruk den, eller stopp den i terminalen der den ble startet, før du starter på nytt. Endringer i `.env` krever omstart av backend.

Oppstart av appen henter ikke automatisk nye odds. Bruk **Fetch latest odds** etterpå, eller følg den manuelle RedDice-fremgangsmåten nedenfor. **Scan saved odds** leser bare det som allerede er lagret.

## 2. Sørg for at referanseodds finnes

RedDice-prisen alene er ikke nok til å beregne edge. Appen trenger odds fra minst tre andre, uavhengige bookmakerfamilier for samme kamp og marked.

- Odds API-nøkkelen legges i `backend/.env`, i feltet `ODDS_API_KEY`. Ikke del denne nøkkelen eller lim den inn på RedDice.
- `ODDS_API_SPORTS` i samme fil må inkludere ligaen som kampen tilhører, og ligaen må være tilgjengelig hos dataleverandøren. At RedDice har kampen, betyr ikke at appens nåværende referansefeed har den.
- Start backend på nytt etter endringer i `.env`.
- **Fetch latest odds** i appen forsøker både Odds API og RedDice. Odds API-kallet bruker API-credits. En feil i den ene kilden hindrer ikke at lagrede priser fra den andre blir analysert.

Hvis du vil hente bare referanseodds, uten å starte RedDice-scraperen:

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/refresh-real-odds
```

Dette bruker også Odds API-credits. Gjør dette før manuell eksport fra RedDice, så du rekker importen innen fem minutter.

## 3. Prøv automatisk RedDice-henting

Bruk **Fetch latest odds**, eller kjør følgende for bare RedDice, uten Odds API-forbruk:

```sh
curl --fail-with-body -X POST http://127.0.0.1:8000/api/reddice/refresh
```

Vent til forespørselen er ferdig; API-kallet har 30 sekunders nettverkstimeout. Det må gå minst ett minutt mellom nye forsøk. Henting skjer på forespørsel, ikke kontinuerlig i bakgrunnen.

Ved vellykket henting lagres prisene, og appen kan vurdere dem mot referansemarkedet. Ved feil beholdes tidligere lagrede odds, med sitt opprinnelige tidspunkt. Hvis API-et avviser kallet eller ikke returnerer gyldige kommende kamper, bruk punkt 4 dersom siden fungerer i vanlig nettleser.

## 4. Alternativ: eksporter fra vanlig nettleser

Bruk [RedDice sin norske oddsoversikt](https://www.reddice.com/no/sports/odds). Vent til kommende kamper og desimalodds vises. Maskinens/nettleserens tidssone må være **Europe/Oslo**, siden appen tolker sidens klokkeslett som norsk tid.

Åpne nettleserens utviklerverktøy og velg **Console/Konsoll**. Les skriptet nedenfor før du kjører det på RedDice-siden. Det leser markedskort som allerede er lastet i siden, inkludert sportsmodulens shadow DOM, og laster ned `reddice-odds.json`. Det henter ikke innlogging, saldo eller andre kontodata, og klikker ikke på odds.

Hvis nettleseren blokkerer kjøring eller nettstedet krever en tilgang du ikke har, stopp der. Veiledningen innebærer ingen omgåelse av tilgangsbegrensninger.

Kopier hele denne blokken til konsollen og kjør den:

```javascript
(() => {
  if (!['reddice.com', 'www.reddice.com'].includes(location.hostname)
      || !location.pathname.startsWith('/no/sports/odds')) {
    throw new Error('Kjør dette på RedDice sin norske oddsoversikt.');
  }
  const extract = () => {
    // Read only rendered event cards, including the sportsbook's open shadow root.
    const roots = [document];
    for (let i = 0; i < roots.length; i++) {
        for (const element of roots[i].querySelectorAll('*')) {
            if (element.shadowRoot) roots.push(element.shadowRoot);
        }
    }
    return roots.flatMap(root => Array.from(root.querySelectorAll('[class*="EventBoxContainerBase-"]')).map(card => {
        const text = selector => card.querySelector(selector)?.textContent.trim() || '';
        return {
            sport: card.querySelector('img[src*="#soccer"]') ? 'soccer' : '',
            league: text('[class*="CategoryChampionship-sc-"]'),
            date: text('[class*="DateTime-sc-"]'),
            teams: Array.from(card.querySelectorAll('[class*="CompetitorNameBase-"]')).map(el => el.textContent.trim()),
            markets: Array.from(card.querySelectorAll('[class*="MarketContainer-sc-"]')).map(market =>
                Array.from(market.querySelectorAll('button')).map(button => ({
                    label: button.querySelector('[class*="OddLabel-"]')?.textContent.trim() || '',
                    price: button.querySelector('[class*="OddValue-"]')?.textContent.trim() || '',
                    disabled: button.disabled || button.getAttribute('aria-disabled') === 'true',
                }))
            ),
        };
    }));
};
  const cards = extract();
  if (!cards.length) throw new Error('Ingen kampkort funnet. Vent på odds eller kontroller om siden er endret.');
  const snapshot = {
    source_url: 'https://www.reddice.com/no/sports/odds',
    observed_at: new Date().toISOString(),
    cards
  };
  const url = URL.createObjectURL(new Blob(
    [JSON.stringify(snapshot, null, 2)], {type: 'application/json'}
  ));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'reddice-odds.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  console.log('Eksportert', cards.length, 'kampkort. Importer filen innen fem minutter.');
})();
```

### Importer filen i appen

Kjør dette i Terminal, forutsatt at filen ligger i Nedlastinger:

```sh
curl --fail-with-body \
  -X POST http://127.0.0.1:8000/api/reddice/import-snapshot \
  -H 'Content-Type: application/json' \
  --data-binary @"$HOME/Downloads/reddice-odds.json"
```

Hvis nettleseren lagret filen et annet sted eller med et nummer i navnet, bytt filstien til den faktiske filen. Importen må skje innen **fem minutter** etter eksport. Ikke endre `observed_at` for å få gamle priser godkjent; ta et nytt uttrekk.

Et vellykket svar inneholder `quotes`, `status` og `checked_at`. Ugyldige eller tomme uttrekk avvises. En vellykket import erstatter det forrige RedDice-uttrekket, men endrer ikke Coolbet- eller referanseprisene.

Den opprinnelige UI-en har ikke en egen knapp for filimport. Terminalkommandoen ovenfor bruker importfunksjonen som finnes i backend.

## 5. Se resultatene sammen med Coolbet

Etter vellykket import:

1. Last appen på nytt. Standardvisningen leser den felles anbefalingslisten uten å hente nye eksterne data.
2. Se RedDice-statusen under **Your five bookmakers**.
3. Kamper som kvalifiserer, vises i samme liste og med samme kort som Coolbet. Bookmakerfeltet viser RedDice.

**Scan saved odds** kan også brukes, men den inkluderer utløpte priser for testing. Slike kort er merket «Expired saved prices». De er ikke ferske muligheter. Ikke trykk **Fetch latest odds** bare for å få en manuell import vist: det starter nye eksterne forespørsler og kan erstatte uttrekket ved vellykket henting.

Du kan kontrollere data direkte i nettleseren:

- [Lagrede RedDice-odds og hentestatus](http://127.0.0.1:8000/api/reddice/odds)
- [Felles anbefalingsliste med ferske priser](http://127.0.0.1:8000/api/recommendations)
- [Felles testvisning som også inkluderer utløpte priser](http://127.0.0.1:8000/api/recommendations?include_expired=true)

`GET /api/reddice/recommendations` er en separat funksjon for manuelt skrevne notater. Den er **ikke** feeden som brukes av Coolbet/RedDice-kortene i den vanlige UI-en.

## 6. Hva må være oppfylt for at RedDice vises?

Dette er de eksisterende reglene i appen, ikke nye spillråd:

| Kontroll | Hva appen krever |
| --- | --- |
| Kampkobling | Samme hjemme- og bortelag, samme kampstart og nøyaktig én matchende referansekamp. |
| Lagnavn | Store/små bokstaver og mellomrom normaliseres. Enkelte norske landslagsnavn har eksplisitte aliaser, for eksempel Norge → Norway. Ukjente navnevarianter gjettes ikke. |
| Referanser | Minst tre uavhengige bookmakerfamilier med ekte provider-data. Demo- og CSV-data brukes ikke som referanser i denne feeden. |
| Marked | Samme 1X2-marked, eller over/under med nøyaktig samme mållinje. Over 2,5 sammenlignes ikke med over 3,5. |
| Ferskhet | RedDice-prisen må være yngre enn fem minutter. Både hentetid og oppdateringstid for referansene må være yngre enn 30 minutter. Kampen må ikke ha startet. |
| Edge | Beregnet edge må være mellom 3 % og 20 %, inklusive grensene. Positiv edge under 3 % vises derfor ikke. |
| Avvik | Markeder som den eksisterende analysen merker som avvik, utelates. |
| Innsatsfilter | Eksisterende beregnet innsats må være større enn €0,10. |

Appen beregner først en marginjustert sannsynlighet fra referansebookmakerne. Deretter brukes samme formel for både Coolbet og RedDice:

```text
beregnet edge = referansesannsynlighet × bookmakerens desimalodds − 1
```

Dette er en beregning basert på lagrede markedspriser. At importen fungerer, betyr ikke at noen kamper nødvendigvis består filtrene.

## 7. Feilsøking

| Symptom | Sjekk eller neste steg |
| --- | --- |
| `Last RedDice fetch failed` / HTTP 502 | Den automatiske hentingen feilet. Prøv manuell eksport/import dersom siden er tilgjengelig i vanlig nettleser. Tidligere priser kan fortsatt ligge lagret. |
| HTTP 429 | Vent minst ett minutt mellom automatiske henteforsøk. |
| HTTP 409 | En henting kjører, eller importen er eldre enn lagrede data. Ved notatlagring kan det også bety at prisen er endret/utløpt. |
| HTTP 400 ved import | Kontroller at filen er fersk, at kildeadressen er riktig, og at uttrekket inneholder gyldige kommende fotballodds. |
| HTTP 422 ved import | JSON-filen har feil struktur eller felttyper. Bruk eksportskriptet på nytt og importer filen uendret. |
| `Stored odds need matching reference fixtures` | Råpriser finnes, men de kan mangle en entydig kampkobling. Kontroller lag, kampstart, liga i referansefeed og lagnavnaliaser. Statusen er en samlebeskjed, ikke en full diagnose av hvert kort. |
| `Prices available`, men ingen kort | Priser kan være koblet riktig uten at edge, referanseantall, referanseferskhet eller innsatsfilter er oppfylt. |
| `Saved prices expired` | Hent nye priser. Utløpte priser kan undersøkes med «Scan saved odds», men er bare testdata. |
| `Ingen gyldige kommende fotballodds` | Kortene kan gjelde livekamper, mangle fotballikon, ha suspenderte priser eller bruke en DOM-struktur parseren ikke kjenner. |
| Terminal finner ikke importfilen | Sjekk faktisk mappe og filnavn, særlig hvis nettleseren har lagt til `(1)` i navnet. |
| Appen mangler referanseodds | Kontroller API-nøkkel, credits og ligadekning. Manuell RedDice-import fyller ikke inn manglende referansepriser. |

## 8. Begrensninger og hvor integrasjonen ligger

Den manuelle DOM-importen leser bare kommende fotballkort som sikkert kan identifiseres i den lastede oversikten. Den støtter gjenkjente 1X2-markeder og over/under på halvmålslinjer. Den går ikke gjennom alle ligaer, sider eller markeder. Kort uten eksplisitt fotballikon kan bli utelatt selv om kampen er fotball.

«Observert» er tidspunktet da nettleseren ble lest, ikke bookmakerens bekreftede tidspunkt for siste prisendring. Sidens dato uten år tolkes som nærmeste dato innen 180 dager. Tvetydige klokkeslett ved sommertid utelates.

For videre utvikling:

- `backend/app/providers/reddice_dom.js`: feltene som leses fra nettsiden. Eksportskriptet i denne veiledningen bruker samme struktur.
- `backend/app/providers/reddice.py`: direkte API-henting, ID-kobling, normalisering og prisvalidering.
- `backend/app/reddice.py`: lagring, hentestatus og snapshot-import.
- `backend/app/providers/reddice_mapping.py`: kobling mellom RedDice og referansekampene; eksplisitte lagnavnaliaser ligger i `ALIASES`.
- `backend/app/recommendations.py`: felles edge-beregning og filtrering for både Coolbet og RedDice.
- `frontend/src/App.tsx`: eksisterende knapper og kortvisning.

Hvis et lagnavn mangler et alias, legg bare til koblingen etter at riktig lag er identifisert. Behold kjønn, aldersklasse og reserve-/andrelag; ikke slå disse sammen. Oppdater tester når kampkobling eller parser endres.

Det er ikke bekreftet at RedDice tillater automatisert innhenting. Nettsidens vilkår omtaler tredjeparts programvare og analysesystemer; offentlig tilgang alene bekrefter ikke tillatelse. Denne veiledningen beskriver teknikken som finnes i prosjektet. Backend-endepunktene er laget for lokal bruk uten brukerautentisering og skal ikke eksponeres offentlig.
