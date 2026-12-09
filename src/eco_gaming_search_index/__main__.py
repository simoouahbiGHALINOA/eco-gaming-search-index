"""Command-line interface for game, session, and gameplay-event search."""

import argparse
import json
import sys
from collections.abc import Sequence

from . import EcoGamingSearchIndexStore


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="gaming-search.sqlite3", help="SQLite database path")
    commands = parser.add_subparsers(dest="command", required=True)

    game = commands.add_parser("add-game", help="add or update a game")
    game.add_argument("--id", required=True)
    game.add_argument("--title", required=True)
    game.add_argument("--genre", required=True)
    game.add_argument("--platform", required=True)
    game.add_argument("--description", default="")
    game.add_argument("--release-year", type=int)

    session = commands.add_parser("add-session", help="add or update a player session")
    session.add_argument("--id", required=True)
    session.add_argument("--game-id", required=True)
    session.add_argument("--player", required=True)
    session.add_argument("--status", default="active", choices=("abandoned", "active", "completed"))

    event = commands.add_parser("add-event", help="add or update a gameplay event")
    event.add_argument("--id", required=True)
    event.add_argument("--session-id", required=True)
    event.add_argument("--type", required=True)
    event.add_argument("--details", default="")

    search = commands.add_parser("search", help="search games, sessions, and events")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=20)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    store = EcoGamingSearchIndexStore(args.db)
    try:
        if args.command == "add-game":
            result = store.add_game(
                args.id,
                args.title,
                args.genre,
                args.platform,
                description=args.description,
                release_year=args.release_year,
            )
        elif args.command == "add-session":
            result = store.add_session(
                args.id, args.game_id, args.player, status=args.status
            )
        elif args.command == "add-event":
            result = store.add_event(
                args.id,
                args.session_id,
                args.type,
                details=args.details,
            )
        else:
            result = store.search(args.query, limit=args.limit)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
