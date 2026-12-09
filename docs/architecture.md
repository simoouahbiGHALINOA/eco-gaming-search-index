# Architecture: Gaming Search Index

## Domain model

SQLite stores games (`games`), player sessions (`sessions`), and gameplay events (`events`). Foreign keys enforce session-to-game and event-to-session relationships. A game has genre, platform, optional release year, and descriptive text; a session tracks player, start time, and lifecycle state; an event records its type, details, and occurrence time. Insert operations update existing records by ID.

## Search index

Every searchable entity has one row in `search_documents`. `search_terms` stores one posting per entity/token, including the token frequencies in title, description, and metadata. Updating a domain record replaces its search document and postings in the same SQLite transaction, so removed words do not remain searchable.

Queries are Unicode-tokenized and case-insensitive. SQLite selects documents whose postings match any query token and calculates the weighted score:

`title frequency × 10 + description frequency × 3 + metadata frequency × 5`

For games the title is the game name; for sessions it is the player name; for events it is the event type. Related game and session context is indexed in descriptive/metadata fields. Results are ordered by score, number of matching terms, then stable entity fields. All data values are bound SQL parameters; only placeholder counts and fixed weights are interpolated into the query. A query must contain at least one word, and limits are restricted to 1–100.

## Validation and operations

The API rejects blank or oversized identifiers and text fields, invalid release years, unsupported session states, malformed ISO 8601 timestamps, and references to unknown games or sessions. SQLite foreign keys remain enabled for every connection as a second integrity boundary. Connections are short-lived and use the standard-library `sqlite3` module; the database path is supplied by the caller.

The command line exposes game, session, event, and search operations. Run tests, Ruff, `compileall`, and a wheel build as shown in the repository README. The Pages site is a static documentation overview generated from `docs/` and does not expose the local database.
