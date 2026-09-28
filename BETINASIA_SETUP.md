# BetInAsia BLACK – direkte prisstrøm

Status: implementert og lokalt testet, men **ikke live-verifisert med innlogget BLACK-sesjon**. Offentlig tilgang viser demo. Ingen demosesjon brukes som kilde til anbefalinger.

Adapteren bruker `wss://black.betinasia.com/cpricefeed/`. Meldingsformatet er basert på brukerens `event`/`offers_hcap`-eksempler og BLACKs offentlige klientkode. Synkronisering og abonnement er testet med simulerte strømmer. Vi har ikke mottatt et komplett autentisert uttrekk med kommende kamp og tilhørende odds, så faktisk dekning og serverens abonnementsrespons må bekreftes ved første lokale henting.

## Lokalt oppsett

1. Logg inn i BLACK i din egen nettleser. Finn `cpricefeed` under Inspiser → Nettverk.
2. Kopier **bare verdien etter `token=`** fra forbindelsesadressen, frem til eventuell `&`. Legg den direkte i `backend/.env`:

   ```dotenv
   BETINASIA_SESSION_TOKEN=din_sesjonsverdi
   ```

   Ikke send tokenet i chat, HAR-filer, skjermbilder eller Git. `.env` er ignorert av Git. Sesjonen kan ha kontotilgang selv om denne adapteren bare leser odds. Når sesjonen utløper, erstatt verdien lokalt.

3. Installer backend-avhengigheter hvis nødvendig, og start backend på nytt. `websockets>=15,<18` er lagt til i `backend/requirements.txt`.
4. Klikk **Fetch latest odds**, eller test bare BLACK uten Odds API-forbruk:

   ```sh
   curl --fail-with-body -X POST http://127.0.0.1:8000/api/betinasia/refresh
   ```

`GET /api/betinasia/odds` viser priser og hentestatus, aldri sesjonstoken. Del gjerne feilmeldingen fra dette endepunktet ved problemer; del ikke selve forbindelsesadressen med token.

## Dekning og oppførsel

- Opptil 50 kommende fotballkamper, valgt etter kampstart fra innledende hendelsesstrøm.
- Bare `fb` + `wdw` uten handicap, med tre gyldige utfall `h`, `d`, `a`. Første omgang, live, andre idretter og andre markeder ignoreres.
- Kamp-ID og konkurranse-ID må stemme. Et løst oddsuttrekk uten kampmetadata brukes ikke.
- Lag, kampstart og marked må matche referansefeedens data. Samme eksisterende edge-, innsats- og ferskhetsregler gjelder som for Reddice og Marathonbet.
- `offers_hcap` er oversiktspriser fra BLACK, ikke en bekreftelse på utførbar pris, bookmaker eller tilgjengelig innsats. Kupongspesifikke `pmm`-priser brukes ikke.
- Deloppdateringer av andre markeder endrer ikke lagrede `wdw`-verdier. Eksplisitt fjerning, ugyldig pris eller overgang til live utelukker kampen.
- `api`-meldinger med konto-, saldo-, ordre- eller kuponginnhold ignoreres og lagres ikke.
- Fast tilkoblingsadresse, bare lesende `watch_hcaps`-abonnement, 45 sekunders samlet tidsgrense og minst ett minutt mellom hentinger. Ingen plassering av spill, innlogging eller automatisk tokenfornyelse.
- Ved manglende/utløpt sesjon, timeout eller ugyldige/tomme data beholdes gamle priser med opprinnelig tidspunkt og hentefeil. Ingen delvis uferdig abonnementsrespons lagres.

Den innloggede live-testen gjenstår. Vellykkede lokale tester betyr ikke at innlogging, komplett markedsdekning eller priser på kontoen er verifisert.
