"""Cross-platform tests for shared library filesystem links."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from src.core.shared_lib import (
    ensure_project_legacy_models_link,
    ensure_project_table_links,
)
from src.core.schematic_ipc import project_symbol, project_symbols


class SharedLibraryLinkTests(unittest.TestCase):
    def test_kicad_multiline_table_resolves_existing_shared_leds(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            root = Path(raw_dir).resolve()
            project = root / "proximity-pcb"
            project.mkdir()
            shared = root / "library"
            target = shared / "Proximity" / "Proximity.kicad_sym"
            target.parent.mkdir(parents=True)
            (shared / "sym-lib-table").write_text(
                '(sym_lib_table\n\t(version 7)\n\t(lib\n\t\t(name "Proximity")\n'
                '\t\t(type "KiCad")\n'
                '\t\t(uri "${KIPRJMOD}/../library/Proximity/Proximity.kicad_sym")\n'
                '\t\t(options "")\n\t\t(descr "")\n\t)\n)\n',
                encoding="utf-8",
            )
            ensure_project_table_links(project, shared)
            leds = {"C965798": "XL-1608SURC-04", "C7371905": "XL-1608PGC-06"}
            target.write_text(
                "(kicad_symbol_lib\n" + "".join(
                    f'(symbol "{name}" (property "Supplier Part" "{code}" (hide yes)))\n'
                    for code, name in leds.items()
                ) + ")",
                encoding="utf-8",
            )
            for code, name in leds.items():
                ref, path = project_symbol(project, code, target)
                self.assertEqual(ref, f"Proximity:{name}")
                self.assertEqual(path.resolve(), target)

    def test_lookup_shared_symbols_with_multiline_table_and_quoted_parentheses(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            root = Path(raw_dir).resolve()
            project = root / "proximity-pcb"
            shared = root / "library"
            project.mkdir()
            target = shared / "Proximity" / "Proximity.kicad_sym"
            target.parent.mkdir(parents=True)
            (shared / "sym-lib-table").write_text(
                '(sym_lib_table (version 7) (lib\n'
                ' (name "LEDs") (type "KiCad") (descr "LED )")\n'
                ' (uri "${KIPRJMOD}/../library/Proximity/Proximity.kicad_sym")))',
                encoding="utf-8",
            )
            ensure_project_table_links(project, shared)
            target.write_text(
                '(kicad_symbol_lib (symbol "Previous" (property "Description" "part ("))'
                ' (symbol "XL-1608SURC-04" (property "Supplier Part" "C965798" (hide yes)))'
                ' (symbol "XL-1608PGC-06" (property "LCSC Part" "C7371905")))',
                encoding="utf-8",
            )
            self.assertEqual([(code, ref) for code, ref, _ in project_symbols(project)],
                             [("C965798", "LEDs:XL-1608SURC-04"), ("C7371905", "LEDs:XL-1608PGC-06")])
            ref, path = project_symbol(project, "C7371905", target)
            self.assertEqual(ref, "LEDs:XL-1608PGC-06")
            self.assertEqual(path.resolve(), target)

    def test_project_tables_remain_linked_to_shared_root(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            root = Path(raw_dir)
            project = root / "project"
            shared = root / "shared"
            project.mkdir()
            shared.mkdir()

            ensure_project_table_links(project, shared)

            for name in ("sym-lib-table", "fp-lib-table"):
                self.assertTrue(os.path.samefile(project / name, shared / name))

    def test_legacy_models_path_points_to_models_directory(self) -> None:
        with tempfile.TemporaryDirectory() as raw_dir:
            root = Path(raw_dir)
            project = root / "project"
            models = root / "shared" / "3dmodels"
            project.mkdir()

            ensure_project_legacy_models_link(project, models)

            self.assertTrue((project / "EASYEDA_MODELS").exists())
            self.assertTrue(os.path.samefile(project / "EASYEDA_MODELS", models))


if __name__ == "__main__":
    unittest.main()
