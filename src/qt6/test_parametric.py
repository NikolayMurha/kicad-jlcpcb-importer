"""Local category and attribute search checks. No network access."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from ..core.catalog import Catalog
from ..importers.test_unzip_parts import _make_database
from .parametric import CategoryIndex, attribute_labels, bounds


def sample(path):
    _make_database(path, "C1000")
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany("INSERT INTO categories VALUES (?,?)", [
            ("Passives", "Resistors"), ("Passives", "Resistors - arrays"), ("Active", "Diodes")])
        db.execute("DELETE FROM parts")
        for i, (package, resistance, tol, voltage) in enumerate([
            ("0402", "10kΩ", "±1%", "50V"), ("0603", "10000Ω", "±5%", "100V"),
            ("0402", "4.7kΩ", "±5%", "25V"), ("0805", "", "-", "50V"),
            ("0402", "10kΩ", "±1%", "50V"),
        ]):
            attrs = {"Resistance": resistance, "Tolerance": tol, "Last known": "2026-09-10",
                     "Voltage Rating" if i == 1 else "Voltage Rated": voltage}
            db.execute("""INSERT INTO parts ("LCSC Part", "First Category", "Second Category",
                       Package, "MFR.Part", Attributes, Stock, "Library Type", "Solder Joint", Price)
                       VALUES (?, 'Passives', ?, ?, ?, ?, ?, ?, '2', ?)""",
                       (f"C{1000+i}", "Resistors" if i < 4 else "Resistors - arrays",
                        package, f"Part{i}", json.dumps(attrs), str(i * 10),
                        "Basic" if i == 0 else "Extended", f"1-:{0.1+i}"))


class ParametricTest(unittest.TestCase):
    def test_attribute_labels(self):
        expected = {
            "moq": "Minimum Order Quantity (MOQ)", "number": "LCSC Part Number",
            "order_multiple": "Order Multiple", "packaging_num": "Pieces per Package",
            "rohs": "RoHS Compliance", "title": "Product Name",
            "input_voltage": "Input Voltage", "Forward Voltage (VF)": "Forward Voltage (VF)",
            "Power": "Power", "power": "power",
        }
        self.assertEqual(attribute_labels([*expected, "moq"]), expected)

    def setUp(self):
        temp = TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.catalog = Catalog(self.folder / "db")
        sample(self.catalog.path)
        self.catalog.info()
        self.index = CategoryIndex(self.folder)
        self.cancel = Event()

    def run_query(self, quotes=(), **params):
        query = {"category": "Passives", "subcategory": "Resistors", **params}
        return self.index.search(self.catalog, query, quotes, self.cancel, lambda count: None)

    def test_category_only_and_sibling_isolation(self):
        result = self.run_query()
        self.assertEqual(result["total"], 4)
        self.assertEqual(self.run_query(subcategory="")["total"], 5)
        self.assertEqual(self.run_query(category="Active", subcategory="Diodes")["total"], 0)
        self.assertNotIn("Last known", result["_counts"])
        col, counts = result["_counts"]["Voltage Rated"]
        self.assertEqual(col.options(counts), [("25V", 1), ("50V", 2), ("100V", 1)])

    def test_multi_value_counts_and_ranges(self):
        spec = {"Package": {"values": ["0402", "0603"]}, "Resistance": {"min": "10k", "max": "10000Ω"}}
        result = self.run_query(facets=spec)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["rows"][1]["params"]["Voltage Rated"], "100V")
        col, counts = result["_counts"]["Resistance"]
        self.assertEqual(dict(col.options(counts)), {"4.7kΩ": 1, "10kΩ": 1, "10000Ω": 1})
        spec["Tolerance"] = {"max": "1%"}
        self.assertEqual(self.run_query(facets=spec)["total"], 1)
        spec["Package"] = {"values": ["0805"]}
        self.assertEqual(self.run_query(facets=spec)["total"], 0)
        self.assertEqual(bounds("100nF", "0.1µF", "F"), [1e-7, 1e-7])
        with self.assertRaises(ValueError):
            bounds("10V", "20", "Ω")
        with self.assertRaises(ValueError):
            bounds("10k", "8k", "Ω")

    def test_keyword_stock_and_quotes(self):
        self.assertEqual(self.run_query(keyword="C1000,C1004", solder_joints="2")["total"], 1)
        self.assertEqual(self.run_query(keyword="Part1", extended=True)["total"], 1)
        self.assertEqual(self.run_query(stock=True, basic=True)["total"], 0)
        q = [("C1000", "100", "1-:0.0001")]
        result = self.run_query(q, stock=True, sort="Stock", direction="DESC")
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["rows"][0]["cells"][5], "100")
        self.assertEqual(self.run_query(q, sort="Price")["rows"][0]["cells"][8], "$0.0001")

    def test_reopen_invalidate_cancel(self):
        self.run_query()
        self.index = CategoryIndex(self.folder)
        with patch.object(self.index, "_build", side_effect=AssertionError):
            self.assertEqual(self.run_query()["total"], 4)
        with closing(sqlite3.connect(self.catalog.path)) as db, db:
            db.execute("DELETE FROM parts WHERE [LCSC Part]='C1001'")
        self.assertEqual(self.run_query()["total"], 3)
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            self.run_query()

    def test_cache_budget_keeps_newest_index_and_unrelated_files(self):
        self.run_query()
        folder = self.index.folder
        first = next(folder.glob("*.sqlite3"))
        os.utime(first, (100, 100))
        other = folder / "other.sqlite3"
        other.write_bytes(b"untouched")
        self.run_query(subcategory="")
        second = folder / (self.index.key + ".sqlite3")
        with patch("src.qt6.parametric.CACHE_BYTES", second.stat().st_size):
            self.index._trim_cache()
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_category_counts_include_direct_parts_and_ignore_unavailable_indexes(self):
        self.assertEqual(self.catalog.info()["categoryCounts"], {})
        with closing(sqlite3.connect(self.catalog.path)) as db, db:
            db.executescript("""
                CREATE TABLE build_meta(key TEXT PRIMARY KEY, value TEXT);
                INSERT INTO build_meta VALUES ('parametric_schema', '1');
                CREATE TABLE attribute_categories(id, category, subcategory, part_count);
                INSERT INTO attribute_categories VALUES (1, 'Passives', 'Resistors', 1234),
                    (2, 'Passives', 'Resistors - arrays', 10), (3, 'Passives', '', 5),
                    (4, 'Active', 'Diodes', 0);
            """)
        counts = self.catalog.info()["categoryCounts"]
        self.assertEqual(counts["Passives"], {"": 1249, "Resistors": 1234, "Resistors - arrays": 10})
        self.assertEqual(counts["Active"], {"": 0, "Diodes": 0})
        with closing(sqlite3.connect(self.catalog.path)) as db, db:
            db.execute("UPDATE build_meta SET value='2'")
        self.assertEqual(self.catalog.info()["categoryCounts"], {})

    def test_embedded_index_without_local_cache(self):
        with closing(sqlite3.connect(self.catalog.path)) as db, db:
            db.executescript("""
                CREATE TABLE build_meta(key TEXT PRIMARY KEY, value TEXT);
                INSERT INTO build_meta VALUES ('parametric_schema', '1');
                CREATE TABLE attribute_categories(id, category, subcategory, part_count);
                INSERT INTO attribute_categories VALUES (1, 'Passives', 'Resistors', 4),
                                                       (2, 'Passives', 'Resistors - arrays', 1);
                CREATE TABLE category_parts(category_id, part_id, code, stock, kind);
                INSERT INTO category_parts
                    SELECT CASE WHEN [Second Category]='Resistors' THEN 1 ELSE 2 END,
                    rowid, substr([LCSC Part], 2), Stock, CASE WHEN [Library Type]='Basic' THEN 1 ELSE 2 END
                    FROM parts;
                CREATE TABLE attributes(id, category_id, name);
                INSERT INTO attributes VALUES (1,1,'Package'),(2,2,'Package');
                CREATE TABLE attribute_values(id, attribute_id, label, part_count);
                INSERT INTO attribute_values VALUES (1,1,'0402',2),(2,1,'0603',1),(3,1,'0805',1),(4,2,'0402',1);
                CREATE TABLE attribute_index(value_id, part_id);
                INSERT INTO attribute_index VALUES (1,1),(2,2),(1,3),(3,4),(4,5);
            """)
        spec = {"Package": {"values": ["0402"]}}
        with patch.object(self.index, "_build", side_effect=AssertionError):
            self.assertEqual(self.run_query(facets=spec)["total"], 2)
            result = self.run_query(subcategory="", facets=spec, stock=True, sort="Stock", direction="DESC")
            self.assertEqual([row["code"] for row in result["rows"]], ["C1004", "C1002"])
            col, counts = result["_counts"]["Package"]
            self.assertEqual(dict(col.options(counts)), {"0402": 2, "0603": 1, "0805": 1})
            self.assertFalse(self.index.folder.exists())
        with closing(sqlite3.connect(self.catalog.path)) as db, db:
            db.execute("UPDATE build_meta SET value='2'")
        self.assertEqual(self.run_query(facets=spec)["total"], 2)
        self.assertTrue(self.index.folder.exists())

    def test_filter_applied_before_limit(self):
        with closing(sqlite3.connect(self.catalog.path)) as db, db:
            db.executemany("""INSERT INTO parts ("LCSC Part", "First Category", "Second Category", Attributes)
                           VALUES (?, 'Passives', 'Resistors', ?)""",
                           [(f"C{2000+i}", json.dumps({"Tolerance":"±2%"})) for i in range(1020)])
        self.assertEqual(len(self.run_query()["rows"]), 1000)
        narrowed = self.run_query(facets={"Tolerance": {"values":["±2%"]}})
        self.assertEqual(narrowed["total"], 1020)
        self.assertTrue(narrowed["limited"])
        self.assertEqual(self.run_query(keyword="C3019", facets={"Tolerance":{"values":["±2%"]}})["total"], 1)
