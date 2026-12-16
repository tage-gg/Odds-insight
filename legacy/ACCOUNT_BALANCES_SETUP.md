# Kontosaldo – lokalt oppsett

Programmet har saldolagring og saldovisning for alle ni sidene i Recommendation.
Marathonbet, BetInAsia BLACK, Polymarket, Betway og Norsk Tipping er kontrollert på innloggede kontoer.
Reddice er foreløpig ikke koblet til automatisk, og de øvrige kontoene må settes opp hver for seg.
De eksisterende oddsfeedene gir ikke kontosaldo.
Dette er en konfigurerbar nettleserleser, ikke ni ferdig verifiserte bookmaker-API-integrasjoner.
Saldofeltene må velges og kontrolleres på dine innloggede sider. Nettsteder som blokkerer nettleseren,
eller ikke viser saldo som vanlig sidetekst, må registreres manuelt inntil en egnet integrasjon finnes.

## 1. Installer

Åpne Terminal i prosjektmappen og kjør:

```sh
cd backend
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m playwright install webkit  # bare nødvendig for Reddice-forsøk
```

Hvis `.venv` mangler, kjør først `python3 -m venv .venv`.
Start backend og frontend med de vanlige startfilene. Hold backend på localhost
(standard). Saldo-API-et avviser eksterne klienter. Ikke eksponer det gjennom en proxy;
den lokale applikasjonen har ikke brukerautentisering.

## 2. Koble til én konto om gangen

Alle kommandoene nedenfor kjøres fra `backend` med miljøet aktivert.

| Side | Kommando | Velg dette beløpet |
| --- | --- | --- |
| Polymarket | `python -m app.account_sync setup polymarket` | `Cash`, ikke porteføljeverdi. Visningsenhet USD. |
| Betway | `python -m app.account_sync setup betway` | Tilgjengelig pengesaldo, uten bonus |
| Reddice | `python -m app.account_sync setup reddice` | Tilgjengelig pengesaldo i valgt lommebok |
| Marathonbet | `python -m app.account_sync setup marathonbet` | Tilgjengelig pengesaldo |
| BetInAsia BLACK | `python -m app.account_sync setup betinasia` | `Funds` i BLACK, uten Smart Credit |
| Coolbet | `python -m app.account_sync setup coolbet` | Tilgjengelig pengesaldo, uten bonus |
| Norsk Tipping | `python -m app.account_sync setup norsk_tipping` | Tilgjengelig saldo på spillekonto |
| Pinnacle | `python -m app.account_sync setup pinnacle` | Tilgjengelig pengesaldo |
| Betfair Exchange | `python -m app.account_sync setup betfair` | Tilgjengelig Exchange-saldo, ikke eksponering |

Pinnacle og Betfair er fortsatt bare priskilder for anbefalingene, men kan ha saldovisning.
Du kan også kjøre `python -m app.account_sync setup all` for å ta alle etter tur.

For hver konto:

1. Kommandoen åpner et eget Chromium-vindu. Logg inn der selv. Fullfør eventuell tofaktor/BankID
   på nettstedet. Ikke lim passord, cookies, BankID-koder eller wallet-nøkler inn i Terminal eller chatten.
2. Åpne siden hvor **tilgjengelig saldo** vises. Trykk Enter i Terminal.
3. Høyreklikk selve saldobeløpet → **Inspiser**. I utviklerverktøyets Elements-fane:
   høyreklikk elementet → **Copy → Copy selector**. Lim selektoren inn i Terminal.
   Elementet må inneholde akkurat ett beløp, eventuelt med valutamerke. En hel kontomeny med flere tall avvises.
   Bruk helst et stabilt ID- eller data-attributt hvis nettstedet har det.
4. Oppgi i tillegg en selektor for et **synlig felt som bare finnes innlogget**, for eksempel Logg ut-knappen,
   og en selektor for kontovalutaen. Disse må være entydige og synlige også etter ny åpning av den lagrede siden.
   Valutafeltet må vise en kode som NOK/EUR/USD/USDC, eller € / £. `kr` og `$` alene godtas ikke,
   fordi de kan bety flere valutaer. Hvis dette ikke finnes på siden, må vi tilpasse integrasjonen til nettstedet;
   programmet vil ikke kalle avlesningen kontrollert på grunnlag av gjetting.
   Oppgi valutaen du faktisk ser: EUR, USD, NOK, GBP, SEK, DKK eller USDC.
   Oppgi desimaltegn og tusenskille eksplisitt. For `1 234,56`: desimal `,`, tusenskille `space`.
   For `1,234.56`: desimal `.`, tusenskille `,`. For `1234.56`: tusenskille `none`.
   Feil tallformat kan gi feil verdi: sammenlign derfor avlesningen nøye.
