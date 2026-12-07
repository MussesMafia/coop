# Passkollen

Nedräkning till nästa pass, schema och lekstuga (när båda jobbar samtidigt). En statisk sida som läggs till på hemskärmen från Safari.

- `index.html` är hela appen.
- `schedule.json` är schemat och `leaderboard.enc.json` är topplistans summor, krypterade med en kod. Gör nya med `PASSKOLLEN_KOD=... python3 tools/build_data.py export.xlsx [fler.xlsx]` från SoftOne-exporten (bladet "Alla pass"). Skriv aldrig in koden i repot. Kollegor skrivs bara ut som initialer och summor.
- Lönen räknas minut för minut med OB-reglerna i Fremia–Handels butiksavtal. Timlön och skattetabell kan ändras i appen och sparas då bara på telefonen.
- `sw.js` och `manifest.json` gör att den fungerar som app och utan nät.
