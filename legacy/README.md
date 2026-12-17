# Arkiv

Appen bruker ikke denne mappen ved oppstart, bygging eller testing. Startkommandoene i prosjektroten gjelder for dagens versjon.

- `backend/app/` inneholder tidligere API-ruter, import, saldosynkronisering, Marathonbet-bot, eldre analyse og adaptere for blant annet Pinnacle, Coolbet og The Odds API.
- `backend/tests/` inneholder den gamle testserveren og testene som brukte den. For filer som også dekket aktiv funksjonalitet er originalen arkivert her og de relevante testene beholdt i hovedprosjektet.
- `sample-data/` inneholder eksempeldata for CSV-import.
- `frontend/`, kommandofilene og [den opprinnelige veiledningen](README-original.md) beskriver eldre arbeidsflyter.

Arkivet er til oppslag. Enkelte moduler importerer tidligere versjoner av felles kode. Hele prosjektet før denne oppryddingen finnes i Git ved `337838ebd6c4c9cc016c3f2535c396c527e3a715`. Hent den versjonen i en separat arbeidsmappe hvis du trenger å kjøre de gamle testene.