5. Oppgi en stabil HTTPS-adresse på samme nettsted som viser saldo etter ny åpning.
   Ingen query-parametre, fragmenter eller innloggingstokens. Enter bruker startsiden.
6. Programmet viser beløpet det leste. Skriv `JA` bare dersom både beløp, valuta og saldotype stemmer.
   Programmet åpner deretter den lagrede adressen på nytt og sjekker at feltet kan leses der også.
7. Se under **Kontosaldo** i frontend. Sammenlign igjen med nettstedet. Frontend oppdaterer visningen innen 10 sekunder.

Nettsider kan endre felt, kreve et klikk for å vise saldo, bruke iframes, utløpe innlogging eller avvise Chromium.
Marathonbet-, BLACK-, Betway- og Norsk Tipping-tilpasningene åpner hver sin kontomeny automatisk; den generiske leseren gjør ikke det.
Hvis saldofeltet ikke kan leses på den lagrede siden,
bruk manuell registrering. Ikke endre sikkerhetskontroller for å komme forbi en blokkering.

## 3. Oppdater saldo

Dobbeltklikk `sync-kontosaldo.command` i prosjektmappen. Den starter én løpende prosess
for alle kontoer som har et verifisert lokalt oppsett, inkludert Marathonbet. Nå er
Marathonbet, BetInAsia BLACK, Polymarket, Betway og Norsk Tipping med; Reddice hoppes over.
Stopp eldre vinduer som kjører `sync-marathonbet.command` eller
`sync-other-bookmakers.command` med Ctrl+C før du starter den nye filen.
Start backend og frontend som før. Saldoleseren er fortsatt en egen prosess, men krever
bare dette ene Terminal-vinduet. Start filen på nytt etter omstart av maskinen eller
når en ny konto er konfigurert.

For enkeltkontroller i Terminal kan du fortsatt kjøre:

```sh
python -m app.account_sync sync coolbet
python -m app.account_sync sync all
```

Den løpende prosessen kjører en ny runde fem minutter etter at forrige runde er ferdig. Nettleservinduer åpnes og lukkes
for hver konto. La Terminal kjøre; Ctrl+C stopper. Bare én prosess kan bruke samme konto om gangen;
stopp derfor den løpende prosessen før du setter opp en konto på nytt.
Hvis en konto ikke kan leses, åpner synken den lagrede nettleserprofilen igjen og lar vinduet stå åpent i opptil ti minutter.
Logg inn der selv, fullfør eventuell tofaktor og åpne den lagrede saldosiden. Programmet prøver avlesningen på nytt
automatisk og lukker vinduet etter en vellykket kontroll. Andre kontoer synkroniseres videre mens dette vinduet er åpent.
Hvis du ikke rekker det, blir saldoen merket som feilet og et nytt forsøk gjøres ved neste runde.
For BLACK fanger saldoleseren også et nytt odds-token fra den samme Chromium-profilens prisstrøm når den er synlig.
Tokenet lagres lokalt bare etter at saldoen er kontrollert, og backend bruker det ved neste oddshenting.
Hvis synken melder at ingen ny token ble observert, beholdes forrige token; se [BLACK-oppsettet](BETINASIA_SETUP.md).
`sync all` hopper over kontoer som ikke er konfigurert, melder fra og returnerer feilkode når noen ikke kan oppdateres.
Dette er separat fra knappen for oddsovervåking. Frontend-polling leser bare den sist lagrede saldoen.

Et beløp blir merket utdatert etter fem minutter. Ved feil beholdes siste avlesning med feilmelding og opprinnelig tidspunkt.
Ukjent saldo vises aldri som null. Valutaer summeres eller konverteres ikke.
Innsatsforslagene bruker fortsatt den eksisterende referansebankrollen; denne funksjonen endrer ikke innsatsberegningen.

## 4. Manuell reservevei

Hvis automatisk lesing ikke fungerer, kontroller beløpet på nettstedet og registrer det slik:

```sh
python -m app.account_sync manual norsk_tipping --amount 1234.50 --currency NOK
```

