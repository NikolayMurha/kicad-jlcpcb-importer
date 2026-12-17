import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.importers.easyedapro.importer import EasyedaProImporter
from src.importers.kicad.importer import KicadImporter


class ImportArtifactDetectionTests(unittest.TestCase):
    def test_kicad_artifacts_follow_imported_symbol_footprint_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Test.pretty").mkdir()
            (root / "models").mkdir()
            (root / "models" / "Part.step").write_bytes(b"STEP")
            (root / "Test.kicad_sym").write_text(
                '(kicad_symbol_lib\n'
                '  (symbol "PART"\n'
                '    (property "Footprint" "Test:PART_FP" )\n'
                '    (property "LCSC Part" "C1234" )\n'
                '  )\n'
                ')\n',
                encoding="utf-8",
            )
            (root / "Test.pretty" / "PART_FP.kicad_mod").write_text(
                '(footprint "PART_FP"\n  (model "${KIPRJMOD}/models/Part.step")\n)\n',
                encoding="utf-8",
            )
            importer = object.__new__(KicadImporter)
            importer.project_path = root
            importer._compute_outputs = lambda _category: (
                root,
                root,
                root,
                "Test",
                root,
            )

            self.assertEqual(
                importer._detect_import_artifacts("C1234"),
                {"symbol": True, "footprint": True, "model_3d": True},
            )

            (root / "models" / "Part.step").unlink()
            self.assertEqual(
                importer._detect_import_artifacts("C1234"),
                {"symbol": True, "footprint": True, "model_3d": False},
            )

    def test_easyeda_artifacts_require_the_requested_entries_and_step_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            elibz = root / "Test.elibz"
            payload = {
                "devices": {
                    "device": {
                        "product_code": "C1234",
                        "attributes": {
                            "Symbol": "sym-1",
                            "Footprint": "fp-1",
                            "3D Model Title": "PART_MODEL",
                        },
                    }
                }
            }
            with zipfile.ZipFile(elibz, "w") as archive:
                archive.writestr("device.json", json.dumps(payload))
                archive.writestr("SYMBOL/sym-1.esym", "")
                archive.writestr("FOOTPRINT/fp-1.efoo", "")

            self.assertEqual(
                EasyedaProImporter._detect_import_artifacts("C1234", elibz, root),
                {"symbol": True, "footprint": True, "model_3d": False},
            )


if __name__ == "__main__":
    unittest.main()
