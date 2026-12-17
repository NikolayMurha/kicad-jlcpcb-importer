"""Persistent, size-bounded product photos shared by the Qt windows."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from time import time_ns

from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from ..core.lcsc_api import _require_requests

MB = 1_000_000


class PhotoCache:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "photos.sqlite3"
        with self.connection() as db:
            db.executescript("""
                PRAGMA auto_vacuum=FULL;
                CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, mb INTEGER, generation INTEGER);
                INSERT OR IGNORE INTO config VALUES(1,500,0);
                CREATE TABLE IF NOT EXISTS photos (
                    code TEXT, position INTEGER, url TEXT, data BLOB, used INTEGER,
                    PRIMARY KEY(code,position));
                CREATE INDEX IF NOT EXISTS photo_age ON photos(used) WHERE data IS NOT NULL;
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            yield db

    def info(self):
        with self.connection() as db:
            limit, generation = db.execute("SELECT mb,generation FROM config").fetchone()
            size, count = db.execute("SELECT coalesce(sum(length(data)),0),count(*) FROM photos WHERE data IS NOT NULL").fetchone()
            return dict(limit=limit, generation=generation, size=size, count=count)

    def clear(self):
        with self.connection() as db:
            db.execute("UPDATE config SET generation=generation+1")
            db.execute("DELETE FROM photos")

    def resize(self, mb):
        if not 1 <= mb <= 10000:
            raise ValueError("Photo cache limit must be between 1 and 10000 MB")
        with self.connection() as db:
            db.execute("UPDATE config SET mb=?", (mb,))
            self._trim(db, mb)

    @staticmethod
    def _trim(db, mb):
        page = db.execute("PRAGMA page_size").fetchone()[0]
        while True:
            used = db.execute("PRAGMA page_count").fetchone()[0] - db.execute("PRAGMA freelist_count").fetchone()[0]
            if used * page <= mb * MB:
                return
            oldest = db.execute("SELECT code,position FROM photos WHERE data IS NOT NULL ORDER BY used LIMIT 1").fetchone()
            if not oldest:
                db.execute("DELETE FROM photos")
                return
            db.execute("UPDATE photos SET data=NULL WHERE code=? AND position=?", oldest)
            db.execute("""DELETE FROM photos WHERE code=? AND NOT EXISTS
                          (SELECT 1 FROM photos WHERE code=? AND data IS NOT NULL)""", (oldest[0], oldest[0]))

    def gallery(self, code, offline, lookup):
        with self.connection() as db:
            generation = db.execute("SELECT generation FROM config").fetchone()[0]
            rows = db.execute("""SELECT position, data IS NOT NULL FROM photos
                                 WHERE code=? ORDER BY position""", (code,)).fetchall()
        if not rows and not offline:
            part = lookup(code)
            urls = [part["image"], *part["photos"]]
            entries = [(code, i, url) for i, url in enumerate(urls) if url.startswith(("https://", "http://"))]
            if entries:
                with self.connection() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if generation != db.execute("SELECT generation FROM config").fetchone()[0]:
                        return "", []
                    db.executemany("INSERT OR IGNORE INTO photos(code,position,url) VALUES(?,?,?)", entries)
                    self._trim(db, db.execute("SELECT mb FROM config").fetchone()[0])
                rows = [(i, False) for _, i, _ in entries]
        available = {i: f"image://parts/{generation}/{code}/{i}" for i, cached in rows if cached or not offline}
        if not available:
            return "", []
        thumb = next(iter(available.values()))
        return thumb, [url for i, url in available.items() if i] or [thumb]

    def image(self, key, offline):
        generation, code, position = key.split("/")
        args = (code, int(position), int(generation))
        where = "code=? AND position=? AND (SELECT generation FROM config)=?"
        with self.connection() as db:
            row = db.execute("SELECT url,data FROM photos WHERE " + where, args).fetchone()
            if not row:
                return QImage()
            url, data = row
            if data:
                db.execute("UPDATE photos SET used=? WHERE " + where, (time_ns(), *args))
        if data:
            image = QImage.fromData(data)
            if not image.isNull():
                return image
        if offline or not url.startswith(("https://", "http://")):
            return QImage()
        response = _require_requests().get(url, timeout=12)
        response.raise_for_status()
        data = response.content
        image = QImage.fromData(data)
        if not image.isNull():
            with self.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                limit = db.execute("SELECT mb FROM config").fetchone()[0]
                if len(data) < limit * MB:
                    db.execute("UPDATE photos SET data=?,used=? WHERE " + where, (data, time_ns(), *args))
                    self._trim(db, limit)
        return image


class PhotoProvider(QQuickImageProvider):
    def __init__(self, cache, offline, changed):
        super().__init__(QQuickImageProvider.Image)
        self.cache = cache
        self.offline = offline
        self.changed = changed

    def requestImage(self, key, size, requested_size):
        try:
            image = self.cache.image(key, self.offline)
            if not image.isNull():
                size.setWidth(image.width())
                size.setHeight(image.height())
                self.changed.emit()
            return image
        except Exception:
            return QImage()