Erstatt eksempelbeløpet med ditt faktiske beløp. Bruk punktum og ingen tusenskille.
Saldoen merkes **manuelt registrert**. Denne kommandoen lagrer ingen innlogging og oppretter ingen automatisk forbindelse.
Neste vellykkede nettleseravlesning vil erstatte den manuelle verdien.

## 5. Feilsøking og frakobling

- **Innlogging utløpt:** logg inn i nettleservinduet som synken åpner, og gå til saldosiden. Det lagrede saldofeltoppsettet brukes på nytt.
- **Felt finnes ikke / flere treff:** velg et entydig element for beløpet. Oppsettet lagrer ikke hele siden eller skjermbilder.
- **Saldo skjult eller nettstedet blokkerer:** bruk manuell registrering dersom tilpasning ikke er mulig.
- **Feil valuta eller bonus inkludert:** kjør setup igjen med riktig lommebok og felt. Programmet kan ikke bekrefte disse semantisk.
- **Fjerne tilgang lokalt:** `python -m app.account_sync disconnect coolbet`, eller `disconnect all`.
  Dette sletter lokal profil, oppsett og lagret saldo. Det tilbakekaller ikke nettstedets sesjon på serversiden;
  bruk også nettstedets funksjon for å logge ut andre økter hvis ønskelig.

Profiler og konfigurasjon ligger i `backend/data/accounts/` og er utelatt fra Git.
Mappen opprettes med tilgang bare for din OS-bruker. Profiler inneholder sensitive innloggingssesjoner
og er **ikke en kryptert hemmelighetstjeneste**. Ikke del eller sky-synkroniser mappen.
Saldo og valuta lagres i den eksisterende lokale SQLite-databasen, også utelatt fra Git.
En innlogget nettlesersesjon kan gi mer tilgang enn å lese saldo; programkoden her leser kun saldofeltet
og har ingen funksjon for innsatser, overføringer eller uttak.

## Om API-tilgang

