"""Exercise the CLI without remote services or a KiCad installation."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from src import cli
from src.importers.easyedapro.component_loader import ComponentLoader


class CliTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(dir=".")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def invoke(self, *args):
        stream = StringIO()
        with redirect_stdout(stream), redirect_stderr(StringIO()), patch.object(
            cli, "get_plugin_data_path", return_value=self.root
        ):
            code = cli.main(["import", "--project", str(self.root), *args])
        return code, json.loads(stream.getvalue())

    def test_dry_run_merges_bom_and_ids_without_writes(self):
        bom = self.root / "parts.csv"
        bom.write_text("Supplier,Supplier Part\nLCSC,C1002\nLCSC,C1003\n")
        code, data = self.invoke("c1002,C1005", "--bom", str(bom), "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(data["ids"], ["C1002", "C1005", "C1003"])
        self.assertEqual(list(self.root.iterdir()), [bom])

    def test_invalid_batch_rejected_before_import(self):
        code, data = self.invoke("C1002", "oops")
        self.assertEqual(code, 2)
        self.assertIn("error", data)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_import_routes_and_registers_library_with_partial_failure(self):
        def fixture(loader, codes, **kwargs):
            if codes == ["C1003"]:
                raise ValueError("fixture missing")
            with ZipFile(Path(loader.target_path) / (loader.target_name + ".elibz"), "w") as archive:
                device = {"product_code": codes[0], "attributes": {"Symbol":"sym","Footprint":"fp"}}
                archive.writestr("device.json", json.dumps({"devices": {"id":device}}))
                archive.writestr("SYMBOL/sym.esym", "")
                archive.writestr("FOOTPRINT/fp.efoo", "")

        with patch.object(ComponentLoader, "downloadAll", fixture):
            code, data = self.invoke("C1002", "C1003", "--prefix", "Test", "--format", "easyeda_pro")
        self.assertEqual(code, 1, data)
        first, second = data["results"]
        self.assertTrue(first["ok"], first)
        self.assertTrue(first["artifacts"]["symbol"])
        self.assertTrue(Path(first["path"]).is_file())
        self.assertIn("Test.elibz", (self.root / "sym-lib-table").read_text())
        self.assertFalse(second["ok"])
        self.assertIn("fixture missing", second["error"])


class CatalogTest(unittest.TestCase):
    def test_legacy_catalog_install(self):
        from unittest.mock import MagicMock
        from src.importers.test_unzip_parts import _make_database
        from src.core.catalog import Catalog

        with TemporaryDirectory(dir=".") as folder:
            root = Path(folder).resolve()
            db = root / "sample.db"
            _make_database(db, "C1002")
            with ZipFile(root / "sample.zip", "w") as zf:
                zf.write(db, "parts-fts5.db")
            data = (root / "sample.zip").read_bytes()
            request = MagicMock()
            count = MagicMock(text="2")
            chunks = [MagicMock(), MagicMock()]
            for chunk, payload in zip(chunks, (data[:50], data[50:])):
                chunk.__enter__.return_value.iter_content.return_value = [payload]
            request.get.side_effect = [count, *chunks]
            catalog = Catalog(root / "parts-fts5.db")
            catalog._legacy_download(request, "fixture/", lambda p: None)
            catalog.info()
            self.assertEqual(catalog.get_part_details("C1002")["lcsc"], "C1002")
