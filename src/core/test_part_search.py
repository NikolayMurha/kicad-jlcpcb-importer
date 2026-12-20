"""Tests for safe FTS5 parts search query construction."""

from __future__ import annotations

import sqlite3
import unittest

from src.core.part_search import SEARCH_COLUMNS, build_parts_search_query


class PartSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        columns = ",".join(f'"{column}"' for column in SEARCH_COLUMNS)
        self.connection.execute(
            f"CREATE VIRTUAL TABLE parts USING fts5 ({columns}, tokenize='trigram')"
        )
        self.connection.execute(
            f"INSERT INTO parts ({columns}) VALUES ({','.join('?' for _ in SEARCH_COLUMNS)})",
            (
                "C1",
                "ACME'S-1",
                "SOIC-8",
                "8",
                "Basic",
                "42",
                'ACME "Precision"',
                "precision amplifier",
                "1-:0.1",
                "Amplifiers",
                "{}",
            ),
        )
        self.connection.create_collation(
            "naturalsort", lambda left, right: (left > right) - (left < right)
        )

    def tearDown(self) -> None:
        self.connection.close()

    def search_ids(self, keyword, **filters):
        query, values = build_parts_search_query(
            {"keyword": keyword, **filters}, "LCSC Part", "ASC"
        )
        return [row[0] for row in self.connection.execute(query, values)]

    def test_exact_id_excludes_prefixes_and_other_columns(self) -> None:
        self.connection.executemany(
            'INSERT INTO parts ("LCSC Part", "MFR.Part", "Description") VALUES (?, ?, ?)',
            [("C171671", "", ""), ("C1716710", "", ""), ("C22", "C171671", "C171671")],
        )
        self.assertEqual(self.search_ids("C171671"), ["C171671"])
        self.assertEqual(self.search_ids("C17167"), [])
        self.assertEqual(
            self.search_ids(" c171671, C22, C171671, C99999, "), ["C171671", "C22"]
        )

    def test_exact_ids_respect_filters_and_short_codes(self) -> None:
        self.connection.execute(
            'INSERT INTO parts ("LCSC Part", "Stock", "Manufacturer") VALUES (?, 0, ?)',
            ("C123", "ACME"),
        )
        self.assertEqual(self.search_ids("C1,C123", stock=True), ["C1"])
        self.assertEqual(self.search_ids("C123,C456", manufacturer="ACME"), ["C123"])
        self.assertEqual(self.search_ids("C123,C456", manufacturer="Other"), [])

    def test_id_list_is_not_truncated(self) -> None:
        codes = [f"C{i}" for i in range(1000, 2001)]
        self.connection.executemany(
            'INSERT INTO parts ("LCSC Part") VALUES (?)', [(code,) for code in codes]
        )
        self.assertEqual(self.search_ids(",".join(codes)), codes)

    def test_mixed_keywords_keep_full_text_search(self) -> None:
        self.connection.execute(
            'UPDATE parts SET "Description" = ?', ("C123 precision amplifier",)
        )
        self.assertEqual(self.search_ids("C123 precision"), ["C1"])

    def test_quotes_are_bound_and_escaped(self) -> None:
        query, values = build_parts_search_query(
            {
                "keyword": "precision",
                "manufacturer": 'ACME "Precision"',
                "part_no": "ACME'S-1",
                "basic": True,
                "extended": False,
                "stock": True,
            },
            "LCSC Part",
            "ASC",
        )
        self.assertNotIn("ACME", query)
        self.assertEqual(len(self.connection.execute(query, values).fetchall()), 1)

    def test_short_keyword_apostrophe_does_not_break_sql(self) -> None:
        query, values = build_parts_search_query(
            {"keyword": "'", "basic": True, "extended": True, "stock": False},
            "MFR.Part",
            "DESC",
        )
        self.connection.execute(query, values).fetchall()

    def test_stock_sort_keeps_unavailable_counts_last_before_limit(self):
        self.connection.executemany(
            'INSERT INTO parts ("Description", "Stock") VALUES (\'precision\', ?)',
            [("Archived",)] * 1000 + [(None,), ("",), (0,), ("9",), ("10000",)],
        )
        for direction, expected in [("DESC", ["10000", "42", "9", "0"]),
                                    ("ASC", ["0", "9", "42", "10000"])]:
            query, args = build_parts_search_query({"keyword": "precision"}, "Stock", direction)
            rows = self.connection.execute(query, args).fetchall()
            self.assertEqual(len(rows), 1000)
            self.assertEqual([str(row[5]) for row in rows[:4]], expected)
            self.assertIn("Archived", [row[5] for row in rows[4:]])

    def test_invalid_sort_column_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_parts_search_query({"keyword": "amp"}, 'x"; DROP TABLE parts', "ASC")


if __name__ == "__main__":
    unittest.main()
