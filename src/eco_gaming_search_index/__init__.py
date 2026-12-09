"""SQLite-backed search for games, player sessions, and gameplay events."""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

__all__ = ["EcoGamingSearchIndexStore"]

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_SESSION_STATUSES = {"active", "abandoned", "completed"}
_WEIGHTS = {"title": 10, "description": 3, "keywords": 5}


def _text(value: object, field: str, *, maximum: int = 5000) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    result = value.strip()
    if not result:
        raise ValueError(f"{field} must not be empty")
    if len(result) > maximum:
        raise ValueError(f"{field} must be at most {maximum} characters")
    return result


def _optional_text(value: object, field: str, *, maximum: int = 5000) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    result = value.strip()
    if len(result) > maximum:
        raise ValueError(f"{field} must be at most {maximum} characters")
    return result


def _timestamp(value: str | None, field: str) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = _text(value, field, maximum=40)
    try:
        datetime.fromisoformat(result.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO 8601 date or timestamp") from exc
    return result


def _terms(value: str) -> Counter[str]:
    return Counter(token.casefold() for token in _TOKEN.findall(value))


class EcoGamingSearchIndexStore:
    """Persist validated game activity and search it by weighted token matches."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS games (
                    game_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    genre TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    description TEXT NOT NULL,
                    release_year INTEGER
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
                    player_name TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    details TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS search_documents (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    PRIMARY KEY (entity_type, entity_id)
                );
                CREATE TABLE IF NOT EXISTS search_terms (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    term TEXT NOT NULL,
                    title_frequency INTEGER NOT NULL,
                    description_frequency INTEGER NOT NULL,
                    keyword_frequency INTEGER NOT NULL,
                    PRIMARY KEY (entity_type, entity_id, term),
                    FOREIGN KEY (entity_type, entity_id)
                        REFERENCES search_documents(entity_type, entity_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS search_terms_term_idx ON search_terms(term);
                """
            )

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _index(
        connection: sqlite3.Connection,
        entity_type: str,
        entity_id: str,
        title: str,
        description: str,
        keywords: str,
    ) -> None:
        connection.execute(
            """INSERT INTO search_documents(entity_type, entity_id, title, description)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(entity_type, entity_id) DO UPDATE SET
                   title = excluded.title, description = excluded.description""",
            (entity_type, entity_id, title, description),
        )
        connection.execute(
            "DELETE FROM search_terms WHERE entity_type = ? AND entity_id = ?",
            (entity_type, entity_id),
        )
        title_terms = _terms(title)
        description_terms = _terms(description)
        keyword_terms = _terms(keywords)
        for term in title_terms.keys() | description_terms.keys() | keyword_terms.keys():
            connection.execute(
                """INSERT INTO search_terms
                   (entity_type, entity_id, term, title_frequency,
                    description_frequency, keyword_frequency)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    entity_type,
                    entity_id,
                    term,
                    title_terms[term],
                    description_terms[term],
                    keyword_terms[term],
                ),
            )

    @classmethod
    def _index_session(
        cls,
        connection: sqlite3.Connection,
        session_id: str,
        player_name: str,
        game_title: str,
        started_at: str,
        status: str,
    ) -> None:
        cls._index(
            connection,
            "session",
            session_id,
            player_name,
            game_title,
            f"{status} {started_at}",
        )

    @classmethod
    def _index_event(
        cls,
        connection: sqlite3.Connection,
        event_id: str,
        event_type: str,
        details: str,
        occurred_at: str,
        game_title: str,
        player_name: str,
    ) -> None:
        cls._index(
            connection,
            "event",
            event_id,
            event_type,
            details,
            f"{game_title} {player_name} {occurred_at}",
        )

    @classmethod
    def _reindex_session_events(
        cls, connection: sqlite3.Connection, session_id: str
    ) -> None:
        rows = connection.execute(
            """SELECT e.event_id, e.event_type, e.details, e.occurred_at,
                      g.title, s.player_name
               FROM events AS e
               JOIN sessions AS s ON s.session_id = e.session_id
               JOIN games AS g ON g.game_id = s.game_id
               WHERE s.session_id = ?""",
            (session_id,),
        ).fetchall()
        for row in rows:
            cls._index_event(
                connection,
                row["event_id"],
                row["event_type"],
                row["details"],
                row["occurred_at"],
                row["title"],
                row["player_name"],
            )

    def add_game(
        self,
        game_id: str,
        title: str,
        genre: str,
        platform: str,
        *,
        description: str = "",
        release_year: int | None = None,
    ) -> dict[str, object]:
        identifier = _text(game_id, "game_id", maximum=128)
        clean_title = _text(title, "title", maximum=200)
        clean_genre = _text(genre, "genre", maximum=80)
        clean_platform = _text(platform, "platform", maximum=80)
        clean_description = _optional_text(description, "description")
        if release_year is not None and (
            type(release_year) is not int
            or not 1950 <= release_year <= 2100
        ):
            raise ValueError("release_year must be an integer between 1950 and 2100")
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO games
                   (game_id, title, genre, platform, description, release_year)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(game_id) DO UPDATE SET title = excluded.title,
                       genre = excluded.genre, platform = excluded.platform,
                       description = excluded.description, release_year = excluded.release_year""",
                (
                    identifier,
                    clean_title,
                    clean_genre,
                    clean_platform,
                    clean_description,
                    release_year,
                ),
            )
            self._index(
                connection,
                "game",
                identifier,
                clean_title,
                clean_description,
                f"{clean_genre} {clean_platform} {release_year or ''}",
            )
            sessions = connection.execute(
                """SELECT session_id, player_name, started_at, status
                   FROM sessions WHERE game_id = ?""",
                (identifier,),
            ).fetchall()
            for session in sessions:
                self._index_session(
                    connection,
                    session["session_id"],
                    session["player_name"],
                    clean_title,
                    session["started_at"],
                    session["status"],
                )
                self._reindex_session_events(connection, session["session_id"])
        return {
            "game_id": identifier,
            "title": clean_title,
            "genre": clean_genre,
            "platform": clean_platform,
            "description": clean_description,
            "release_year": release_year,
        }

    def add_session(
        self,
        session_id: str,
        game_id: str,
        player_name: str,
        *,
        started_at: str | None = None,
        status: str = "active",
    ) -> dict[str, object]:
        identifier = _text(session_id, "session_id", maximum=128)
        game = _text(game_id, "game_id", maximum=128)
        player = _text(player_name, "player_name", maximum=120)
        clean_status = _text(status, "status", maximum=20).casefold()
        if clean_status not in _SESSION_STATUSES:
            raise ValueError(f"status must be one of {', '.join(sorted(_SESSION_STATUSES))}")
        timestamp = _timestamp(started_at, "started_at")
        with self._connect() as connection:
            game_row = connection.execute(
                "SELECT title FROM games WHERE game_id = ?", (game,)
            ).fetchone()
            if game_row is None:
                raise ValueError(f"game_id does not exist: {game}")
            connection.execute(
                """INSERT INTO sessions(session_id, game_id, player_name, started_at, status)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(session_id) DO UPDATE SET game_id = excluded.game_id,
                       player_name = excluded.player_name, started_at = excluded.started_at,
                       status = excluded.status""",
                (identifier, game, player, timestamp, clean_status),
            )
            self._index_session(
                connection,
                identifier,
                player,
                game_row["title"],
                timestamp,
                clean_status,
            )
            self._reindex_session_events(connection, identifier)
        return {
            "session_id": identifier,
            "game_id": game,
            "player_name": player,
            "started_at": timestamp,
            "status": clean_status,
        }

    def add_event(
        self,
        event_id: str,
        session_id: str,
        event_type: str,
        *,
        details: str = "",
        occurred_at: str | None = None,
    ) -> dict[str, object]:
        identifier = _text(event_id, "event_id", maximum=128)
        session = _text(session_id, "session_id", maximum=128)
        clean_type = _text(event_type, "event_type", maximum=100)
        clean_details = _optional_text(details, "details")
        timestamp = _timestamp(occurred_at, "occurred_at")
        with self._connect() as connection:
            context = connection.execute(
                """SELECT g.title, s.player_name FROM sessions AS s
                   JOIN games AS g ON g.game_id = s.game_id WHERE s.session_id = ?""",
                (session,),
            ).fetchone()
            if context is None:
                raise ValueError(f"session_id does not exist: {session}")
            connection.execute(
                """INSERT INTO events(event_id, session_id, event_type, details, occurred_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(event_id) DO UPDATE SET session_id = excluded.session_id,
                       event_type = excluded.event_type, details = excluded.details,
                       occurred_at = excluded.occurred_at""",
                (identifier, session, clean_type, clean_details, timestamp),
            )
            self._index_event(
                connection,
                identifier,
                clean_type,
                clean_details,
                timestamp,
                context["title"],
                context["player_name"],
            )
        return {
            "event_id": identifier,
            "session_id": session,
            "event_type": clean_type,
            "details": clean_details,
            "occurred_at": timestamp,
        }

    def search(self, query: str, *, limit: int = 20) -> list[dict[str, object]]:
        clean_query = _text(query, "query", maximum=200)
        terms = list(dict.fromkeys(token.casefold() for token in _TOKEN.findall(clean_query)))
        if not terms:
            raise ValueError("query must contain at least one searchable word")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        placeholders = ",".join("?" for _ in terms)
        weights = _WEIGHTS
        sql = f"""
            SELECT d.entity_type, d.entity_id, d.title, d.description,
                   SUM(st.title_frequency * {weights['title']}
                       + st.description_frequency * {weights['description']}
                       + st.keyword_frequency * {weights['keywords']}) AS score,
                   COUNT(DISTINCT st.term) AS matched_terms
            FROM search_terms AS st
            JOIN search_documents AS d
              ON d.entity_type = st.entity_type AND d.entity_id = st.entity_id
            WHERE st.term IN ({placeholders})
            GROUP BY d.entity_type, d.entity_id
            ORDER BY score DESC, matched_terms DESC, d.entity_type, d.title, d.entity_id
            LIMIT ?
        """
        with self._connect() as connection:
            rows = connection.execute(sql, (*terms, limit)).fetchall()
        return [
            {
                "entity_type": row["entity_type"],
                "entity_id": row["entity_id"],
                "title": row["title"],
                "description": row["description"],
                "score": row["score"],
                "matched_terms": row["matched_terms"],
            }
            for row in rows
        ]
