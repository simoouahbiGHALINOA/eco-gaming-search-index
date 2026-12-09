# ECO Gaming Search Index

A local SQLite search service for game catalogs, player sessions, and gameplay events. It maintains a persistent inverted token index and ranks game titles, player names, and event types above descriptive and metadata matches.

## Requirements

- Python 3.11+
- SQLite (the Python standard library `sqlite3` module)

## Install and validate

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e '.[dev]'
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\ruff check .
.venv\Scripts\python -m compileall -q src tests
.venv\Scripts\python -m pip wheel --no-deps . -w build
```

## CLI

The database is retained at the path passed to `--db` (default: `gaming-search.sqlite3`).

```powershell
python -m eco_gaming_search_index --db games.sqlite3 add-game --id game-01 --title "Moon Harbor" --genre adventure --platform PC --release-year 2024
python -m eco_gaming_search_index --db games.sqlite3 add-session --id session-01 --game-id game-01 --player HarborRunner
python -m eco_gaming_search_index --db games.sqlite3 add-event --id event-01 --session-id session-01 --type "boss-defeated" --details "Harbor gate opened"
python -m eco_gaming_search_index --db games.sqlite3 search harbor
```

CLI output is JSON. Invalid game metadata, session states, timestamps, unknown relationships, and invalid search limits are rejected.

## Python API

```python
from eco_gaming_search_index import EcoGamingSearchIndexStore

index = EcoGamingSearchIndexStore("games.sqlite3")
index.add_game("game-01", "Moon Harbor", "adventure", "PC")
index.add_session("session-01", "game-01", "HarborRunner")
index.add_event("event-01", "session-01", "boss-defeated", details="Harbor gate opened")
for match in index.search("harbor"):
    print(match["entity_type"], match["title"], match["score"])
```

Search returns matching games, sessions, and events ranked by weighted token frequency. Results include `entity_type`, `entity_id`, `title`, `description`, `score`, and `matched_terms`; the result limit is 1–100.

## Architecture

See [`docs/architecture.md`](docs/architecture.md) for the relational schema, index update strategy, ranking, and validation rules.
