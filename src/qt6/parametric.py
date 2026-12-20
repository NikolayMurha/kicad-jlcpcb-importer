"""Read embedded attribute indexes, building a local fallback for older catalogs."""

from array import array
from collections import Counter
from contextlib import closing, suppress
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import zlib

import numpy as np

from ..core.database_compat import has_parametric_index
from ..core.part_search import build_parts_search_query

ALIASES = {
    "Voltage Rating": "Voltage Rated",
    "Operating Temperature Range": "Operating Temperature",
    "Power(Watts)": "Power",
    "Drain Source Voltage (Vdss)": "Drain to Source Voltage",
    "Current - Continuous Drain(Id)": "Continuous Drain Current (Id)",
}
SKIP = {"Last known", "id", "category", "subcategory", "description", "datasheet",
        "manufacturer", "package", "mpn", "images", "image", "url", "lcsc"}
PRIORITY = ["Package", "Resistance", "Capacitance", "Inductance", "Tolerance", "Power",
            "Voltage Rated", "Temperature Coefficient", "Manufacturer", "Type"]
PREFIX = {"": 1, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6,
          "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
SCALAR = re.compile(r"±?([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([pnuµμmkKMG]?)(Ω|ohm|Ohm|F|V|A|W|H|Hz|%|mm|s|℃|°C)?")
LIMIT = 1000
CACHE_BYTES = 256 * 1024 * 1024

# These are display names only. Saved filters and both indexes use the original keys.
ATTRIBUTE_LABELS = {
    "moq": "Minimum Order Quantity (MOQ)",
    "number": "LCSC Part Number",
    "order_multiple": "Order Multiple",
    "packaging": "Packaging Type",
    "packaging_num": "Pieces per Package",
    "packaging_unit": "Packaging Unit",
    "sell_unit": "Sales Unit",
    "quantity": "LCSC Stock",
    "quantity1": "LCSC Quantity 1",
    "quantity3": "LCSC Quantity 3",
    "whs-hk": "Warehouse Stock (HK)",
    "whs-js": "Warehouse Stock (JS)",
    "whs-zh": "Warehouse Stock (ZH)",
    "rohs": "RoHS Compliance",
    "isPreSale": "Preorder",
    "title": "Product Name",
    "Material_ Shell": "Shell Material",
    "Output_ type": "Output Type",
    "mpn": "MPN",
    "id": "ID",
    "url": "URL",
    "lcsc": "LCSC",
}


def attribute_labels(names):
    labels = {}
    for name in names:
        if name in ATTRIBUTE_LABELS:
            label = ATTRIBUTE_LABELS[name]
        elif re.fullmatch(r"[a-z][a-z0-9 _-]*", name):
            label = " ".join(word if word in {"and", "of", "per"} else word.capitalize()
                             for word in name.replace("_", " ").split())
        else:
            label = name
        labels[name] = label
    # Some categories have distinct fields such as "Power" and "power".
    duplicates = Counter(labels.values())
    return {key: label if duplicates[label] == 1 else key for key, label in labels.items()}


def scalar(text):
    match = SCALAR.fullmatch(text.strip())
    if not match:
        return None
    number, prefix, unit = match.groups()
    value = float(number) * PREFIX[prefix]
    unit = {"ohm": "Ω", "Ohm": "Ω", "℃": "°C"}.get(unit, unit or "")
    return (float(f"{value:.12g}"), unit) if math.isfinite(value) else None


def bounds(low, high, unit):
    result = []
    for text in (low, high):
        if not text.strip():
            result.append(None)
            continue
        value = scalar(text)
        if not value or value[1] not in ("", unit):
            raise ValueError(f"Enter a number in {unit} or use an SI prefix")
        result.append(value[0])
    if None not in result and result[0] > result[1]:
        raise ValueError("Minimum exceeds maximum")
    return result


def attributes(raw):
    try:
        values = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(values, dict):
        return {}
    return {ALIASES.get(k, k): str(v).strip() for k, v in values.items()
            if k not in SKIP and isinstance(v, (str, int, float))
            and str(v).strip() not in ("", "-", "—", "N/A", "null")}


def check(cancel):
    if cancel.is_set():
        raise InterruptedError("Search cancelled")


class Column:
    """Dictionary encoded labels. Sparse positions avoid padding rare attributes."""

    def __init__(self, labels, pairs):
        self.labels = labels
        self.positions = pairs[::2]
        self.codes = pairs[1::2]
        self.numeric = {}
        self.unit = ""
        if labels:
            parsed = [scalar(v) for v in labels]
            units = Counter(x[1] for x in parsed if x and x[1])
            if units:
                self.unit = units.most_common(1)[0][0]
                self.numeric = {v: x[0] for v, x in zip(labels, parsed) if x and x[1] == self.unit}

    def mask(self, size, spec):
        chosen = set(spec.get("values", []))
        low, high = bounds(spec.get("min", ""), spec.get("max", ""), self.unit)
        if low is not None or high is not None:
            allowed = {v for v, n in self.numeric.items()
                       if (low is None or n >= low) and (high is None or n <= high)}
            chosen = chosen & allowed if chosen else allowed
        accepted = np.array([label in chosen for label in self.labels], dtype=bool)
        result = np.zeros(size, dtype=bool)
        result[self.positions] = accepted[self.codes]
        return result

    def counts(self, mask):
        return np.bincount(self.codes[mask[self.positions]], minlength=len(self.labels))

    def options(self, counts):
        items = [(self.labels[i], int(counts[i])) for i in np.flatnonzero(counts)]
        if self.unit:
            items.sort(key=lambda pair: (self.numeric.get(pair[0], math.inf), pair[0]))
        else:
            items.sort(key=lambda pair: (-pair[1], pair[0].casefold()))
        return items


class CategoryIndex:
    def __init__(self, folder):
        self.folder = Path(folder) / "parametric"
        self.key = None
        self.columns = {}

    def prepare(self, catalog, category, subcategory, cancel, report):
        stat = catalog.path.stat()
        revision = (str(catalog.path), stat.st_size, stat.st_mtime_ns, stat.st_ino)
        key = sha256(repr((2, revision, category, subcategory)).encode()).hexdigest()
        if self.key == key:
            return
        self.key = None
        self.columns = {}
        with catalog.connect() as db:
            db.set_progress_handler(cancel.is_set, 5000)
            if self._embedded(db, category, subcategory, cancel):
                self.key = key
                return
        path = self.folder / (key + ".sqlite3")
        if path.exists():
            try:
                self._read(path, cancel)
                with suppress(OSError):
                    os.utime(path, follow_symlinks=False)
                self.key = key
                return
            except (sqlite3.Error, ValueError, zlib.error, OSError, KeyError):
                self.columns = {}
        report(0)
        with catalog.connect() as db:
            db.set_progress_handler(cancel.is_set, 5000)
            self._build(db, category, subcategory, cancel, report)
        check(cancel)
        try:
            self._write(path, cancel)
        except (OSError, sqlite3.Error):
            pass  # An unwritable cache still allows searches in this session.
        self.key = key

    def _embedded(self, db, category, subcategory, cancel):
        """Load the optional SQL index in batches instead of parsing each part's JSON."""
        if not has_parametric_index(db):
            return False

        categories = db.execute("""SELECT id, part_count FROM attribute_categories
            WHERE category=? AND (?='' OR subcategory=?) ORDER BY id""",
            (category, subcategory, subcategory)).fetchall()
        if not categories:
            return False

        # Bulk reads keep the Python/SQLite boundary proportional to the number
        # of distinct values. All four vectors use the same input row order.
        chunks = []
        for cid, count in categories:
            check(cancel)
            row = db.execute("""SELECT group_concat(part_id), group_concat(code),
                    group_concat(stock), group_concat(kind)
                FROM (SELECT * FROM category_parts WHERE category_id=? ORDER BY part_id)""", (cid,)).fetchone()
            chunk = [np.fromstring(text or "", dtype=dtype, sep=",")
                     for text, dtype in zip(row, (np.int64, np.int64, np.int64, np.uint8))]
            if any(len(v) != count for v in chunk):
                raise ValueError("Incomplete category index")
            chunks.append(chunk)
        ids, codes, stocks, types = (np.concatenate(items) for items in zip(*chunks))
        if len(chunks) > 1:
            order = np.argsort(ids)
            ids, codes, stocks, types = (v[order] for v in (ids, codes, stocks, types))
        self.base = dict(ids=ids, codes=codes, stocks=stocks, types=types)

        # A parent category can contain identical labels in multiple children.
        # Assign one code per label across all those children.
        # Dense rowids allow a direct lookup when its memory cost stays bounded.
        lookup = None
        if len(ids) and ids[0] >= 0 and ids[-1] < min(len(ids) * 16, 8_000_000):
            lookup = np.full(ids[-1] + 1, -1, dtype=np.int32)
            lookup[ids] = np.arange(len(ids), dtype=np.int32)
        columns = {}
        for cid, _ in categories:
            rows = db.execute("""SELECT a.name, v.label, v.part_count,
                    (SELECT group_concat(part_id) FROM attribute_index WHERE value_id=v.id)
                FROM attributes a JOIN attribute_values v ON v.attribute_id=a.id
                WHERE a.category_id=?""", (cid,))
            for name, label, count, raw in rows:
                check(cancel)
                row_ids = np.fromstring(raw or "", dtype=np.int64, sep=",")
                if lookup is not None and len(row_ids) and row_ids.min() >= 0 and row_ids.max() < len(lookup):
                    positions = lookup[row_ids]
                    valid = positions.min() >= 0
                else:
                    positions = np.searchsorted(ids, row_ids)
                    valid = not np.any(positions >= len(ids)) and np.array_equal(ids[positions], row_ids)
                if len(positions) != count or not valid:
                    raise ValueError("Invalid attribute index")
                labels, blocks = columns.setdefault(name, ({}, []))
                pairs = np.empty(2 * count, dtype=np.uint32)
                pairs[::2] = positions
                pairs[1::2] = labels.setdefault(label, len(labels))
                blocks.append(pairs)
        for name, (labels, blocks) in columns.items():
            self.columns[name] = Column(list(labels), np.concatenate(blocks))
        return True

    def _build(self, db, category, subcategory, cancel, report):
        # MATCH narrows down the FTS candidates. Equality excludes overlapping category names.
        clause = '"First Category"=?'
        args = [category]
        term, field = category, "First Category"
        if subcategory:
            clause += ' AND "Second Category"=?'
            args.append(subcategory)
            term, field = subcategory, "Second Category"
        if len(term) >= 3:
            clause += ' AND parts MATCH ?'
            args.append(f'"{field}":"' + term.replace('"', '""') + '"')
        rows = db.execute(f"""SELECT rowid, "LCSC Part", Stock, "Library Type", Package,
                            Manufacturer, Attributes FROM parts WHERE {clause} ORDER BY rowid""", args)
        ids, codes, stocks, types = array("q"), array("q"), array("q"), array("B")
        columns = {}
        for i, (rid, code, stock, kind, package, maker, raw) in enumerate(rows):
            if i % 10000 == 0:
                check(cancel)
                if i:
                    report(i)
            ids.append(rid)
            codes.append(int(code[1:]) if code and code[1:].isdigit() else -1)
            stocks.append(int(stock) if str(stock).isdigit() else -1)
            types.append(1 if kind == "Basic" else 2 if kind == "Extended" else 0)
            values = attributes(raw)
            values.update(Package=package, Manufacturer=maker)
            for name, value in values.items():
                if not value or value in ("-", "—"):
                    continue
                if name not in columns:
                    columns[name] = ({}, array("I"))
                labels, pairs = columns[name]
                pairs.append(i)
                pairs.append(labels.setdefault(value, len(labels)))
        self.base = dict(ids=np.asarray(ids), codes=np.asarray(codes),
                         stocks=np.asarray(stocks), types=np.asarray(types))
        for name, (labels, pairs) in columns.items():
            check(cancel)
            self.columns[name] = Column(list(labels), np.asarray(pairs))

    def _write(self, path, cancel):
        self.folder.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.folder, delete=False) as tmp:
            filename = Path(tmp.name)
        try:
            with closing(sqlite3.connect(filename)) as db, db:
                db.execute("CREATE TABLE fields(name TEXT, labels TEXT, data BLOB)")
                for name, data in self.base.items():
                    db.execute("INSERT INTO fields VALUES(?,NULL,?)", (name, zlib.compress(data, 1)))
                for name, col in self.columns.items():
                    check(cancel)
                    pairs = np.column_stack((col.positions, col.codes))
                    db.execute("INSERT INTO fields VALUES(?,?,?)",
                               (name, json.dumps(col.labels), zlib.compress(pairs, 1)))
            os.replace(filename, path)
            self._trim_cache()
        finally:
            filename.unlink(missing_ok=True)

    def _trim_cache(self):
        """Keep the most recently opened indexes, including across catalog revisions."""
        files = []
        for path in self.folder.glob("*.sqlite3"):
            if not re.fullmatch(r"[0-9a-f]{64}", path.stem) or path.is_symlink():
                continue
            with suppress(OSError):
                stat = path.stat()
                files.append((stat.st_mtime_ns, path, stat.st_size))
        used = 0
        for _, path, size in sorted(files, reverse=True):
            if used + size <= CACHE_BYTES:
                used += size
            else:
                with suppress(OSError):
                    path.unlink()

    def _read(self, path, cancel):
        self.base = {}
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
            for name, labels, blob in db.execute("SELECT * FROM fields"):
                check(cancel)
                raw = zlib.decompress(blob)
                if labels is None:
                    self.base[name] = np.frombuffer(raw, np.uint8 if name == "types" else np.int64)
                else:
                    self.columns[name] = Column(json.loads(labels), np.frombuffer(raw, np.uint32))
        if set(self.base) != {"ids", "codes", "types", "stocks"}:
            raise ValueError("Incomplete category cache")

    def search(self, catalog, params, quotes, cancel, report):
        self.prepare(catalog, params["category"], params.get("subcategory", ""), cancel, report)
        ids = self.base["ids"]
        codes = self.base["codes"]
        types = self.base["types"]
        stocks = self.base["stocks"]
        if quotes:
            stock_map = {int(code[1:]): int(value) for code, value, _ in quotes}
            stocks = stocks.copy()
            for i in np.flatnonzero(np.isin(codes, list(stock_map))):
                stocks[i] = stock_map[codes[i]]
        base = (stocks > 0) if params.get("stock") else np.ones(len(ids), dtype=bool)
        if params.get("basic") or params.get("extended"):
            base &= ((types == 1) & bool(params.get("basic"))) | ((types == 2) & bool(params.get("extended")))
        terms = {key: params.get(key, "") for key in ("keyword", "part_no", "manufacturer", "package", "solder_joints")}
        query, args = build_parts_search_query(terms, "LCSC Part", "ASC", ids_only=True)
        if query:
            with catalog.connect() as db:
                db.set_progress_handler(cancel.is_set, 5000)
                matches = np.fromiter((r[0] for r in db.execute(query, args)), dtype=np.int64)
                base &= np.isin(ids, matches)
        check(cancel)
        # OR within a facet, AND between facets. Its own choices stay available.
        filters = params.get("facets", {})
        masks = {key: self.columns[key].mask(len(ids), spec) if key in self.columns
                 else np.zeros(len(ids), dtype=bool) for key, spec in filters.items()}
        selected = base.copy()
        for mask in masks.values():
            selected &= mask
        counts = {}
        facets = []
        for name, col in self.columns.items():
            check(cancel)
            scope = selected
            if name in masks:
                scope = base.copy()
                for key, mask in masks.items():
                    if key != name:
                        scope &= mask
            freq = col.counts(scope)
            size = int(np.count_nonzero(freq))
            if size or name in masks:
                counts[name] = (col, freq)
                facets.append(dict(name=name, size=size, unit=col.unit, coverage=int(freq.sum())))
        facets.sort(key=lambda f: (PRIORITY.index(f["name"]) if f["name"] in PRIORITY else len(PRIORITY),
                                    -f["coverage"], f["name"]))
        parts = np.flatnonzero(selected)
        total = len(parts)
        sort = params.get("sort", "LCSC Part")
        direction = params.get("direction", "ASC")
        if sort in ("LCSC Part", "Stock"):
            values = (codes if sort == "LCSC Part" else stocks)[parts]
            keys = np.where(values < 0, np.iinfo(np.int64).max, -values if direction == "DESC" else values)
            parts = parts[np.argsort(keys, kind="stable")[:LIMIT]]
        check(cancel)
        rows = catalog.search(dict(sort=sort, direction=direction), cancel, quotes=quotes,
                              row_ids=ids[parts].tolist()) if total else []
        for row in rows:
            row["params"] = {ALIASES.get(k, k): v for k, v in row["details"].items()}
        return dict(rows=rows, total=total, limited=total > LIMIT, facets=facets, _counts=counts)
