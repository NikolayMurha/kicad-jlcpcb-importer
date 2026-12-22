"""Offline tests for the full SQL index and unchanged category tree."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from db_build.db_output import PartsDatabaseBuilder
from db_build.parametric import scalar
from db_build.tests.test_pipeline import create_v2
from src.core.database_compat import validate_database


class IndexTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "cache.sqlite3"
        self.output = root / "parts-fts5.db"
        create_v2(self.source)

    def test_legacy_pages_and_atomic_failure(self):
        PartsDatabaseBuilder(self.source, self.output, legacy_pages=True).build()
        with closing(sqlite3.connect(self.output)) as db:
            self.assertFalse(db.execute("PRAGMA table_info(attribute_index)").fetchall())
        before = self.output.read_bytes()
        with patch("db_build.db_output.build_index", side_effect=ValueError("broken")):
            with self.assertRaisesRegex(ValueError, "broken"):
                PartsDatabaseBuilder(self.source, self.output).build()
        self.assertEqual(before, self.output.read_bytes())

    def test_relational_search(self):
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("DELETE FROM lcsc_components")
            for code, value in [(1002, "10kΩ"), (1003, "10000Ω"), (9999, "10kΩ")]:
                data = {"Resistance": value, "Voltage Rating": "50V", "Last known": "Unknown",
                        "Missing": "-", "Temperature": "-40°C~125°C"}
                package = {1002: "插件,P=2.540mm", 1003: "Through Hole,P=2.54mm", 9999: "SOT23"}[code]
                db.execute("UPDATE jlc_components SET attributes=?,package=? WHERE lcsc=?",
                           (json.dumps(data), package, code))
        before = self.source.read_bytes()
        PartsDatabaseBuilder(self.source, self.output, include_not_present=True,
                             deep_validation=True).build()
        self.assertEqual(before, self.source.read_bytes())
        validate_database(self.output)
        with closing(sqlite3.connect(self.output)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM category_parts").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT size FROM meta").fetchone()[0], self.output.stat().st_size)
            self.assertEqual(db.execute("SELECT value FROM build_meta WHERE key='parametric_schema'").fetchone(), ("1",))
            self.assertEqual(db.execute("SELECT value FROM build_meta WHERE key='attribute_normalization'").fetchone(), ("2",))
            self.assertEqual(db.execute("""
                SELECT Package, json_extract(Attributes,'$.Resistance'),
                    json_extract(Attributes,'$."Voltage Rated"'), json_extract(Attributes,'$."Voltage Rating"')
                FROM parts WHERE parts MATCH 'Package:THT'""").fetchall(),
                [("THT, P=2.54 mm", "10kΩ", "50V", None)] * 2)
            self.assertEqual(db.execute("SELECT * FROM categories EXCEPT SELECT DISTINCT "
                                        "[First Category], [Second Category] FROM parts").fetchall(), [])
            self.assertEqual(db.execute("""SELECT v.label,v.part_count FROM attributes a
                JOIN attribute_values v ON v.attribute_id=a.id
                WHERE a.name='Package' AND v.label LIKE 'THT%'""").fetchall(), [("THT, P=2.54 mm", 2)])
            matches = db.execute("""
                SELECT p.[LCSC Part] FROM attribute_categories c
                JOIN attributes a ON a.category_id=c.id
                JOIN attribute_values v ON v.attribute_id=a.id
                JOIN attribute_index i ON i.value_id=v.id
                JOIN parts p ON p.rowid=i.part_id
                WHERE c.category='Filters' AND c.subcategory='Ferrite Beads'
                AND a.name='Resistance' AND v.unit='Ω' AND v.number BETWEEN 9900 AND 10100
                ORDER BY 1""").fetchall()
            self.assertEqual(matches, [("C1002",), ("C1003",)])
            names = {r[0] for r in db.execute("SELECT name FROM attributes")}
            self.assertTrue({"Package", "Manufacturer", "Voltage Rated"} <= names)
            self.assertFalse(names & {"Missing", "Last known"})
            self.assertEqual(db.execute("""SELECT count(*) FROM attribute_values v WHERE part_count !=
                             (SELECT count(*) FROM attribute_index WHERE value_id=v.id)""").fetchone()[0], 0)

            db.execute("UPDATE attribute_values SET part_count=0")
            db.commit()
        with self.assertRaisesRegex(ValueError, "Incorrect counts"):
            PartsDatabaseBuilder.validate(self.output, deep=True)

    def test_units(self):
        self.assertEqual(scalar("10kΩ"), scalar("0.01MΩ"))
        self.assertEqual(scalar("100nF"), scalar("0.1µF"))
        self.assertEqual(scalar("±5%"), (5, "%"))
        self.assertIsNone(scalar("3V~30V"))
