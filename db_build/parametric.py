"""Optional relational index built from the final, immutable FTS5 rows."""

from __future__ import annotations

from array import array
from collections import defaultdict
import json
import math
import re
import sqlite3

from .attributes import METADATA
from .progress import report, stage

FORMAT = "1"
PREFIX = {"": 1, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6,
          "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
SCALAR = re.compile(r"±?([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([pnuµμmkKMG]?)(Ω|ohm|Ohm|F|V|A|W|H|Hz|%|mm|s|℃|°C)?")


def scalar(text):
    match = SCALAR.fullmatch(text.strip())
    if not match:
        return None
    number, prefix, unit = match.groups()
    value = float(number) * PREFIX[prefix]
    unit = {"ohm": "Ω", "Ohm": "Ω", "℃": "°C"}.get(unit, unit or "")
    return (float(f"{value:.12g}"), unit) if math.isfinite(value) else None


def attributes(raw):
    try:
        values = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(values, dict):
        return {}
    return {k: str(v).strip() for k, v in values.items()
            if k not in METADATA and isinstance(v, (str, int, float))
            and str(v).strip() not in ("", "-", "—", "N/A", "null")}


def _schema(db):
    # Preserve existing category columns and avoid depending on implicit rowids
    # in ordinary tables, which SQLite may renumber on VACUUM.
    statements = [
        """CREATE TABLE attribute_categories(
            id INTEGER PRIMARY KEY, category TEXT NOT NULL, subcategory TEXT NOT NULL,
            part_count INTEGER NOT NULL, UNIQUE(category, subcategory))""",
        """CREATE TABLE category_parts(
            category_id INTEGER NOT NULL, part_id INTEGER NOT NULL,
            code INTEGER NOT NULL, stock INTEGER NOT NULL, kind INTEGER NOT NULL,
            PRIMARY KEY(category_id, part_id)) WITHOUT ROWID""",
        """CREATE TABLE attributes(
            id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL, name TEXT NOT NULL,
            UNIQUE(category_id, name))""",
        """CREATE TABLE attribute_values(
            id INTEGER PRIMARY KEY, attribute_id INTEGER NOT NULL, label TEXT NOT NULL,
            number REAL, unit TEXT, part_count INTEGER NOT NULL,
            UNIQUE(attribute_id, label))""",
        """CREATE INDEX attribute_ranges ON attribute_values(attribute_id, unit, number)""",
        """CREATE TABLE attribute_index(
            value_id INTEGER NOT NULL, part_id INTEGER NOT NULL,
            PRIMARY KEY(value_id, part_id)) WITHOUT ROWID""",
    ]
    for sql in statements:
        db.execute(sql)


class Category:
    def __init__(self):
        self.parts = array("q")
        self.columns = defaultdict(lambda: defaultdict(lambda: array("q")))

    def add(self, rid, code, stock, kind, package, maker, raw):
        number = int(code[1:]) if code and code[1:].isdigit() else -1
        quantity = int(stock) if str(stock).isdigit() else -1
        library = 1 if kind == "Basic" else 2 if kind == "Extended" else 0
        self.parts.extend((rid, number, quantity, library))
        values = attributes(raw)
        values.update(Package=package, Manufacturer=maker)
        for name, value in values.items():
            if value and value not in ("-", "—"):
                self.columns[name][value].append(rid)

    def write(self, db, first, second):
        cid = db.execute("INSERT INTO attribute_categories VALUES(NULL, ?, ?, ?)",
                         (first, second, len(self.parts) // 4)).lastrowid
        it = iter(self.parts)
        db.executemany("INSERT INTO category_parts VALUES(?, ?, ?, ?, ?)",
                       ((cid, *row) for row in zip(it, it, it, it)))
        links = 0
        insert = db.cursor()
        for name, labels in self.columns.items():
            aid = db.execute("INSERT INTO attributes VALUES(NULL, ?, ?)", (cid, name)).lastrowid
            for label, ids in labels.items():
                numeric, unit = (None, None) if name in {"Package", "Package Size"} else scalar(label) or (None, None)
                vid = db.execute("INSERT INTO attribute_values VALUES(NULL, ?, ?, ?, ?, ?)",
                                 (aid, label, numeric, unit, len(ids))).lastrowid
                insert.executemany("INSERT INTO attribute_index VALUES(?, ?)",
                                   ((vid, rid) for rid in ids))
                links += len(ids)
        return links


def build_index(db: sqlite3.Connection, expected: int):
    """Populate the index inside the caller's staging database transaction."""
    _schema(db)
    groups = defaultdict(Category)
    count = 0
    with stage("Read category attributes"):
        for row in db.execute("""SELECT "First Category", "Second Category", rowid,
                "LCSC Part", Stock, "Library Type", Package, Manufacturer, Attributes
                FROM parts ORDER BY rowid"""):
            groups[row[0] or "", row[1] or ""].add(*row[2:])
            count += 1
            if count % 250000 == 0:
                report(f"Read {count:,}/{expected:,} parts")
    if count != expected:
        raise ValueError(f"Expected {expected} parts, found {count}")
    links = 0
    written = 0
    with stage("Write parametric index"):
        for i, key in enumerate(sorted(groups), 1):
            group = groups.pop(key)
            links += group.write(db, *key)
            written += len(group.parts) // 4
            if i % 100 == 0:
                report(f"Wrote {written:,} parts, {links:,} attribute links")
    db.executemany("INSERT INTO build_meta VALUES(?, ?)", [
        ("parametric_schema", FORMAT), ("parametric_links", str(links)),
    ])
    report(f"Indexed {written:,} parts, {links:,} attribute links")


def validate_index(db: sqlite3.Connection, expected: int, deep: bool):
    """Check the index contract without a full index traversal for fast builds."""
    version = db.execute("SELECT value FROM build_meta WHERE key='parametric_schema'").fetchone()
    if not version:
        return
    if version != (FORMAT,):
        raise ValueError("Unexpected parametric schema")
    total = db.execute("SELECT coalesce(sum(part_count), 0) FROM attribute_categories").fetchone()[0]
    if total != expected:
        raise ValueError("Unexpected parametric part count")
    if not deep:
        return
    links = int(db.execute("SELECT value FROM build_meta WHERE key='parametric_links'").fetchone()[0])
    for parent, child, key, count in (
        ("attribute_categories", "category_parts", "category_id", expected),
        ("attribute_values", "attribute_index", "value_id", links),
    ):
        if db.execute(f"SELECT count(*) FROM {child}").fetchone()[0] != count:
            raise ValueError(f"Unexpected {child} size")
        invalid = db.execute(f"""SELECT 1 FROM {parent} p WHERE p.part_count !=
            (SELECT count(*) FROM {child} WHERE {key}=p.id) LIMIT 1""").fetchone()
        if invalid:
            raise ValueError(f"Incorrect counts in {parent}")
