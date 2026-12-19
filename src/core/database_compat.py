"""Compatibility checks shared by catalog downloads and local startup."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3

from .part_search import SEARCH_COLUMNS


SUPPORTED_SCHEMAS = {1}
LEGACY_SCHEMA = "parts-fts5-v1+attributes"


class IncompatibleDatabase(ValueError):
    """A newer plugin is required to open this catalog."""


def check_compatibility(schema: int) -> None:
    if type(schema) is not int or schema < 1:
        raise ValueError("Invalid database schema version")
    if schema not in SUPPORTED_SCHEMAS:
        supported = ", ".join(map(str, sorted(SUPPORTED_SCHEMAS)))
        raise IncompatibleDatabase(
            f"This version of JLCPCB Importer does not support database schema {schema}. "
            f"Supported schemas: {supported}. Update the plugin to use this database."
        )


def check_download(request, base_url: str) -> dict | None:
    """Legacy publishers have no JSON file or only build statistics."""
    response = request.get(base_url + "database-info.json", timeout=30)
    if response.status_code == 404:
        return
    response.raise_for_status()
    info = response.json()
    if not isinstance(info, dict):
        raise ValueError("Invalid database manifest")
    if "schema_version" not in info:
        if info.get("generated_at") and info.get("parts_count"):
            return
        raise ValueError("Missing database version information")
    check_compatibility(info["schema_version"])
    if "download_url" in info:
        return info
    return None


def has_parametric_index(db: sqlite3.Connection) -> bool:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='build_meta'").fetchone():
        return False
    return db.execute("SELECT value FROM build_meta WHERE key='parametric_schema'").fetchone() == ("1",)


def validate_database(path: Path) -> None:
    """Check the file independently of the manifest before any use or replacement."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        schema = db.execute("PRAGMA user_version").fetchone()[0]
        # SQLite returns zero for catalogs built before schema versioning.
        check_compatibility(schema or 1)
        if not schema and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='build_meta'"
        ).fetchone():
            marker = db.execute(
                "SELECT value FROM build_meta WHERE key='output_schema'"
            ).fetchone()
            if marker and marker[0] != LEGACY_SCHEMA:
                raise IncompatibleDatabase("Unsupported database format. Update the plugin.")

        required = {
            "parts": (*SEARCH_COLUMNS, "Second Category", "Datasheet"),
            "meta": ("filename", "size", "partcount", "date", "last_update"),
            "categories": ("First Category", "Second Category"),
        }
        for table, columns in required.items():
            actual = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
            if not set(columns).issubset(actual) or (
                table == "categories" and actual[:2] != list(columns)
            ):
                raise ValueError(f"Invalid database table {table}")
        # A plain table with matching columns cannot run the plugin's MATCH queries.
        db.execute("SELECT rowid FROM parts WHERE parts MATCH ? LIMIT 0", ("test",))
        if db.execute("SELECT count(*) FROM meta").fetchone()[0] != 1:
            raise ValueError("Invalid database metadata")
