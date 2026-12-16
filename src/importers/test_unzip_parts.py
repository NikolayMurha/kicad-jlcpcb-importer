"""Regression tests for atomic parts database installation."""

from __future__ import annotations

from contextlib import closing
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from src.core.database_compat import IncompatibleDatabase, check_download
from src.core.part_search import SEARCH_COLUMNS

from src.importers.unzip_parts import _replace_database, install_parts_database


def _make_database(path: Path, marker: str) -> None:
    with closing(sqlite3.connect(path)) as connection:
        columns = ", ".join(f'"{c}"' for c in (*SEARCH_COLUMNS, "Second Category", "Datasheet"))
        connection.execute(f"CREATE VIRTUAL TABLE parts USING fts5({columns})")
        connection.execute("INSERT INTO parts([LCSC Part]) VALUES (?)", (marker,))
        connection.execute("CREATE TABLE meta(filename, size, partcount, date, last_update)")
        connection.execute("INSERT INTO meta(filename) VALUES (?)", (marker,))
        connection.execute("CREATE TABLE categories([First Category], [Second Category])")
        connection.commit()


def _split_archive(directory: Path, database: Path, chunk_size: int = 97) -> list[Path]:
    archive = directory / "source.zip"
    with ZipFile(archive, "w") as output:
        output.write(database, arcname="parts-fts5.db")
    chunks = []
    with archive.open("rb") as source:
        index = 1
        while data := source.read(chunk_size):
            chunk = directory / f"parts-fts5.db.zip.{index:03d}"
            chunk.write_bytes(data)
            chunks.append(chunk)
            index += 1
    archive.unlink()
    return chunks


class InstallPartsDatabaseTests(unittest.TestCase):
    def test_download_compatibility(self):
        request = Mock()
        response = request.get.return_value
        response.configure_mock(status_code=404)
        check_download(request, "https://example.invalid/")
        response.configure_mock(status_code=200)
        for info in (
            {"generated_at": "2026-12-16", "parts_count": 100},
            {"schema_version": 1},
        ):
            response.json.configure_mock(return_value=info)
            check_download(request, "https://example.invalid/")
        response.json.configure_mock(return_value={"schema_version": 2})
        with self.assertRaisesRegex(IncompatibleDatabase, "Update the plugin"):
            check_download(request, "https://example.invalid/")
        with patch("src.core.database_compat.SUPPORTED_SCHEMAS", {1, 2}):
            check_download(request, "https://example.invalid/")
        for invalid in ({}, [], {"schema_version": True}, {"schema_version": 0}):
            response.json.configure_mock(return_value=invalid)
            with self.assertRaises(ValueError):
                check_download(request, "https://example.invalid/")

    def test_incompatible_archive_preserves_current_database(self):
        for schema in (0, 2):
            with self.subTest(schema=schema), tempfile.TemporaryDirectory() as raw_dir:
                directory = Path(raw_dir)
                current = directory / "parts-fts5.db"
                replacement = directory / "replacement.db"
                _make_database(current, "old")
                original = current.read_bytes()
                _make_database(replacement, "new")
                with closing(sqlite3.connect(replacement)) as db:
                    db.execute(f"PRAGMA user_version = {schema}")
                    if not schema:
                        db.execute("CREATE TABLE build_meta(key, value)")
                        db.execute("INSERT INTO build_meta VALUES ('output_schema', 'unknown')")
                    db.commit()
                _split_archive(directory, replacement, 4096)
                with self.assertRaisesRegex(IncompatibleDatabase, "Update the plugin"):
                    install_parts_database(directory)
                self.assertEqual(current.read_bytes(), original)

    def test_replace_retries_transient_windows_file_lock(self) -> None:
        calls = []
        sleeps = []

        def replace(source: Path, destination: Path) -> None:
            calls.append((source, destination))
            if len(calls) < 3:
                raise PermissionError("sharing violation")

        source = Path("source.db")
        destination = Path("parts-fts5.db")
        _replace_database(
            source,
            destination,
            replace=replace,
            sleep=sleeps.append,
        )

        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [0.05, 0.1])

    def test_replaces_only_after_valid_archive(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            directory = Path(raw_dir)
            current = directory / "parts-fts5.db"
            replacement = directory / "replacement.db"
            _make_database(current, "old")
            _make_database(replacement, "new")
            chunks = _split_archive(directory, replacement)

            installed = install_parts_database(directory)

            self.assertEqual(installed, current)
            with closing(sqlite3.connect(current)) as connection:
                self.assertEqual(connection.execute("SELECT filename FROM meta").fetchone()[0], "new")
            self.assertTrue(all(not chunk.exists() for chunk in chunks))

    def test_invalid_archive_preserves_current_database_and_chunks(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            directory = Path(raw_dir)
            current = directory / "parts-fts5.db"
            _make_database(current, "old")
            chunk = directory / "parts-fts5.db.zip.001"
            chunk.write_bytes(b"not a zip")

            with self.assertRaises(ValueError):
                install_parts_database(directory)

            with closing(sqlite3.connect(current)) as connection:
                self.assertEqual(connection.execute("SELECT filename FROM meta").fetchone()[0], "old")
            self.assertTrue(chunk.exists())


if __name__ == "__main__":
    unittest.main()
