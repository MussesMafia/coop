# Passkollen

Nedräkning till nästa pass, schema och lekstuga (när båda jobbar samtidigt). En statisk sida som läggs till på hemskärmen från Safari.

- `index.html` är hela appen.
- `schedule.json` är schemat och `leaderboard.enc.json` är topplistans summor, krypterade med en kod. Kollegor skrivs bara ut som initialer och summor.
- `tools/softone_sync.py` loggar in i SoftOne GO, läser Aktivt schema och bygger de två filerna. `.github/workflows/sync.yml` kör det två gånger om dagen och sparar resultatet. Det kräver hemligheterna `SOFTONE_USER`, `SOFTONE_PASS` och `PASSKOLLEN_KOD` under Settings > Secrets and variables > Actions. Skriv aldrig in lösenord eller kod i repot.
- Reservväg utan inloggning: `PASSKOLLEN_KOD=... python3 tools/build_data.py export.xlsx [fler.xlsx]` från en SoftOne-export med bladet "Alla pass".
- Lönen räknas minut för minut med OB-reglerna i Fremia–Handels butiksavtal. Timlön och skattetabell kan ändras i appen och sparas då bara på telefonen.
- `sw.js` och `manifest.json` gör att den fungerar som app och utan nät.
