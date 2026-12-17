"""Import markers and selective cleanup in isolated KiCad libraries."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .project_tools import ProjectTools
from .sym_lib_reader import add_or_replace_symbol, is_imported
from ..ui.footprint_editor import FootprintEditor


class CleanupTest(unittest.TestCase, ProjectTools):
    def setUp(self):
        self.project_path = Path(self.enterContext(TemporaryDirectory(dir="."))).resolve()
        self.enterContext(patch("src.core.sym_lib_reader._kicad_dirs", return_value=[]))
        self.settings = {"general": {"library_scope": "project"}}
        self.log = lambda _: None
        self.root = self.project_path / "libraries"
        self.pretty = self.root / "Demo.pretty"
        self.pretty.mkdir(parents=True)

    def test_import_markers(self):
        lib = self.root / "Demo.kicad_sym"
        lib.write_text('(kicad_symbol_lib (symbol "Manual" (property "LCSC Part" "C1001")))')
        block = '(symbol "Demo" (property "LCSC Part" "C1002") (symbol "Demo_1_1"))'
        add_or_replace_symbol(lib, "Demo", block)
        self.assertTrue(is_imported(lib.read_text()))
        (self.project_path / "sym-lib-table").write_text(
            '(sym_lib_table (lib (name "Demo")(type "KiCad")(uri "${KIPRJMOD}/libraries/Demo.kicad_sym")))')
        self.assertEqual(self._collect_reimport_rows(), ["C1002"])

    def test_footprint_and_model(self):
        manual = self.pretty / "Manual.kicad_mod"
        manual.write_text('(footprint "Manual" (model "manual.step"))')
        manual_model = self.root / "manual.step"
        manual_model.touch()
        source = self.project_path / "src.kicad_mod"
        source.write_text('(footprint "A" (model "shared.step"))')
        model = self.root / "shared.step"
        model.touch()
        first, second = [self.pretty / f"{name}.kicad_mod" for name in ("A", "B")]
        for dest in (first, second):
            FootprintEditor.copy_preserving_models_if_missing(source, dest)
            self.assertTrue(is_imported(dest.read_text()))
        self.assertFalse(is_imported(source.read_text()))
        stats = self.scan_library()
        self.assertFalse(stats["errors"])
        self.assertCountEqual(stats["orphan_fps"], [first, second])
        self.assertEqual(stats["orphan_models"], [model])
        key = self.cleanup_key("orphan_fps", first)
        self.settings["cleanup_locks"] = [key]
        self.clean_library(stats)
        self.assertTrue(first.exists() and model.exists())
        self.assertFalse(second.exists())
        self.settings["cleanup_locks"] = []
        stats = self.scan_library()
        self.clean_library(self.selected_cleanup(stats, {self.cleanup_key("orphan_models", model)}))
        self.assertTrue(model.exists())
        with patch.object(Path, "unlink", side_effect=PermissionError("in use")):
            _, errors = self.clean_library(stats)
            self.assertEqual(errors, 1)
        self.assertTrue(model.exists())
        self.clean_library(stats)
        self.assertFalse(first.exists() or model.exists())
        self.assertTrue(manual.exists() and manual_model.exists())

    def test_legacy_library_lock_and_shared_model(self):
        self.review_unmarked = True
        epc = self.root / "EPC"
        footprints = epc / "KiFootprints"
        footprints.mkdir(parents=True)
        (self.project_path / "fp-lib-table").write_text(
            '(fp_lib_table (lib (name "EPC")(type "KiCad")(uri "${KIPRJMOD}/libraries/EPC/KiFootprints")))')
        legacy = footprints / "Legacy.kicad_mod"
        legacy.write_text('(footprint "Legacy" (model "shared.step"))')
        placed = footprints / "Used.kicad_mod"
        placed.write_text('(footprint "Used")')
        (self.project_path / "demo.kicad_pcb").write_text('(kicad_pcb (footprint "EPC:Used"))')
        shared = self.root / "shared.step"
        shared.touch()
        unused = epc / "Ki3DModels" / "old.step"
        unused.parent.mkdir()
        unused.touch()
        other = self.pretty / "Other.kicad_mod"
        other.write_text('(footprint "Other")')
        initial = self.scan_library()
        self.assertCountEqual(initial["orphan_fps"], [legacy, other])
        self.assertCountEqual(initial["orphan_models"], [shared, unused])
        self.assertEqual(self.cleanup_library(legacy), self.cleanup_library(unused))
        self.settings["cleanup_locks"] = [self.cleanup_library(legacy)]
        locked = self.scan_library()
        self.assertNotIn(str(footprints), locked["scan_fp_dirs"])
        self.assertEqual(locked["orphan_fps"], [other])
        self.assertEqual(locked["orphan_models"], [])
        self.clean_library(initial)
        self.assertFalse(other.exists())
        self.assertTrue(all(p.exists() for p in (legacy, placed, unused, shared)))
        self.settings["cleanup_locks"] = []
        selected = {self.cleanup_key("orphan_fps", legacy)}
        self.clean_library(self.selected_cleanup(self.scan_library(), selected))
        self.assertFalse(legacy.exists())
        self.assertTrue(all(p.exists() for p in (placed, unused, shared)))

    def test_paired_library_lock(self):
        self.review_unmarked = True
        fp = self.pretty / "Legacy.kicad_mod"
        fp.touch()
        model = self.root / "Demo.3dshapes" / "old.step"
        model.parent.mkdir()
        model.touch()
        self.settings["cleanup_locks"] = [self.cleanup_library(fp)]
        stats = self.scan_library()
        self.assertEqual(stats["orphan_fps"], [])
        self.assertEqual(stats["orphan_models"], [])

    def test_selected_stale_entry_only(self):
        table = self.project_path / "sym-lib-table"
        table.write_text('(sym_lib_table ' + ''.join(
            f'(lib (name "{name}")(type "KiCad")(uri "{name}.kicad_sym"))'
            for name in ("Keep", "Remove", "Other")) + ')')
        stats = self.scan_library()
        self.assertEqual(len(stats["stale_sym_libs"]), 3)
        key = self.cleanup_key("stale_sym_libs", stats["stale_sym_libs"][1])
        self.clean_library(self.selected_cleanup(stats, {key}))
        self.assertIn("Keep", table.read_text())
        self.assertIn("Other", table.read_text())
        self.assertNotIn("Remove", table.read_text())
