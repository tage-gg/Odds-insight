# Sammenligning av lagnavn

Alle bookmakerne bruker `app/team_names.py` når direkte kamper grupperes og
odds kobles til referansekamper. Visningsnavnene fra bookmakerne beholdes.

Matchingen normaliserer store/små bokstaver, aksenter, tegnsetting og kjente
norske/engelske landsnavn, klubbnavn og forkortelser. For kjente lag godtas
også FC/AFC foran og FC/AFC/CF etter navnet, inkludert former med punktum.
Eksempel: `Man Utd` og `Manchester United FC` får samme identitet.

Lagklasse beholdes: `Norge J19` tilsvarer `Norway Women U19`, mens `Norge G19`
tilsvarer `Norway U19`. K/W/kvinner/women, U-21/U21/under 21 og II/2 støttes.
B-lag, nummererte reservelag og uspesifiserte reserver holdes fortsatt adskilt.

Begge lagnavn, hjemme/borte-rekkefølge og nøyaktig kampstart må stemme.
Flere referansekamper med samme identitet gir ingen automatisk kobling.
Ligaens språk eller navn påvirker ikke koblingen. Marked og eventuell mållinje
kontrolleres fortsatt separat i sammenligningen.

Ukjente oversettelser og forkortelser gjettes ikke ut fra navnelikhet.
Utvid `COUNTRIES` eller `CLUBS` med `|`-separerte aliaser for samme lag, og legg
inn eksempler i `tests/test_team_names.py`. Motstridende aliaser avvises ved
innlasting. Ikke legg inn generelle bynavn som kan bety flere forskjellige lag.

Kjør testene med `.venv/bin/python -m unittest discover -s backend/tests`
fra prosjektroten.
