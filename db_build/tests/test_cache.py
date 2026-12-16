"""Recurring source merge and two-snapshot release rotation."""

from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from db_build.catalog_cache import refresh
from db_build.db_output import PartsDatabaseBuilder
from db_build.db_source import SourceSchemaError
from db_build.release_cache import publish, snapshots
from db_build.tests.test_pipeline import create_v2


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old = self.root / "seed.zip"
        self.current = self.root / "current.db"
        self.new = self.root / "next.zip"
        create_v2(self.current)
        with ZipFile(self.old, "w") as archive:
            archive.write(self.current, "cache.sqlite3")

    def test_recovery_enrichment_and_return(self):
        with closing(sqlite3.connect(self.current)) as db:
            db.execute("DELETE FROM jlc_components WHERE lcsc=1002")
            db.execute("DELETE FROM lcsc_components")
            db.execute("UPDATE jlc_components SET stock=200 WHERE lcsc=1003")
            db.commit()
        refresh(self.current, self.old, self.new)
        output = self.root / "parts.db"
        self.assertEqual(PartsDatabaseBuilder(self.current, output, True, True).build(), 3)
        with closing(sqlite3.connect(output)) as db:
            rows = db.execute(
                "SELECT [LCSC Part], Manufacturer, Stock, Price FROM parts ORDER BY [LCSC Part]"
            ).fetchall()
            self.assertEqual(rows[0], ("C1002", "Sunlord LCSC", "0", ""))
            self.assertEqual(rows[1][2], "200")
            self.assertEqual(rows[2][3], "")
        returned = self.root / "returned.db"
        create_v2(returned)
        refresh(returned, self.new, self.root / "third.zip")
        with closing(sqlite3.connect(returned)) as db:
            self.assertEqual(db.execute(
                "SELECT present,stock FROM jlc_components WHERE lcsc=1002"
            ).fetchall(), [(1, 123)])

    def test_bad_source_cannot_replace_cache(self):
        original = self.old.read_bytes()
        for sql in ("ALTER TABLE jlc_components ADD COLUMN extra", "DELETE FROM jlc_components"):
            with closing(sqlite3.connect(self.current)) as db:
                db.execute(sql)
                db.commit()
            current = self.current.read_bytes()
            with self.assertRaises(SourceSchemaError):
                refresh(self.current, self.old, self.new)
            self.assertEqual(self.old.read_bytes(), original)
            self.assertEqual(self.current.read_bytes(), current)
            self.assertFalse(self.new.exists())

    @patch("db_build.release_cache.listing")
    @patch("db_build.release_cache.subprocess.run")
    def test_rotation(self, run, listing):
        path = self.root / "merged-cache-3-1.zip"
        path.write_bytes(b"data")
        asset = dict(id=3, name=path.name, size=4, state="uploaded",
                     digest="sha256:" + hashlib.sha256(b"data").hexdigest())
        before = [dict(id=2, name="merged-cache-2-1.zip", state="uploaded"),
                  dict(id=1, name="merged-cache.zip", state="uploaded")]
        after = [asset, *before]
        self.assertEqual(snapshots([*before, asset, dict(name="other.zip"),
                                   dict(asset, id=4, state="starter")]), after)
        listing.configure_mock(side_effect=[before, after, after[:2]])
        publish(path, 2)
        self.assertEqual(run.call_count, 2)
        self.assertTrue(run.call_args.args[0][-1].endswith("/assets/1"))
        run.reset_mock()
        listing.configure_mock(side_effect=[before, [dict(asset, digest="invalid"), *before]])
        with self.assertRaises(ValueError):
            publish(path, 2)
        self.assertEqual(run.call_count, 1)
        run.configure_mock(side_effect=subprocess.CalledProcessError(1, "gh"))
        listing.configure_mock(side_effect=[before])
        with self.assertRaises(subprocess.CalledProcessError):
            publish(path, 2)
        self.assertEqual(run.call_count, 2)
