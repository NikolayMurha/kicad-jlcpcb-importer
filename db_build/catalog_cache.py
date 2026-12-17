"""Merge a verified source-db-v2 archive into a fresh upstream snapshot."""

from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from .db_source import SourceDatabase, SourceSchemaError
from .progress import report, stage


def _columns(db, schema, table):
    rows = db.execute(f"PRAGMA {schema}.table_info({table})").fetchall()
    if [r[1] for r in rows if r[5]] != ["lcsc"]:
        raise SourceSchemaError(f"Expected a unique lcsc key in {schema}.{table}")
    return [r[1] for r in rows]


def merge(current: Path, previous: Path, destination: Path) -> dict:
    """Keep current records and recover absent IDs, including LCSC enrichment."""
    with stage("Validate source schemas and count parts"):
        for source in (current, previous):
            if SourceDatabase(source).format != "source-db-v2":
                raise SourceSchemaError("Both snapshots must use source-db-v2")
        if not SourceDatabase(current).count_parts() or not SourceDatabase(previous, True).count_parts():
            raise SourceSchemaError("Refusing an empty catalog")
    stats = {}
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        staged = Path(work) / "merged.sqlite3"
        with stage("Copy upstream database", output=staged):
            shutil.copyfile(current, staged)
        with closing(sqlite3.connect(staged, uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA cache_size=-192000")
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("ATTACH DATABASE ? AS old", (previous.resolve().as_uri() + "?mode=ro",))
            with stage("SQLite quick check of previous cache"):
                if db.execute("PRAGMA old.quick_check").fetchone()[0] != "ok":
                    raise SourceSchemaError("Invalid previous cache")
            for table in ("jlc_components", "lcsc_components"):
                with stage(f"Compare {table} schemas and count rows"):
                    names = _columns(db, "main", table)
                    if set(names) != set(_columns(db, "old", table)):
                        raise SourceSchemaError(f"Incompatible columns in {table}")
                    columns = ", ".join('"' + name.replace('"', '""') + '"' for name in names)
                    before = db.execute(f"SELECT count(*) FROM main.{table}").fetchone()[0]
                    previous_count = db.execute(f"SELECT count(*) FROM old.{table}").fetchone()[0]
                report(f"{table} | {before:,} current rows, {previous_count:,} previous rows")
                replacements = {}
                if table == "jlc_components":
                    # Missing IDs keep the last observation. A present row always wins,
                    # even when the latest confirmed stock is zero or its price is empty.
                    replacements = {"present": "0", "sync_seen": "0"}
                    fields = ["stock", "price"]
                    fields.extend(k for k in ("fetched_at", "last_on_stock") if k in names)
                    observed = ", ".join(fields)
                    with stage("Carry previous observations for explicitly missing IDs"):
                        db.execute(f"""
                            UPDATE main.jlc_components AS j
                            SET ({observed}) = (
                                SELECT {observed} FROM old.jlc_components AS a WHERE a.lcsc=j.lcsc
                            )
                            WHERE j.present=0
                              AND EXISTS (SELECT 1 FROM old.jlc_components AS a WHERE a.lcsc=j.lcsc)
                        """)
                projection = ", ".join(
                    replacements.get(name, 'a."' + name.replace('"', '""') + '"')
                    for name in names
                )
                with stage(f"Recover missing {table} rows", output=staged):
                    db.execute(f"""
                        INSERT INTO main.{table} ({columns})
                        SELECT {projection} FROM old.{table} a
                        WHERE NOT EXISTS (SELECT 1 FROM main.{table} n WHERE n.lcsc=a.lcsc)
                        ORDER BY a.lcsc
                    """)
                recovered = db.execute("SELECT changes()").fetchone()[0]
                with stage(f"Count merged {table} rows"):
                    total = db.execute(f"SELECT count(*) FROM main.{table}").fetchone()[0]
                if total != before + recovered or total < previous_count:
                    raise SourceSchemaError(f"Unexpected merged count for {table}")
                stats[table] = dict(current=before, recovered=recovered, merged=total)
                print(table, stats[table], flush=True)
            stats["archived_ids"] = db.execute(
                "SELECT count(*) FROM jlc_components WHERE present=0"
            ).fetchone()[0]
            report(f"Parts missing from current snapshot | {stats['archived_ids']:,}")
            db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES ('catalog_merge',?)",
                       (json.dumps(stats),))
            with stage("Commit merged cache"):
                db.commit()
            with stage("SQLite integrity check of merged cache"):
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise SourceSchemaError("Invalid merged cache")
        os.replace(staged, destination)
    return stats


def refresh(current: Path, previous_zip: Path, next_zip: Path) -> None:
    """Stage both products before replacing the disposable upstream input."""
    if previous_zip.resolve() == next_zip.resolve():
        raise ValueError("Use separate input and output archives")
    with tempfile.TemporaryDirectory(dir=current.parent) as work:
        previous = Path(work) / "previous.sqlite3"
        merged = Path(work) / "merged.sqlite3"
        with stage("Extract previous cache", output=previous):
            with ZipFile(previous_zip) as archive:
                if archive.namelist() != ["cache.sqlite3"]:
                    raise ValueError("Expected one cache.sqlite3 in the cache archive")
                with archive.open("cache.sqlite3") as source, previous.open("wb") as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
        merge(current, previous, merged)
        previous.unlink()
        with tempfile.TemporaryDirectory(dir=next_zip.parent) as staging:
            candidate = Path(staging) / "candidate.zip"
            with stage("Compress next cache", output=candidate):
                with ZipFile(candidate, "w", ZIP_DEFLATED, compresslevel=5) as archive:
                    archive.write(merged, "cache.sqlite3")
            with stage("Verify cache ZIP CRC"):
                with ZipFile(candidate) as archive:
                    if archive.testzip() is not None:
                        raise ValueError("Cache ZIP failed CRC validation")
            os.replace(candidate, next_zip)
        os.replace(merged, current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path)
    parser.add_argument("previous_zip", type=Path)
    parser.add_argument("next_zip", type=Path)
    args = parser.parse_args()
    refresh(args.current, args.previous_zip, args.next_zip)
