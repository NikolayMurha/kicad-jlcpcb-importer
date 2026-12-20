"""Offline checks for quote caching and catalog overlays."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from ..core.catalog import Catalog
from ..importers.test_unzip_parts import _make_database
from .quotes import PartCache, TTL, quote


def fixture(code, stock=372):
    return dict(image="", photos=[], pdf="", data=dict(
        componentCode=code, stockCount=stock, jlcPrices=[
            dict(startNumber=100, endNumber=-1, productPrice=0.02),
            dict(startNumber=1, endNumber=99, productPrice=0.064),
        ]))


class QuoteTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.clock = self.enterContext(patch("src.qt6.quotes.time", return_value=100000))
        self.cache = PartCache(self.root)

    def test_shared_lookup_restart_offline_and_expiry(self):
        lookup = Mock(side_effect=fixture)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda code: self.cache.get(code, lookup), ["C123"] * 5))
        self.assertEqual(results, [fixture("C123")] * 5)
        self.clock.return_value += TTL - 1
        cache = PartCache(self.root)
        self.assertEqual(cache.get("C123", lookup, True), results[0])
        lookup.assert_called_once()
        self.clock.return_value += 1
        self.assertEqual(cache.snapshot(), [])
        self.assertIsNone(cache.get("C123", lookup, True))
        lookup.assert_called_once()
        cache.get("C123", lookup)
        self.assertEqual(lookup.call_count, 2)

    def test_invalid_response_never_overwrites(self):
        for change in [dict(componentCode="C456"), dict(stockCount=None), dict(stockCount=False),
                       dict(stockCount=-1), dict(jlcPrices=[]), dict(jlcPrices=[{}])]:
            self.assertIsNone(quote("C123", {**fixture("C123")["data"], **change}))
        lookup = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            self.cache.get("C123", lookup)
        self.assertIsNone(self.cache.get("C123", lookup))
        lookup.assert_called_once()
        self.assertEqual(self.cache.snapshot(), [])

    def test_quote_precedes_filter_sort_and_limit(self):
        catalog = Catalog(self.root / "parts.db")
        _make_database(catalog.path, "C1000")
        with closing(sqlite3.connect(catalog.path)) as db, db:
            db.executemany('INSERT INTO parts ("LCSC Part") VALUES (?)',
                           [(f"C{i}",) for i in range(1001, 2002)])
            db.execute("""UPDATE parts SET Description='precision', Stock='20', Price='1-9:0.11', Attributes='{}'""")
            db.execute("""UPDATE parts SET Stock='0', Attributes='{"Last known":"2026-09-10"}'
                       WHERE "LCSC Part"='C2001'""")
        catalog.info()
        self.cache.get("C1000", lambda code: fixture(code, 0))
        self.cache.get("C2001", fixture)
        rows = catalog.search(dict(keyword="precision", stock=True, sort="Stock", direction="DESC"),
                              quotes=self.cache.snapshot())
        self.assertEqual(len(rows), 1000)
        self.assertEqual(rows[0]["code"], "C2001")
        self.assertNotIn("Last known", rows[0]["details"])
        self.assertEqual(rows[0]["details"]["Price"], "1-99:0.064,100-:0.02")
        self.assertEqual(rows[0]["cells"][8], "$0.064")
        by_price = catalog.search(dict(keyword="C1001,C2001", sort="Price"), quotes=self.cache.snapshot())
        self.assertEqual([row["code"] for row in by_price], ["C2001", "C1001"])
        self.assertEqual(catalog.search(dict(keyword="C1000", stock=True), quotes=self.cache.snapshot()), [])
        self.assertEqual(catalog.search(dict(keyword="C1000"))[0]["cells"][5], "20")
