"""Exercise both clients against the same publication, without network calls."""

from contextlib import closing, nullcontext
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from db_build.database_release import ACTIVE, INFO, PREVIOUS, check_pages, prepare, publish
from db_build.db_output import PartsDatabaseBuilder, package_database
from db_build.tests.test_pipeline import create_v2
from src.core.catalog_download import download_full_catalog
from src.core.database_compat import check_download
from src.importers.unzip_parts import install_archive, install_parts_database


class ChannelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        pages = root / "pages"
        work = root / "work"
        release = root / "full"
        source = root / "cache.sqlite3"
        create_v2(source)
        for directory in (pages, work):
            output = directory / "parts-fts5.db"
            PartsDatabaseBuilder(source, output, directory == work, True,
                                 legacy_pages=directory == pages).build()
            package_database(output, directory / "chunk_num_fts5.txt", chunk_size=1024,
                             cleanup=directory == pages, deep_validation=True,
                             compression_level=9 if directory == pages else 6)
        prepare(work, pages, release, "NikolayMurha/kicad-jlcpcb-importer")
        self.pages = pages
        self.release = release
        self.info = json.loads((pages / INFO).read_text(encoding="utf-8"))
        self.payload = (release / ACTIVE).read_bytes()

    def test_both_clients(self):
        self.assertEqual((self.pages / INFO).read_bytes(), (self.release / INFO).read_bytes())
        self.assertEqual(self.info["legacy"]["parts_count"], 2)
        self.assertEqual(self.info["parts_count"], 3)
        with patch("db_build.database_release.PAGES_LIMIT", 1_000_001):
            with self.assertRaisesRegex(ValueError, "Pages budget"):
                check_pages(self.pages)
        legacy = install_parts_database(self.pages)
        with closing(sqlite3.connect(legacy)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM parts").fetchone()[0], 2)
            self.assertEqual(db.execute(
                "SELECT [LCSC Part] FROM parts WHERE parts MATCH 'C1002'"
            ).fetchall(), [("C1002",)])

        request = Mock()
        request.get.return_value.json.configure_mock(return_value=self.info)
        manifest = check_download(request, "https://example.invalid/")
        part = self.pages / f"catalog-{manifest['sha256']}.part"
        part.write_bytes(self.payload[:45])
        size = len(self.payload)
        response = Mock(status_code=206, headers={"Content-Range": f"bytes 45-{size-1}/{size}"})
        response.iter_content.configure_mock(return_value=[self.payload[45:]])
        request.get.configure_mock(return_value=nullcontext(response))
        archive = download_full_catalog(request, self.pages, manifest, Mock())
        self.assertEqual(request.get.call_args.kwargs["headers"]["Range"], "bytes=45-")
        installed = install_archive(archive, self.pages, database_size=manifest["database_size"])
        with closing(sqlite3.connect(installed)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM parts").fetchone()[0], 3)
            self.assertEqual(db.execute(
                "SELECT [MFR.Part] FROM parts WHERE parts MATCH 'C9999'"
            ).fetchone(), ("OBSOLETE",))

    def test_corrupt_download_preserves_legacy_database(self):
        current = install_parts_database(self.pages)
        original = current.read_bytes()
        request = Mock()
        response = Mock(status_code=200)
        response.iter_content.configure_mock(return_value=[bytes(len(self.payload))])
        request.get.configure_mock(return_value=nullcontext(response))
        with self.assertRaisesRegex(ValueError, "checksum"):
            download_full_catalog(request, self.pages, self.info, Mock())
        self.assertEqual(current.read_bytes(), original)
        self.assertFalse(list(self.pages.glob("*.part")))

    @patch("db_build.database_release.subprocess.check_output", return_value=b'[{"tagName":"parts-database"}]')
    @patch("db_build.database_release.subprocess.run")
    @patch("db_build.database_release._assets")
    def test_rotate_only_after_upload(self, listing, run, _tags):
        def asset(path, identifier):
            return {"id": identifier, "size": path.stat().st_size,
                    "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}

        before = {ACTIVE: {"digest": "old", "id": 1}, PREVIOUS: {"id": 2}}
        after = {ACTIVE: asset(self.release / ACTIVE, 3), PREVIOUS: before[ACTIVE],
                 INFO: asset(self.release / INFO, 4)}
        pending = f"pending-{self.info['sha256']}.zip"
        listing.configure_mock(side_effect=[before, {**before, pending: after[ACTIVE]}, after])
        publish(self.release)
        calls = [c.args[0] for c in run.call_args_list]
        self.assertIn("upload", calls[0])
        self.assertIn("delete-asset", calls[1])
        self.assertEqual(calls[2][-1], f"name={PREVIOUS}")
        self.assertEqual(calls[3][-1], f"name={ACTIVE}")
