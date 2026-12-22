"""Atomic generation and packaging of the plugin's FTS5 parts database."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from .db_normalize import normalize_part
from .db_source import SourceDatabase
from .parametric import build_index, validate_index
from .progress import report, stage


SCHEMA_VERSION = 1

PART_COLUMNS = (
    "LCSC Part",
    "First Category",
    "Second Category",
    "MFR.Part",
    "Package",
    "Solder Joint",
    "Manufacturer",
    "Library Type",
    "Description",
    "Datasheet",
    "Price",
    "Stock",
    "Attributes",
)


class OutputValidationError(RuntimeError):
    """Raised when a generated database fails its final checks."""


class PartsDatabaseBuilder:
    """Generate a backwards-compatible database without risking the old file."""

    def __init__(
        self,
        source_path: Path | str,
        output_path: Path | str,
        include_not_present: bool = False,
        deep_validation: bool = False,
        batch_size: int = 10_000,
        *,
        legacy_pages: bool = False,
    ):
        if legacy_pages and include_not_present:
            raise ValueError("Legacy Pages must exclude archived parts")
        self.source = SourceDatabase(source_path, include_not_present)
        self.legacy_pages = legacy_pages
        self.output_path = Path(output_path)
        self.deep_validation = deep_validation
        self.batch_size = batch_size

    @staticmethod
    def _create_tables(connection: sqlite3.Connection) -> None:
        connection.execute(
            """
            CREATE VIRTUAL TABLE parts USING fts5 (
                'LCSC Part',
                'First Category',
                'Second Category',
                'MFR.Part',
                'Package',
                'Solder Joint' unindexed,
                'Manufacturer',
                'Library Type',
                'Description',
                'Datasheet' unindexed,
                'Price' unindexed,
                'Stock' unindexed,
                'Attributes' unindexed,
                tokenize='trigram'
            )
            """
        )
        connection.execute(
            "CREATE TABLE mapping ('footprint', 'value', 'LCSC')"
        )
        connection.execute(
            """
            CREATE TABLE meta (
                'filename', 'size', 'partcount', 'date', 'last_update'
            )
            """
        )
        connection.execute(
            "CREATE TABLE categories ('First Category', 'Second Category')"
        )
        connection.execute(
            "CREATE TABLE build_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )

    def _populate(self, connection: sqlite3.Connection) -> int:
        expected = self.source.count_parts()
        count = 0
        next_report = 100_000
        batch = []
        source_parts = self.source.iter_parts(group_similar=self.legacy_pages)
        try:
            for source_part in source_parts:
                batch.append(normalize_part(source_part).as_tuple())
                if len(batch) >= self.batch_size:
                    connection.executemany(
                        "INSERT INTO parts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        batch,
                    )
                    count += len(batch)
                    batch.clear()
                    if count >= next_report:
                        report(f"Converted {count:,}/{expected:,} parts ({count / expected:.1%})")
                        next_report = count + 100_000
        finally:
            source_parts.close()
        if batch:
            connection.executemany(
                "INSERT INTO parts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                batch,
            )
            count += len(batch)
        if count != expected:
            raise OutputValidationError(
                f"Source count changed during generation: expected {expected}, wrote {count}"
            )
        report(f"Converted {count:,}/{expected:,} parts")
        return count

    def _finalize(self, connection: sqlite3.Connection, part_count: int) -> None:
        with stage("Build category list"):
            connection.execute(
                """
                INSERT INTO categories
                SELECT DISTINCT "First Category", "Second Category"
                FROM parts
                ORDER BY UPPER("First Category"), UPPER("Second Category")
                """
            )
        with stage("Optimize FTS5 search index"):
            connection.execute("INSERT INTO parts(parts) VALUES('optimize')")
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        generated = datetime.now(timezone.utc).replace(tzinfo=None)
        connection.execute(
            "INSERT INTO meta VALUES (?, ?, ?, ?, ?)",
            (
                "cache.sqlite3",
                0,
                part_count,
                generated.date().isoformat(),
                generated.isoformat(),
            ),
        )
        build_meta = {
            "source_format": self.source.format,
            "output_schema": "parts-fts5-v1+attributes",
            "attribute_policy": "lcsc-if-present-else-jlc",
            "attribute_normalization": "2",
            "source_part_count": str(part_count),
            "validation": "deep" if self.deep_validation else "fast",
        }
        connection.executemany(
            "INSERT INTO build_meta VALUES (?, ?)", build_meta.items()
        )
        if not self.legacy_pages:
            build_index(connection, part_count)
        with stage("Commit plugin database"):
            connection.commit()

    @staticmethod
    def validate(
        path: Path | str,
        expected_count: int | None = None,
        deep: bool = False,
    ) -> None:
        """Validate the output contract, optionally scanning the whole database."""

        path = Path(path)
        uri = f"{path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            columns = tuple(
                row[1] for row in connection.execute("PRAGMA table_info(parts)")
            )
            if columns != PART_COLUMNS:
                raise OutputValidationError(
                    f"Unexpected parts schema: {columns!r}"
                )
            meta_rows = connection.execute("SELECT partcount FROM meta").fetchall()
            if len(meta_rows) != 1:
                raise OutputValidationError("Generated database has invalid meta table")
            stored_count = int(meta_rows[0][0])
            if expected_count is not None and stored_count != expected_count:
                raise OutputValidationError(
                    "Unexpected metadata part count: "
                    f"expected {expected_count}, got {stored_count}"
                )
            sample = connection.execute(
                'SELECT json_valid("Attributes") FROM parts LIMIT 1'
            ).fetchone()
            if sample is not None and sample[0] != 1:
                raise OutputValidationError(
                    "Generated database has an invalid sample Attributes value"
                )
            if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='build_meta'").fetchone():
                validate_index(connection, stored_count, deep)
            if deep:
                with stage("SQLite integrity check of plugin database"):
                    integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
                    if integrity != "ok":
                        raise OutputValidationError(
                            f"SQLite integrity check failed: {integrity}"
                        )
                with stage("Verify part count"):
                    count = int(
                        connection.execute("SELECT count(*) FROM parts").fetchone()[0]
                    )
                    if expected_count is not None and count != expected_count:
                        raise OutputValidationError(
                            f"Unexpected part count: expected {expected_count}, got {count}"
                        )
                with stage("Validate all component attributes"):
                    invalid_json = int(
                        connection.execute(
                            'SELECT count(*) FROM parts '
                            'WHERE NOT json_valid("Attributes")'
                        ).fetchone()[0]
                    )
                if invalid_json:
                    raise OutputValidationError(
                        "Generated database has "
                        f"{invalid_json} invalid Attributes values"
                    )

    def build(self) -> int:
        """Build to a sibling temporary file and atomically replace on success."""

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        fd, raw_temp_path = tempfile.mkstemp(
            prefix=f".{self.output_path.name}.",
            suffix=".tmp",
            dir=self.output_path.parent,
        )
        os.close(fd)
        temp_path = Path(raw_temp_path)
        temp_path.unlink()
        try:
            with closing(sqlite3.connect(temp_path)) as connection:
                self._create_tables(connection)
                with stage("Convert parts and build FTS5 index", output=temp_path):
                    part_count = self._populate(connection)
                self._finalize(connection, part_count)
            size = temp_path.stat().st_size
            with closing(sqlite3.connect(temp_path)) as connection:
                connection.execute("UPDATE meta SET size = ?", (size,))
                connection.commit()
            self.validate(temp_path, part_count, deep=self.deep_validation)
            os.replace(temp_path, self.output_path)
            return part_count
        finally:
            if temp_path.exists():
                temp_path.unlink()


def _publication_info(path: Path) -> dict:
    """Keep the root download compatible with clients that ignore JSON."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        schema = db.execute("PRAGMA user_version").fetchone()[0]
        metadata = dict(db.execute("SELECT key, value FROM build_meta"))
        if (
            schema != 1
            or metadata.get("output_schema") != "parts-fts5-v1+attributes"
        ):
            raise OutputValidationError("Root downloads must remain compatible with v1")
        updated, count, size = db.execute(
            "SELECT last_update, partcount, size FROM meta"
        ).fetchone()
        return {
            "schema_version": schema,
            "generated_at": updated + "Z",
            "parts_count": count,
            "database_size": size,
            "source": "yaqwsx/jlcparts",
        }


