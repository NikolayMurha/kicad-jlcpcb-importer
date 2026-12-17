"""Tests for the local database update reminder."""

from datetime import date
import os
from pathlib import Path
import tempfile
import unittest

from src.core.database_age import stale_install_date
from src.importers.test_unzip_parts import _make_database, _split_archive
from src.importers.unzip_parts import install_parts_database


class DatabaseAgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.database = self.directory / "parts-fts5.db"
        _make_database(self.database, "2020-01-01")
        self.installed = 1600000000
        os.utime(self.database, (self.installed, self.installed))

    def test_only_after_seven_full_days(self):
        boundary = self.installed + 7 * 86400
        self.assertIsNone(stale_install_date(str(self.database), now=boundary))
        self.assertEqual(
            stale_install_date(str(self.database), now=boundary + 1),
            date.fromtimestamp(self.installed),
        )

    def test_reinstall_same_build_clears_reminder(self):
        self.assertIsNotNone(stale_install_date(str(self.database)))
        _split_archive(self.directory, self.database, chunk_size=65536)
        install_parts_database(self.directory)
        self.assertIsNone(stale_install_date(str(self.database)))

    def test_failed_install_preserves_reminder(self):
        (self.directory / "parts-fts5.db.zip.001").write_bytes(b"bad zip")
        with self.assertRaises(ValueError):
            install_parts_database(self.directory)
        self.assertEqual(stale_install_date(str(self.database)), date.fromtimestamp(self.installed))

    def test_missing_database_has_no_reminder(self):
        self.assertIsNone(stale_install_date(str(self.directory / "missing.db")))
