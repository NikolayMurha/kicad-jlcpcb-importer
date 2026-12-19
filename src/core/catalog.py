"""Catalog installation and independent read-only search connections."""

from contextlib import closing
import json
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path

from .catalog_download import download_full_catalog
from .database_age import stale_install_date
from .database_compat import check_download, has_parametric_index, validate_database
from .helpers import natural_sort_collation
from .part_search import SEARCH_COLUMNS, build_parts_search_query, parse_lcsc_ids
from .price import price_for_quantity
from ..importers.unzip_parts import install_archive


class Catalog:
    def __init__(self, path):
        self.path = path
        self.ready = False

    def connect(self):
        db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        db.create_collation("naturalsort", natural_sort_collation)
        db.execute("PRAGMA temp_store=MEMORY")
        return closing(db)

    def info(self):
        self.ready = False
        if not self.path.exists():
            return dict(label="Download catalog to search", categories={}, missing=True)
        validate_database(self.path)
        categories = {}
        counts = {}
        with self.connect() as db:
            count, date = db.execute("SELECT partcount, date FROM meta").fetchone()
            for first, second in db.execute('SELECT "First Category", "Second Category" FROM categories ORDER BY 1, 2'):
                if first:
                    categories.setdefault(first, []).append(second or "")
            if has_parametric_index(db):
                for first, second, n in db.execute("SELECT category, subcategory, part_count FROM attribute_categories"):
                    if first:
                        # The empty subcategory selects the entire parent, including uncategorized parts.
                        group = counts.setdefault(first, {"": 0})
                        group[""] += n
                        if second:
                            group[second] = n
        self.ready = True
        suffix = " · Update recommended" if stale_install_date(str(self.path)) else ""
        return dict(label=f"{count or 0:,} parts · {date or '—'}{suffix}", categories=categories,
                    categoryCounts=counts)

    def search(self, params, cancelled=None, *, quotes=(), row_ids=None):
        query, args = build_parts_search_query(
            params, params.get("sort", SEARCH_COLUMNS[0]), params.get("direction", "ASC"),
            include_datasheet=True, use_quotes=bool(quotes), row_ids=row_ids,
        )
        if not query:
            return []
        if not self.ready:
            raise ValueError("Download or repair the catalog first.")
        qty = max(1, int(params.get("qty") or 1))
        rows = []
        with self.connect() as db:
            if quotes:
                db.execute("CREATE TEMP TABLE quotes(code TEXT PRIMARY KEY, quantity TEXT, tiers TEXT) WITHOUT ROWID")
                db.executemany("INSERT INTO quotes VALUES (?,?,?)", quotes)
            if cancelled is not None:
                db.set_progress_handler(cancelled.is_set, 5000)
            for row in db.execute(query, args):
                cells = [str(x) if x is not None else "" for x in row[:9]]
                price = price_for_quantity(qty, row[8])
                cells[8] = f"${price:.4g}" if price > 0 else "—"
                if price > 0 and "qty" in params:
                    cells[8] += f" × {qty} = ${price * qty:.4g}"
                details = dict(zip(SEARCH_COLUMNS[:10], (str(x) if x is not None else "" for x in row)))
                try:
                    attrs = json.loads(row[10] or "{}")
                    if isinstance(attrs, dict):
                        details.update(attrs)
                except ValueError:
                    details["Attributes"] = row[10]
                rows.append(dict(code=cells[0], cells=cells, details=details, pdf=row[-1] or ""))
        return rows

    def get_part_details(self, number):
        if not self.ready or parse_lcsc_ids(number) != [number]:
            return {}
        rows = self.search({"keyword": number})
        if not rows:
            return {}
        data = rows[0]["details"]
        return dict(lcsc=number, part_no=data["MFR.Part"], package=data["Package"],
                    category=data["First Category"], type=data["Library Type"],
                    description=data["Description"], stock=data["Stock"])

    def download(self, progress):
        import requests

        base = "https://nikolaymurha.github.io/kicad-jlcpcb-importer/"
        info = check_download(requests, base)
        folder = self.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        if info is None:
            self._legacy_download(requests, base, progress)
        else:
            archive = download_full_catalog(requests, folder, info, lambda p: progress(p * .75))
            install_archive(archive, folder, lambda p: progress(75 + p * .25),
                            database_size=info["database_size"])
            archive.unlink(missing_ok=True)
        return self.info()

    def _legacy_download(self, request, base, progress):
        """Combine old split releases on disk, then use the same atomic installer."""
        count = request.get(base + "chunk_num_fts5.txt", timeout=30)
        count.raise_for_status()
        total = int(count.text)
        if total < 1:
            raise ValueError("Empty catalog release")
        with TemporaryDirectory(dir=self.path.parent) as temp:
            archive = Path(temp) / "parts.zip"
            with archive.open("wb") as output:
                for index in range(1, total + 1):
                    url = base + f"parts-fts5.db.zip.{index:03d}"
                    with request.get(url, stream=True, timeout=300) as response:
                        response.raise_for_status()
                        for data in response.iter_content(chunk_size=1024 * 1024):
                            output.write(data)
                    progress(index * 75 / total)
            install_archive(archive, self.path.parent, lambda p: progress(75 + p * .25))
