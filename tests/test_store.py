import contextlib
import io
import unittest
from pathlib import Path

from eco_gaming_search_index import EcoGamingSearchIndexStore
from eco_gaming_search_index.__main__ import main


class GamingSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = Path(__file__).with_name("test_gaming.sqlite3")
        self.database.unlink(missing_ok=True)
        self.store = EcoGamingSearchIndexStore(self.database)

    def tearDown(self) -> None:
        self.database.unlink(missing_ok=True)

    def test_title_hits_rank_above_keyword_hits(self) -> None:
        self.store.add_game("game-1", "Star Sailor", "adventure", "PC")
        self.store.add_game("game-2", "Garden Quest", "adventure", "Star Sailor")

        results = self.store.search("star sailor")

        self.assertEqual(["game-1", "game-2"], [result["entity_id"] for result in results])
        self.assertGreater(results[0]["score"], results[1]["score"])

    def test_search_covers_games_sessions_and_events(self) -> None:
        self.store.add_game("game-1", "Moon Harbor", "adventure", "PC")
        self.store.add_session("session-1", "game-1", "HarborRunner")
        self.store.add_event(
            "event-1", "session-1", "boss-defeated", details="Harbor gate opened"
        )

        self.assertEqual(
            {"game", "session", "event"},
            {result["entity_type"] for result in self.store.search("harbor")},
        )

    def test_updates_replace_old_index_terms(self) -> None:
        self.store.add_game("game-1", "Old Horizon", "racing", "PC")
        self.store.add_session("session-1", "game-1", "OldPilot")
        self.store.add_event("event-1", "session-1", "lap-completed")
        self.store.add_game("game-1", "New Horizon", "racing", "PC")
        self.store.add_session("session-1", "game-1", "NewPilot")

        self.assertEqual([], self.store.search("old"))
        self.assertEqual(
            {"session", "event"},
            {result["entity_type"] for result in self.store.search("newpilot")},
        )
        self.assertEqual(
            {"game", "session", "event"},
            {result["entity_type"] for result in self.store.search("new")},
        )

    def test_input_validation_and_relationships(self) -> None:
        with self.assertRaises(ValueError):
            self.store.add_session("session-1", "missing", "Player")
        with self.assertRaises(ValueError):
            self.store.add_event("event-1", "missing", "joined")
        with self.assertRaises(ValueError):
            self.store.add_game("game-1", "Title", "genre", "PC", release_year=True)
        with self.assertRaises(ValueError):
            self.store.add_game("game-1", "Title", "genre", "PC", release_year=1800)
        with self.assertRaises(ValueError):
            self.store.add_session("session-1", "game-1", "Player", status="paused")
        with self.assertRaises(ValueError):
            self.store.add_event("event-1", "session-1", "joined", occurred_at="later")
        with self.assertRaises(ValueError):
            self.store.search("!!!")
        with self.assertRaises(ValueError):
            self.store.search("game", limit=101)

    def test_cli_writes_and_searches_persistent_database(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main(
                [
                    "--db",
                    str(self.database),
                    "add-game",
                    "--id",
                    "game-cli",
                    "--title",
                    "CLI Orbit",
                    "--genre",
                    "arcade",
                    "--platform",
                    "PC",
                ]
            )
        self.assertEqual(0, status)
        self.assertIn("game-cli", output.getvalue())

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main(["--db", str(self.database), "search", "orbit"])
        self.assertEqual(0, status)
        self.assertIn("game-cli", output.getvalue())


if __name__ == "__main__":
    unittest.main()
