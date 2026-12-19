# Flashcards for Telegram

A personal study bot that runs on your computer. Create a domain, add decks inside it, and save phrase–definition pairs from a private Telegram chat. **Your library starts empty.** Every domain and deck is yours to name.

The interface is in English. Cards can contain Unicode, multiple lines, and plain-text math. No AI service, subscription, public web server, or inbound port is required.

## Run on Windows

1. Install Python 3.12 with the Windows Python launcher if you don't already have it. Open the project folder.
2. In Telegram, open [@BotFather](https://t.me/BotFather), send `/newbot`, and follow the prompts. Keep the token secret.
3. Double-click **[Start.cmd](Start.cmd)**. On first launch it prepares a virtual environment and asks for the token. Paste it into the local prompt and press Enter. Input is hidden. The launcher saves it in the ignored `.env` file.
4. Open your new bot in a private chat. Send the complete `/start …` message printed in the console. The random code pairs this database with your Telegram account. After pairing, plain `/start` works.
5. Keep the window open while studying. Use **Ctrl+C** to stop. Double-click the launcher to restart.

The bot uses long polling. Your computer must be awake and connected to Telegram. Only one process should poll a given token. Telegram still handles the messages and uploaded files.

### Manual setup

From PowerShell in the repository root, run these commands once.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_local.py
```

Start the bot with `.\.venv\Scripts\python.exe -m flashcards`. On macOS or Linux use `python3.12` to create the environment and `.venv/bin/python` for subsequent commands.

Alternatively, copy `.env.example` to `.env` and set `BOT_TOKEN`. To skip code pairing on a new database, set `OWNER_ID` to your own numeric Telegram user ID. Leave it empty if unsure. A conflicting ID on a paired database stops startup. Group messages and other users are ignored.

### Optional Docker setup

Create `.env` as described above. Run `docker compose up --build` from the project directory. Keep the pairing code in the startup log private. The database is mounted from `./data`. Use `docker compose down` to stop the container. Docker timestamps follow the container's local time zone, usually UTC.

## Your first five minutes

1. Select **Create your first domain** and type any name. Select **New deck**, then name the deck. Opening a deck makes it the current one.
2. Tap **Add card**. Send the phrase, then its definition. Pick a difficulty from **1** (easiest) to **5** (hardest). The default is **3**.
3. Tap **Edit** on the saved card to add an example, tags, notes, one HTTP(S) link, and one optional Telegram attachment. You can replace or clear each. Photos, videos, audio, voice notes, animations, and documents are supported.
4. Add a few more cards. Choose **Study deck**, then **Start session**. Try **Show answer** and rate your recall.
5. Open **Study → Change decks or domain** to combine decks across subjects, select a whole domain, or choose the entire library. **Save preset** keeps this configuration for one-tap use from **Presets**.

For quick entry, send `/add to keep track of | To follow progress over time | 2`. The last part is optional. Use interactive entry for text containing a vertical bar.

| Command | What it opens |
| --- | --- |
| `/start` or `/cancel` | Home, leaving the current session or prompt |
| `/library` | Domains, decks, cards, and the archive |
| `/add` | A new card in the current deck |
| `/study` | Session settings |
| `/search` | Case-insensitive search across decks and archived cards |
| `/stats` | Activity, recall, and per-domain and per-deck progress |
| `/import` or `/export` | CSV and Excel transfer |
| `/help` | A short guide |

Use the latest keyboard. Earlier buttons expire to prevent accidental double grading. Archive hides a card from regular practice. Restore it from **Library → Archive**. Deletion requires confirmation and is permanent. Move a card through **Edit → Move to deck**. Domains and decks can be renamed, and empty ones can be deleted.

## Study settings

| Control | Choices |
| --- | --- |
| Scope | Current deck, selected decks, one domain, or all cards |
| Count | 1–10,000 or 0 for all matches |
| Order | Shuffle or creation order. Unshuffled due reviews come first in due-date order, followed by new cards |
| Difficulty | Any combination of manual levels 1–5 |
| Timer | Off or 5–3,600 seconds per question. Pause stops the clock. A timeout counts as Forgot |
| Direction | Phrase to definition, reverse, or a random direction per card |
| Selection | All, due including unscheduled cards, never reviewed, or latest grade Forgot |
| Scheduling | Update FSRS or practice without changing due dates |
| Archived | Excluded by default. Enable to include them alongside active cards |

**Classic** reveals the answer and lets you choose Forgot, Hard, Good, or Easy. **Multiple choice** draws up to three distinct distractors from the chosen scope. It falls back to Classic if no suitable alternative fits. **Written** compares your message with the stored answer, ignoring case and extra whitespace. Use Show answer for self-assessment if wording can vary. **Mixed** picks a mode per card. All modes support reverse direction.

A correct automatic answer counts as Good. A mismatch counts as Forgot. Skipping leaves the card unchanged. The summary shows grades, recall, time spent answering, and a shortcut to repeat mistakes. Only graded answers count toward recall. Each grade is saved immediately. Restarting clears unfinished sessions and unsaved form input.

**Due now** reviews all active due and unscheduled cards across the library. Each session visits its selected cards once. The FSRS scheduler stores the memory state separately from your 1–5 difficulty. Disabling FSRS still records history and the latest grade. Cards without a schedule remain available in Due now. Statistics use local calendar days. Archived cards retain their history. Deleting a card keeps anonymous review totals in the overall statistics.

## Import, export, and backups

Use **Export** for a complete column template or try [two optional sample cards](examples/cards.csv) after selecting a deck. No samples are installed automatically.

- Send a UTF-8 comma-separated CSV or an XLSX workbook with a header row. The first worksheet is read. Use plain values. Imports accept up to 5 MB and 10,000 data rows.
- Required columns are `phrase` and `definition`. Add `domain` and `deck` to create the named collections during import. Without them the current deck is used.
- Optional columns are `difficulty`, `example`, `tags`, `notes`, `link`, `archived` (0 or 1), `media_type`, and `file_id`.
- Confirm the preview to save. A failed import rolls back the batch. Exact phrase and definition duplicates in the same deck are skipped. Imports never overwrite existing cards.
- Limits in characters are 48 for names, 500 for phrases, 1,400 for definitions, 350 each for examples and notes, 120 for tags, and 500 for links.
- Exports include archived cards and Telegram media references. File IDs depend on the originating bot. The underlying media files, review history, scheduling state, and presets are outside the spreadsheet.

**For a full backup**, stop the bot and copy `data/cards.sqlite3` somewhere private. Restore it while the bot is stopped. This includes the paired account, library, statistics, and presets. Protect both the database and `.env`. Neither belongs in Git.

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
```

Tests use temporary databases and simulated Telegram updates. No token is needed.

| Path | Responsibility |
| --- | --- |
| `flashcards/__main__.py`, `telegram.py` | aiogram long polling, owner pairing, keyboard validation, timers, attachments |
| `app.py`, `views.py`, `library.py` | Navigation, input validation, library management, statistics |
| `study.py`, `trainer.py` | Question generation, FSRS grading, filtering, session controls |
| `transfer.py` | CSV and XLSX import and export |
| `database.py`, `migrations/` | SQLAlchemy models and automatic Alembic upgrades |

The SQLite schema links domains to decks, decks to cards, and cards to reviews. The single profile remembers the owner and current deck. Presets store settings and scope IDs. The bot applies pending migrations at startup.

If startup fails, check `.env`, network access, and whether another instance is polling the same bot. If a pairing code expires after a restart, use the new console message. If a Telegram file is unavailable, replace it through Edit. After updating dependencies, reinstall `requirements.txt` in the same virtual environment.

## Roadmap

Possible later additions include optional AI-assisted card creation, recurring review reminders, and cloze practice. The current version works without AI.
