"""CLI regression tests with synthetic sources."""

import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing


SCRIPT = Path(__file__).resolve().parents[1] / "import_history.py"
HEADER = "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR"
MATCH = "E0,05/08/2022,15:00,Test Home,Test Away,2,1,H"


class ImportHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.database = self.directory / "history.sqlite3"
        self.manifest = self.directory / "manifest.json"
        self.sources = []

    def add_source(self, name, season, header, *rows):
        path = self.directory / name
        data = ("\r\n".join([header, *rows]) + "\r\n").encode("utf-8-sig")
        path.write_bytes(data)
        self.sources.append(dict(filename=name, season=season, league="E0", drive_file_id=name,
                                 drive_url=f"https://example.invalid/{name}", bytes=len(data),
                                 sha256=hashlib.sha256(data).hexdigest(), rows=len(rows),
                                 columns=len(header.split(","))))
        return path

    def run_import(self):
        self.manifest.write_text(json.dumps(dict(provider="Synthetic",
                                                verification_report="Synthetic manifest",
                                                files=self.sources)), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), "--manifest", str(self.manifest),
                               "--csv-dir", str(self.directory), "--database", str(self.database)],
                              capture_output=True, text=True, check=False)

    def test_rerun_preserves_database(self):
        self.add_source("a.csv", "2022-23", HEADER, MATCH)
        first = self.run_import()
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.database.read_bytes()
        rerun = self.run_import()
        self.assertEqual(rerun.returncode, 0, rerun.stderr)
        self.assertEqual(json.loads(rerun.stdout)["sources"][0]["status"], "already_imported")
        self.assertEqual(self.database.read_bytes(), before)

    def test_same_size_tampering_is_rejected(self):
        path = self.add_source("a.csv", "2022-23", HEADER, MATCH)
        path.write_bytes(path.read_bytes().replace(b"Test Home", b"Test Fake"))
        result = self.run_import()
        self.assertEqual(result.returncode, 1)
        self.assertIn("SHA-256 differs", result.stderr)
        self.assertFalse(self.database.exists())

    def test_missing_required_column_is_rejected(self):
        self.add_source("a.csv", "2022-23", HEADER.removesuffix(",FTR"), MATCH.removesuffix(",H"))
        result = self.run_import()
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid or unexpected header", result.stderr)
        self.assertFalse(self.database.exists())

    def test_short_row_is_rejected(self):
        self.add_source("a.csv", "2022-23", HEADER, MATCH.removesuffix(",H"))
        result = self.run_import()
        self.assertEqual(result.returncode, 1)
        self.assertIn("record 1: unexpected column count", result.stderr)
        self.assertFalse(self.database.exists())

    def test_season_specific_columns_keep_order_values_and_blanks(self):
        self.add_source("a.csv", "2022-23", HEADER + ",HS,B365H", MATCH + ",,2.10")
        self.add_source("b.csv", "2023-24", HEADER + ",BFECH",
                        MATCH.replace("2022", "2023") + ",2.50")
        result = self.run_import()
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.database)) as db:
            fields = db.execute("""
                SELECT season, ordinal, name, category, raw_value
                FROM match_fields WHERE ordinal > 8 ORDER BY season, ordinal
            """).fetchall()
        self.assertEqual(fields, [
            ("2022-23", 9, "HS", "match_stat", ""),
            ("2022-23", 10, "B365H", "betting_market", "2.10"),
            ("2023-24", 9, "BFECH", "betting_market", "2.50"),
        ])

    def test_duplicate_fixture_is_rejected(self):
        self.add_source("a.csv", "2022-23", HEADER, MATCH,
                        MATCH.replace("05/08", "06/08").replace("Test Home", " test home "))
        result = self.run_import()
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate ordered fixture", result.stderr)
        self.assertFalse(self.database.exists())

    def test_batch_rolls_back_on_database_conflict(self):
        self.add_source("a.csv", "2022-23", HEADER, MATCH)
        self.add_source("b.csv", "2022-23", HEADER, MATCH.replace("Test Home", "Other Home"))
        result = self.run_import()
        self.assertEqual(result.returncode, 1)
        self.assertIn("UNIQUE constraint failed", result.stderr)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sqlite_schema").fetchone(), (0,))


if __name__ == "__main__":
    unittest.main()