Dette oppsettet trenger ingen nye API-nøkler. Ikke anta at en nøkkel til offentlige odds gir tilgang til penger.
Betfair har en offisiell Accounts API som støtter tilgjengelig saldo:
[Betfair Exchange API](https://developer.betfair.com/exchange-api/).
En egen API-adapter kan senere erstatte nettleserlesing hvis du får passende tilgang.
Ingen udokumenterte private saldoendepunkter er lagt inn her.

## Automatisk kontroll ved hver avlesning

Hver `sync` kontrollerer nå nettstedets domene, et innlogget-only felt, entydig valuta og et gyldig
saldobeløp. Innloggings- og valutakontrollen gjentas etter saldoavlesningen. Ved feil blir ikke den nye
saldoen lagret. Frontend viser hvilke automatiske kontroller som passerte, og fjerner markeringen
når saldoen blir utdatert eller synkroniseringen feiler. Manuelle beløp får aldri denne markeringen.

Tidligere oppsett uten kontrollfeltene må kjøres gjennom `setup` på nytt.
Etter første tilpasning kjøres kontrollene automatisk med `sync-kontosaldo.command`.
Dette bekrefter de konfigurerte sidefeltene, ikke en uavhengig avstemming mot bookmakerens regnskap.
Vi må fortsatt teste hver ekte innloggede side første gang for å velge riktig saldotype og innloggingsfelt.
Passord og eventuell BankID/tofaktor håndterer du selv. Det finnes foreløpig ingen automatisk oppdagelse
av riktige felt på ukjente innloggede sider.

### Marathonbet: konfigurert leser for «Available balance»

Marathonbet er tilpasset den innloggede engelske kontosiden. Leseren åpner knappen
`Balance` på kontosiden og leser bare `Available balance` i saldooversikten.
Den kontrollerer teksten på feltet, valutaen i headeren og at `Log Out` er synlig.
Den leser ikke `Unsettled Bets` eller `Pending Withdrawals` som tilgjengelige penger.
Den lokale konfigurasjonen forventer NOK for denne kontoen.

Start løpende avlesning sammen med de andre kontoene med `sync-kontosaldo.command`.
Stopp et tidligere oppsett med Ctrl+C først, slik at profilen ikke er låst av to prosesser.
Ved utløpt innlogging må du logge inn igjen i oppsettsvinduet og deretter stoppe oppsettet
med Ctrl+C før du starter synkroniseringen; ikke erstatt de tilpassede feltene med generiske selektorer.
UI-feltene er inspisert på en ekte innlogget konto, og nettleseravlesningen har lagret en kontrollert NOK-saldo.

### BetInAsia BLACK: konfigurert leser for «Funds»

BLACK-leseren åpner kontomenyen og leser `Funds`. Den bruker ikke `Balance`, som også kan omfatte
`Smart Credit`, eller `Staked`. Den kontrollerer at den innloggede kontoen vises, at kontovalutaen er euro,
og at beløpet har forventet tallformat. En nettleseravlesning har lagret en kontrollert EUR-saldo.
`check-betinasia.command` kjører en enkelt kontroll med feilsøkingsvindu. Stopp testen med Ctrl+C
før du starter en ny test eller den løpende synkroniseringen.

### Polymarket: konfigurert leser for «Cash»

Leseren åpner porteføljesiden og leser bare `Cash`, ikke `Portfolio` eller åpne posisjoner.
Den krever at den innloggede kontomenyen er synlig, og lagrer beløpet som USD fordi
Polymarket viser det med `$`. Dette er en **visningsenhet**: [Polymarkets hjelpesenter](https://help.polymarket.com/en/articles/14762452-polymarket-exchange-upgrade-april-28-2026) beskriver den
underliggende sikkerheten som pUSD etter oppgraderingen av børsen. Leseren foretar
ingen valutaveksling eller verdsettelse av posisjoner. En kontrollert avlesning på
innlogget konto er lagret. `check-polymarket.command` kjører en enkelt kontroll.

### Betway: konfigurert leser for «Cash»

Leseren åpner kontovinduet via profilikonet og leser `Cash` under `Balances`.
Den bruker ikke `Bonus`, `Free Bets` eller samlet `Balance`. Profilikonet bekrefter
innlogging, og Cash-beløpet må vise euro i forventet tallformat. En kontrollert
avlesning på innlogget konto er lagret. `check-betway.command` kjører en enkelt kontroll.

### Norsk Tipping: konfigurert leser for «Saldo»

Leseren åpner `Profil` fra Oddsen-siden, viser saldoen hvis den er skjult og leser
`Saldo` på spillekontoen. Den krever synlig `Logg ut`, beløp i kroner og øre og at
skjermleserteksten stemmer med det synlige beløpet. En kontrollert NOK-avlesning på
innlogget konto er lagret. `check-norsk-tipping.command` kjører en enkelt kontroll.

### Reddice: automatisk lesing foreløpig blokkert

`setup-reddice.command` bruker Playwright WebKit. På denne maskinen lastes innloggingssiden
i vanlig Safari, men Playwright WebKit blir stående på Reddice-logoen. Både Chromium og vanlig
Chrome ga `ERR_HTTP2_PROTOCOL_ERROR`, også med nye profiler. Det er derfor ikke lagret noen
automatisk verifisert Reddice-saldo. Ikke bruk andre domener som utgir seg for å være Reddice,
eller slå av nettleserens nettverkssikkerhet for å omgå feilen. Når nettstedet fungerer i
Playwright, kan oppsettet testes på nytt. Inntil da kan du lese tilgjengelig pengesaldo på
`reddice.com` i Safari og lagre den manuelt med faktisk valuta:

```sh
cd backend
.venv/bin/python -m app.account_sync manual reddice --amount 123.45 --currency EUR
```

Erstatt eksempelbeløp og valuta med det som faktisk vises på kontoen. Manuelle verdier er
tydelig merket og blir ikke kalt automatisk verifisert.

### BetInAsia BLACK, Reddice, Polymarket, Betway og Norsk Tipping

Det finnes nå en oppstartsfil per konto i prosjektmappen:
`setup-betinasia.command`, `setup-reddice.command`, `setup-polymarket.command`,
`setup-betway.command` og `setup-norsk_tipping.command`.
BLACK, Polymarket, Betway og Norsk Tipping er ferdig tilpasset. Reddice må få en fungerende
automatisert innloggingsside før saldoen kan bekreftes automatisk. Deretter testes hver konto med
`check-reddice.command`, `check-polymarket.command`, `check-betway.command` eller
`check-norsk-tipping.command`. Statusen i frontend viser «Ikke tilkoblet» frem til en konto
faktisk er satt opp og testet.

`sync-kontosaldo.command` tar med alle konfigurerte kontoer i én prosess og hopper over
kontoer uten oppsett. De eldre oppstartsfilene `sync-marathonbet.command` og
`sync-other-bookmakers.command` peker nå til den samme samlede filen.
