"""Time-limited JLCPCB details shared by stock, pricing and photo lookups."""

from contextlib import closing
import json
import math
import sqlite3
from threading import Lock
from time import time

TTL = 24 * 60 * 60


def _integer(value):
    if isinstance(value, str) and value.removeprefix("-").isdecimal() and len(value) <= 18:
        return int(value)
    return value


def quote(code, data):
    """Only accept a complete, matching JLCPCB quote. Zero stock is valid."""
    if not isinstance(data, dict) or data.get("componentCode") != code:
        return None
    stock = _integer(data.get("stockCount"))
    prices = data.get("jlcPrices")
    if type(stock) is not int or stock < 0 or not isinstance(prices, list) or not prices:
        return None
    ranges = []
    for tier in prices:
        if not isinstance(tier, dict):
            return None
        start, end = _integer(tier.get("startNumber")), _integer(tier.get("endNumber"))
        value = tier.get("productPrice")
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                return None
        if type(start) is not int or start < 1 or type(end) is not int or (end != -1 and end < start):
            return None
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            return None
        ranges.append((start, end, value))
    ranges.sort()
    tiers = ",".join(f"{lo}-{hi if hi != -1 else ''}:{price}" for lo, hi, price in ranges)
    return dict(stock=str(stock), price=f"${ranges[0][2]:.4g}", tiers=tiers)


class PartCache:
    def __init__(self, folder):
        self.path = folder / "jlc-details.sqlite3"
        self.locks = [Lock() for _ in range(64)]
        self.retry = {}
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS details(
                    code TEXT PRIMARY KEY, fetched REAL, stock TEXT, tiers TEXT, payload TEXT)""")
                db.execute("DELETE FROM details WHERE fetched<=?", (time() - TTL,))
        except (OSError, sqlite3.Error):
            self.path = None

    def snapshot(self):
        """Copy only active prices and counts, releasing the cache before FTS runs."""
        if self.path:
            now = time()
            try:
                with closing(sqlite3.connect(self.path)) as db:
                    return db.execute("SELECT code,stock,tiers FROM details WHERE fetched>? AND fetched<=?",
                                      (now - TTL, now)).fetchall()
            except sqlite3.Error:
                pass
        return []

    def get(self, code, lookup, offline=False):
        # Share in-flight requests without holding a SQLite transaction during HTTP.
        with self.locks[hash(code) % len(self.locks)]:
            now = time()
            if self.path:
                try:
                    with closing(sqlite3.connect(self.path)) as db:
                        row = db.execute("SELECT payload FROM details WHERE code=? AND fetched>? AND fetched<=?",
                                         (code, now - TTL, now)).fetchone()
                    if row:
                        return json.loads(row[0])
                except (sqlite3.Error, ValueError):
                    pass
            until, previous = self.retry.get(code, (0, None))
            if until > now:
                return previous
            if offline:
                return None
            self.retry[code] = (now + 60, None)
            part = lookup(code)
            update = quote(code, part["data"])
            if update and self.path:
                try:
                    with closing(sqlite3.connect(self.path)) as db, db:
                        db.execute("INSERT OR REPLACE INTO details VALUES(?,?,?,?,?)",
                                   (code, time(), update["stock"], update["tiers"], json.dumps(part)))
                    self.retry.pop(code, None)
                    return part
                except sqlite3.Error:
                    pass
            # A response without a quote may still contain usable photo URLs.
            self.retry[code] = (time() + (TTL if update else 60), part)
            return part
