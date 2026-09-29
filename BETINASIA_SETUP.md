# BetInAsia BLACK – direkte prisstrøm

Status: **live-verifisert med lokal innlogget sesjon 28. september 2026**. Hentingen returnerte 138 priser fra 46 kommende fotballkamper; fire kamper ble utelatt av valideringen. Offentlig tilgang viser demo, som ikke brukes som kilde til anbefalinger.

Adapteren bruker `wss://black.betinasia.com/cpricefeed/`. TLS-verifisering bruker `certifi` eksplisitt, fordi enkelte macOS-installasjoner av Python mangler en standard sertifikatfil. Sertifikat- og vertsnavnkontroll er fortsatt på.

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

- Alle kommende fotballkamper fra innledende hendelsesstrøm, hentet i grupper på 50 med bekreftelse for hver gruppe. Ingen samlet 50-kampersgrense.
- Bare `fb` + `wdw` uten handicap, med tre gyldige utfall `h`, `d`, `a`. Første omgang, live, andre idretter og andre markeder ignoreres.
- Kamp-ID og konkurranse-ID må stemme. Et løst oddsuttrekk uten kampmetadata brukes ikke.
- Lag, kampstart og marked må matche referansefeedens data. Samme eksisterende edge-, innsats- og ferskhetsregler gjelder som for Reddice og Marathonbet.
- `offers_hcap` er oversiktspriser fra BLACK, ikke en bekreftelse på utførbar pris, bookmaker eller tilgjengelig innsats. Kupongspesifikke `pmm`-priser brukes ikke.
- Deloppdateringer av andre markeder endrer ikke lagrede `wdw`-verdier. Eksplisitt fjerning, ugyldig pris eller overgang til live utelukker kampen.
- `api`-meldinger med konto-, saldo-, ordre- eller kuponginnhold ignoreres og lagres ikke.
- Fast tilkoblingsadresse, bare lesende `watch_hcaps`-abonnement, 120 sekunders samlet tidsgrense og minst ett minutt mellom hentinger. Ingen plassering av spill, innlogging eller automatisk tokenfornyelse.
- Ved manglende/utløpt sesjon, timeout eller ugyldige/tomme data beholdes gamle priser med opprinnelig tidspunkt og hentefeil. Ingen delvis uferdig abonnementsrespons lagres.

Live-testen bekrefter henting av oversiktspriser med den lokale sesjonen. Den bekrefter ikke komplett markedsdekning eller kupongpriser og innsatsgrenser.

Live-test 29. september 2026 av utvidet henting ga 3 216 priser fra 1 072 kamper i 139 ligaer. Antallet avhenger av sesjonens tilgjengelige kamper og gyldige priser. Feil eller manglende bekreftelse i en senere gruppe avbryter hele uttrekket; tidligere lagrede odds beholdes.
