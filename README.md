# 🌊 Flow-signaler

Automatisk bevakning av optionsflöden som postas av **[@FL0WG0D](https://x.com/FL0WG0D)** på X.
Varje inlägg med en Bullflow-bild analyseras av Claude och klassas som 🚩 *misstänkt*, 🟡 *bevaka* eller brus.
Heatmaps (prenumerantinlägg) tolkas till 🗺️ **stöd, tak, magnet och fallucka** med ett kort scenario.
Allt visas på en liten sida i chattstil som alla i gruppen har länken till.

> **Ej köpråd.** Signalerna visar bara att något avviker från det normala, inte att det kommer att stiga eller falla.

> ⚠️ Kontot är **@FL0WG0D (två nollor)**. @FL0WGOD med en nolla är ett falskt konto som länkar till Telegram.

## Så fungerar det

```
GitHub Actions (var 15:e min, 15:30–22:00 svensk tid, vardagar)
   ├─ X API: nya inlägg från @FL0WG0D sedan förra körningen
   ├─ Claude API: läser Bullflow-bilden → 🚩 / 🟡 / brus + två korta rader
   ├─ sparar i docs/signals.json (committas till repot)
   └─ (valfritt) pushnotis via ntfy
GitHub Pages visar docs/index.html → läser signals.json
```

| Fil | Vad den gör |
|---|---|
| `agent.py` | Själva agenten (bara Pythons standardbibliotek) |
| `docs/index.html` | Mini-messenger-sidan |
| `docs/signals.json` | Signalerna (skrivs av agenten) |
| `data/state.json` | Kommer ihåg senast lästa inlägg |
| `.github/workflows/flow.yml` | Schemat |

## Engångsinstallation

### 1. X API-nyckel (pay-per-use)
1. Gå till <https://console.x.com>, logga in och skapa ett projekt och en app.
2. Köp en liten mängd krediter (t.ex. $10, vilket räcker länge) och sätt en **utgiftsgräns**.
3. Kopiera appens **Bearer Token**.

### 2. Claude API-nyckel
1. Gå till <https://console.anthropic.com>, lägg in betalning och sätt en månadsgräns.
2. Skapa en API-nyckel.

### 3. Lägg in nycklarna som Secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Namn | Värde |
|---|---|
| `X_API_KEY` | X-appens *Consumer Key* (API Key) |
| `X_API_SECRET` | X-appens *Consumer Secret* |
| `X_ACCESS_TOKEN` | *Access Token* för ditt konto (måste prenumerera på Flow God) |
| `X_ACCESS_SECRET` | *Access Token Secret* |
| `X_BEARER_TOKEN` | *(reserv)* Bearer token. Används bara om de fyra ovan saknas, och då syns bara publika inlägg |
| `ANTHROPIC_API_KEY` | Nyckeln från Anthropic |
| `NTFY_TOPIC` | *(valfritt)* ett långt, svårgissat namn, t.ex. `mnsbwd-flow-8f3k2q` |

### 4. Slå på GitHub Pages
Repo → **Settings → Pages → Source: Deploy from a branch → Branch: `main` / `/docs` → Save**.
Efter någon minut ligger sidan på `https://<användarnamn>.github.io/flow-signals/`.

### 5. Provkör
Repo → **Actions → Flow-signaler → Run workflow**. Titta i loggen att den hittar inlägg.
Första körningen tar bara med inlägg från den senaste timmen.

### Pushnotiser (valfritt, för alla i gruppen)
Installera appen **ntfy** (iOS/Android), tryck på **+** och prenumerera på samma ämnesnamn som i `NTFY_TOPIC`.

## Kostnad (ungefär)
- **X API:** $0,005 per läst inlägg, alltså några dollar i månaden.
- **Claude API:** en bildanalys per orderinlägg, ungefär 50–150 kr i månaden.
- **GitHub Actions/Pages:** gratis i ett publikt repo.

## 🧲 GEX-karta (proof-of-concept)

Egen gamma exposure-karta för SPX, SPY, QQQ och IWM, byggd på **Cboe:s gratisdata** (ca 15 min fördröjd).
Sidan ligger på `https://<användarnamn>.github.io/flow-signals/gex.html`.

| Fil | Vad den gör |
|---|---|
| `gex/gex.py` | Hämtar optionskedjorna, räknar GEX per strike, gamma flip, call/put wall (bara standardbiblioteket) |
| `docs/gex.json` | Resultatet (skrivs av workflowen) |
| `docs/gex.html` | Heatmap-sidan, med förklaringar av hur den ska läsas |
| `.github/workflows/gex.yml` | Körs var 15:e minut under börstid. Kan också köras manuellt |

Inga nycklar behövs. Begränsningar: open interest är från gårdagens stängning och datan är fördröjd. Dagens nya positioner
syns inte. Det kräver betald avslutsdata (t.ex. ThetaData eller Databento).

## Bra att veta
- GitHubs schemaläggning är inte exakt. Körningar kan bli några minuter sena vid hög belastning.
- Schemat stängs av automatiskt efter 60 dagar utan aktivitet i repot. Det händer inte så länge signaler committas.
- Byt modell med variabeln `CLAUDE_MODEL` om du vill, till exempel en billigare.