def package_database(
    output_path: Path | str,
    chunk_num_path: Path | str,
    chunk_size: int = 80_000_000,
    cleanup: bool = True,
    deep_validation: bool = False,
    compression_level: int = 6,
) -> int:
    """Create validated split ZIP chunks and publish the manifest last."""

    output_path = Path(output_path)
    chunk_num_path = Path(chunk_num_path)
    info = _publication_info(output_path)
    info_path = chunk_num_path.with_name("database-info.json")
    info_temp = info_path.with_suffix(".json.tmp")
    zip_path = Path(f"{output_path}.zip")
    staged_zip = Path(f"{zip_path}.tmp")
    staged_chunks: list[tuple[Path, Path]] = []
    try:
        with stage("Compress plugin database", output=staged_zip):
            with ZipFile(staged_zip, "w", ZIP_DEFLATED, compresslevel=compression_level) as archive:
                archive.write(output_path, arcname=output_path.name)
        with stage("Verify plugin ZIP contents and CRC"):
            with ZipFile(staged_zip, "r") as archive:
                members = archive.infolist()
                if (
                    len(members) != 1
                    or members[0].filename != output_path.name
                    or members[0].file_size != output_path.stat().st_size
                ):
                    raise OutputValidationError(
                        "Generated ZIP archive has unexpected contents"
                    )
                if deep_validation and archive.testzip() is not None:
                    raise OutputValidationError("Generated ZIP archive failed validation")

        with stage("Split plugin ZIP into download chunks"):
            with staged_zip.open("rb") as source:
                index = 1
                while data := source.read(chunk_size):
                    final = Path(f"{zip_path}.{index:03d}")
                    staged = Path(f"{final}.tmp")
                    staged.write_bytes(data)
                    staged_chunks.append((staged, final))
                    index += 1

        for staged, final in staged_chunks:
            os.replace(staged, final)

        keep = {final for _, final in staged_chunks}
        for old_chunk in output_path.parent.glob(f"{zip_path.name}.[0-9][0-9][0-9]"):
            if old_chunk not in keep:
                old_chunk.unlink()

        info_temp.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        os.replace(info_temp, info_path)
        manifest_temp = Path(f"{chunk_num_path}.tmp")
        manifest_temp.write_text(str(len(staged_chunks)), encoding="utf-8")
        os.replace(manifest_temp, chunk_num_path)

        if cleanup:
            staged_zip.unlink()
            output_path.unlink()
        else:
            os.replace(staged_zip, zip_path)
        return len(staged_chunks)
    finally:
        info_temp.unlink(missing_ok=True)
        if staged_zip.exists():
            staged_zip.unlink()
        for staged, _ in staged_chunks:
            if staged.exists():
                staged.unlink()
