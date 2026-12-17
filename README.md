# Odds Insight

Lokal overvåking av fotballodds før kampstart. Appen starter i analysemodus med mindre du uttrykkelig har konfigurert Betfair for ekte spill.

## Start på Mac

1. Stopp eventuelle gamle vinduer med saldosynkronisering, Vite og backend med Ctrl+C.
2. Dobbeltklikk på `start-backend.command`. Første oppstart krever Python 3.11+ og Node med npm. Skriptet bruker prosjektets `.venv` og bygger frontend ved behov.
3. Åpne [Odds Insight](http://127.0.0.1:8000) eller dobbeltklikk på `start-frontend.command`.

**Stopp henting** avbryter aktive forespørsler og tømmer forslagene. Ctrl+C i terminalen avslutter serveren. Å lukke fanen stopper bare skjermoppdateringene.

## Hva kjører?

Én lokal prosess starter en runde hvert 60. sekund. Hver kilde har 52 sekunders tidsgrense. BLACK og Betfair kan be om innlogging dersom sesjonen mangler eller blir avvist. Offentlige oddskilder åpner ingen vinduer i de faste henterundene. En kilde kan kreve flere API-kall per runde, særlig Marathonbet som bruker curl per turnering og Norsk Tipping som henter per dag og side.

| Kilde | Tilgang | Funksjon |
| --- | --- | --- |
| Norsk Tipping | Offentlig kupong | Kontovindu og eventuell saldo i NOK |
| Betway | Offentlige ligasider uten nøkkel | 1X2, priskontroll og eventuell saldo i EUR |
| RedDice | Altenar JSON | Kontovindu og eventuell saldo i NOK eller EUR |
| Marathonbet | Offentlig JSON via curl | Kontovindu og tidligere botforsøk |
| Polymarket | Gamma og ordrebok | API-saldo med L2-tilgang, ellers kontovindu |
| BetInAsia BLACK | Interaktiv innlogging ved behov | Analyse og eventuell saldo ved innlogging |
| Cloudbet | API-nøkkel | 1X2, priskontroll og saldo i kontovalutaene |
| Betfair Exchange | Appnøkkel og interaktiv innlogging | API-saldo og valgfri ordrebekreftelse |

Tilgang til nettsidenes prisdata kan endres. Running betyr at siste henting ga ferske odds. Error viser en forklaring når du åpner kilden. BLACK er aktiv som standard. Betfair vises når BETFAIR_APP_KEY er satt. Endringer i Betfair-innstillingene krever omstart.

### Cloudbet

Lim inn RAW-nøkkelen etter `CLOUDBET_API_KEY=` i `backend/.env` og start backend på nytt. Tom verdi skjuler Cloudbet. Appen henter fotball for de neste 72 timene (opptil 1000 kamper per runde). Kun åpne 1X2-markeder for ordinær tid tas med. API-et kan ha færre markeder enn nettsiden.

Når `startTime` mangler, bruker appen `cutoffTime` som foreløpig kamptid. Dersom fristen avviker fra avspark hos de andre kildene, blir kampen ikke sammenlignet.

Hvis filteret `soccer.match_odds` ikke gir markeder, prøver appen også `soccer.matchOdds`. **Ingen odds** betyr at API-et svarte, men manglet kamper, markeder eller brukbare priser. Åpne Cloudbet i oversikten for detaljer. Deaktiverte utfall brukes aldri som referanse. Dersom alle utfall forblir deaktivert, spør Cloudbet om kontoen har tilgang til åpne 1X2-priser før kampstart via Feed API. Oppgi gjerne antall utfall og tidspunkt, aldri API-nøkkelen.

**Kontroller saldo** henter ordinære valutaer via Account API og viser positive saldoer separat. **Sjekk odds og konto** henter også kampen på nytt. Det kreves kontotilgang for saldo. Appen sender ingen ordre til Cloudbet. Du kan registrere en kvittering manuelt.

### Betway

Betway er aktiv som standard. Sett BETWAY_ENABLED=false i backend/.env og start på nytt for å slå den av. Appen henter strukturerte data fra offentlige ligasider med curl, uten nettleser. Maksimalt 12 ligaer hentes per minutt med fire samtidige forespørsler. Premier League, La Liga, Bundesliga, Serie A, Ligue 1, Eliteserien, Champions League og Europa League prioriteres når de er tilgjengelige. Andre ligaer roterer. Bare inneværende rundes priser brukes. Priskontroll henter kun den valgte ligaen.

Svar med manglende serverdato eller minst 60 sekunders alder forkastes. Serverdato viser alderen på nettsvaret og kan ikke garantere at hver enkelt pris er oppdatert. Kontroller prisen i kupongen.

### BLACK med vanlig innlogging

1. Kjør `start-backend.command`. BLACK sjekker sesjonen som del av hver henting. Ved manglende eller avvist sesjon åpner den ett eget vindu. De andre kildene fortsetter mens du logger inn.
2. Logg inn selv, fullfør eventuell tofaktor og åpne fotballodds. Når BLACK bekrefter synkronisering av prisstrømmen, lagres sesjonen lokalt og vinduet lukkes. Neste runde verifiserer oddsene.
3. Hvis du lukker vinduet eller innloggingen feiler, åpne **BetInAsia BLACK** i oversikten og velg **Logg inn på BLACK**. Nettverksfeil og ukjente svar kan også kreve manuell bruk av knappen. Det kommer ikke et nytt vindu hvert minutt. Stopp henting lukker et aktivt innloggingsvindu.

Playwright bruker Chromium eller installert Google Chrome. Ingen passord skal skrives i terminalen. Innlogging i et annet nettleservindu påvirker ikke denne appen. Sett BETINASIA_ENABLED=false i backend/.env og start backend på nytt hvis du vil slå av BLACK.

Saldo vises bare i BLACK-detaljene dersom et entydig Funds-beløp i euro er synlig eller kan leses fra den tidligere konfigurerte kontomenyen under innlogging. Tallet er et øyeblikksbilde fra innlogging, lagres kun i minnet og brukes aldri til innsats. Appen sender ingen BLACK-ordre.

Sesjonsfilen `backend/data/accounts/betinasia/session_token` gir kontotilgang. Ikke del den. BETINASIA_SESSION_TOKEN fra miljøet eller backend/.env brukes bare som reserve hvis filen mangler eller har ugyldig format. Ved bytte under en mislykket henting prøver appen én gang med den nye verdien.

**Spillforslag** vises når en kilde åpnes. Appen sammenligner fullstendige 1X2-markeder på samme lag og avspark fra inneværende runde. Minst tre andre kilder må være enige om kampidentiteten. Modellen fjerner margin, sjekker avvik og viser beste utfall per kamp med estimert edge over 0 og opptil 20 %. Forslag utløper ved neste runde, avspark eller når eldste pris blir 90 sekunder gammel. En estimert fordel er usikker. Historiske odds og demoer påvirker ikke resultatet.

## Kontosjekk og spillhistorikk

Åpne en bookmaker for å se kontostatus og de siste 30 registreringene. Running gjelder odds. Kontostatus og eventuelle saldoer er tidsstemplet separat. De er øyeblikksbilder.

**Sjekk odds og konto** ber om en ny pris for samme kamp, utfall, marked og avspark. Endret pris, manglende dekning eller utløpt forslag stopper kontrollen. For Norsk Tipping spør vi bare etter aktuell dag og for Marathonbet aktuell turnering. Kontosjekken kjører separat. Du må sjekke sluttprisen hos bookmakeren ved manuell innsending.

For Norsk Tipping, Betway, RedDice, Marathonbet og Polymarket uten API-tilgang åpner appen et eget kontovindu ved forespørsel. Logg inn der ved behov, og åpne kontomenyen hvis saldoen er skjult. Oppsettet gjenbruker en isolert nettleserprofil per kilde når nettstedet tillater det. Det er maksimalt ett kontovindu om gangen. Ved ny prissjekk innen ett minutt gjenbrukes en nylig avlest nettsaldo. Du kan alltid starte en ny kontroll manuelt. Manglende valuta eller utydelig beløp gir ingen saldo. Ingen av disse nettsidene sender spill på dine vegne gjennom appen.

**Lagre kvittering** registrerer et eksternt, allerede gjennomført spill fra priskontrollen med faktisk odds, innsats, valuta og kvitteringsnummer. Det lagres i lokal SQLite og merkes Egenregistrert. Det verken sender en ordre eller verifiserer kvitteringen hos bookmakeren. Kvitteringsnummeret må være unikt per bookmaker.

## API-tilgang og ekte ordre

Se `backend/.env.example` for variabelnavn. Hold alle nøkler og profilene i `backend/data/accounts` private. Start backend på nytt etter endring av API-innstillinger.

Polymarket støtter lesing av pUSD via CLOB med signeringsadresse, L2-nøkkel, API-hemmelighet, passfrase og signaturtype. Oppgi aldri lommebokens private nøkkel. Beløpet er sikkerhetsstillelse, og garanterer ikke tilgjengelig kjøpekraft. API-opplysningene må konfigureres separat fra vanlig innlogging.

Betfair bruker den globale innloggingsløsningen og kontrollerer sesjonen med keepAlive hvert 15. minutt under aktiv henting. Ny sesjon holdes i minnet. BETFAIR_SESSION_TOKEN er valgfri. Betfair er eneste integrasjon med ordre via API. En forsinket nøkkel avvises.

For reelle ordrer må BETFAIR_LIVE være true, både appnøkkel og sesjon være satt, og du må angi kontovaluta, fast innsats i kontovaluta og faktisk provisjon i prosent. Standard er av. Hvert spill krever bekreftelse i oversikten. Appen sjekker valuta, tilgjengelig saldo, pris og likviditet før den forsøker en BACK-ordre med FILL_OR_KILL. Den forsøker bare én gang per marked. Uavklart svar sperrer nye forsøk, også etter omstart. Kontroller da ordrehistorikken hos Betfair. Automatisk avstemming er ikke implementert.

## Utvikling

| Fil under `backend/app/` | Ansvar |
| --- | --- |
| `main.py` | Lokale API-ruter og oppstart |
| `monitor.py` | Aktive kilder, tidsgrenser og henterunder |
| `providers/` og `models.py` | Kildespesifikke adaptere og felles format for odds (`MarketQuote`) |
| `team_names.py` og `shortlist.py` | Kampmatching, ferskhet, valg av referanser og beregning av edge |
| `analysis.py` | Marginfjerning, avviksfilter og gjennomsnitt av 1X2-sannsynligheter |
| `session_checks.py`, `account_api.py`, `account_window.py` og `balances.py` | Kontokontroll og saldolesing |
| `exchange.py` og `play_log.py` | Betfair, priskontroll og spillhistorikk |

### Modell A

Hver referanse får foreløpig lik vekt. Kilden som vurderes holdes utenfor beregningen. For hver kilde deler vi de inverse oddsene på summen av de tre inverse oddsene. Deretter tar vi gjennomsnittet per utfall. Fair odds er 1 delt på estimert sannsynlighet. Likviditet, historisk presisjon, oddsbevegelser og korrelasjon inngår foreløpig ikke i sannsynlighetsberegningen.

### Kontroller fra prosjektroten

```sh
.venv/bin/python -m unittest discover -s backend/tests
npm --prefix frontend run build
```

Frontend ligger i `frontend/src/`. API-kall og responstyper ligger i `api.ts`. Se [kampmatching](backend/TEAM_MATCHING.md) for reglene om lagnavn.

[Arkivet](legacy/README.md) inneholder tidligere løsninger og tester. Appen bruker ingen filer derfra. Eksisterende SQLite-data beholdes, inkludert historikken fra Marathonbet.
