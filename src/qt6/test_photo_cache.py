"""Local fixtures only. No HTTP requests are made."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

try:
    from .photo_cache import PhotoCache, MB
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    PhotoCache = None


@unittest.skipUnless(PhotoCache, "requires PySide6")
class PhotoCacheTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=".")))
        self.cache = PhotoCache(self.folder)
        self.lookup = Mock(return_value=dict(image="https://example.invalid/small",
                                             photos=["https://example.invalid/a", "https://example.invalid/b"]))
        self.http = self.enterContext(patch("src.qt6.photo_cache._require_requests")).return_value
        self.http.get.return_value.content = (Path(__file__).parent / "icons/chip.svg").read_bytes()

    def load(self, url, offline=False):
        return self.cache.image(url.removeprefix("image://parts/"), offline)

    def test_restart_and_clear(self):
        self.assertEqual(self.cache.info()["limit"], 500)
        small, gallery = self.cache.gallery("C1", False, self.lookup)
        for url in (small, gallery[0]):
            self.assertFalse(self.load(url).isNull())
        self.cache = PhotoCache(self.folder)
        self.assertEqual(self.cache.gallery("C1", True, self.lookup), (small, gallery[:1]))
        self.assertEqual(self.cache.gallery("C2", True, self.lookup), ("", []))
        self.assertFalse(self.load(small, True).isNull())
        self.assertFalse(self.load(gallery[0]).isNull())
        self.lookup.assert_called_once()
        self.assertEqual(self.http.get.call_count, 2)
        self.cache.clear()
        self.assertEqual(self.cache.info()["size"], 0)
        self.assertEqual(self.cache.gallery("C1", True, self.lookup), ("", []))
        self.assertTrue(self.load(small).isNull())

    def test_least_recently_used(self):
        self.http.get.return_value.content += b" " * 360000
        small, gallery = self.cache.gallery("C1", False, self.lookup)
        for url in [small, *gallery, small]:
            self.assertFalse(self.load(url).isNull())
        self.cache.resize(1)
        self.assertLessEqual(self.cache.path.stat().st_size, MB)
        self.assertEqual(PhotoCache(self.folder).info()["limit"], 1)
        self.assertEqual(self.cache.gallery("C1", True, self.lookup), (small, gallery[1:]))
