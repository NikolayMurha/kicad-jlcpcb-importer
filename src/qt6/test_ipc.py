"""Exercise the QT plugin through its development symlink without a live host."""

import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ..core.kicad_ipc import PLUGIN_IDENTIFIER
from ..core.schematic_ipc import SchematicIpcProvider, placement_point, project_symbol
from ..core.single_instance import SingleInstanceCoordinator
from ..core.test_kicad_ipc import _FakeClient


class QtPluginTest(unittest.TestCase):
    def test_schematic_action_needs_no_board(self):
        root = Path(__file__).resolve().parents[2]
        plugin = root / "qt-plugin"
        manifest = json.loads((plugin / "plugin.json").read_text("utf8"))
        action, = [item for item in manifest["actions"] if item["scopes"] == ["schematic"]]
        identifier = manifest["identifier"]
        client = _FakeClient(str(root))
        client.get_board = Mock(side_effect=AssertionError("PCB access"))
        client.get_version = Mock(return_value=SimpleNamespace(major=10, minor=99, patch=0, full_version="10.99"))
        client.ping = Mock()
        client.get_plugin_settings_path = Mock(return_value=str(root))
        document = SimpleNamespace(project=SimpleNamespace(path=str(root), name="demo"))
        client.get_open_documents = Mock(return_value=[document])
        run_window = Mock(return_value=0)
        modules = {
            "kipy": SimpleNamespace(KiCad=Mock(return_value=client)),
            "kipy.kicad": SimpleNamespace(DocumentType=SimpleNamespace(DOCTYPE_SCHEMATIC=2)),
            "src.qt6.__main__": SimpleNamespace(run_window=run_window),
        }
        with patch.dict(sys.modules, modules), patch.object(sys, "path", [str(plugin), *sys.path]), \
                patch.dict(os.environ, KICAD_API_SOCKET="simulated"), \
                patch.object(SingleInstanceCoordinator, "for_kicad_environment") as factory:
            with self.assertRaises(SystemExit) as exit_status:
                runpy.run_path(str(plugin / action["entrypoint"]), run_name="__main__")
            self.assertEqual(exit_status.exception.code, 0)
            factory.assert_called_once_with(identifier + ".schematic")
            client.get_plugin_settings_path.assert_called_once_with(identifier)
            self.assertEqual(run_window.call_args.args, (root,))
            provider = run_window.call_args.kwargs["schematic"]
            self.assertIsInstance(provider, SchematicIpcProvider)
            self.assertIs(provider.check_project(), document)
            client.get_open_documents.assert_called_with(2)
            document.project.name = "other"
            with self.assertRaisesRegex(RuntimeError, "project changed"):
                provider.check_project()
            client.get_open_documents.return_value = []
            with self.assertRaisesRegex(RuntimeError, "single saved schematic"):
                provider.check_project()
            client.get_board.assert_not_called()

    def test_symbol_lookup_prefers_configured_library_and_uses_table_alias(self):
        with TemporaryDirectory(dir=".") as temp:
            root = Path(temp).resolve()
            entries = []
            for name in ("A", "B"):
                (root / f"{name}.kicad_sym").write_text(
                    '(kicad_symbol_lib (symbol "Part" (property "Supplier Part" "C1002" (at 0 0 0))))'
                )
                entries.append(f'(lib (name "Lib{name}")(type "KiCad")(uri "${{KIPRJMOD}}/{name}.kicad_sym"))')
            (root / "sym-lib-table").write_text("(sym_lib_table " + " ".join(entries) + ")")
            target = root / "B.kicad_sym"
            self.assertEqual(project_symbol(root, "C1002", target), ("LibB:Part", target))
            self.assertIsNone(project_symbol(root, "C1003", target))
            with self.assertRaisesRegex(ValueError, "Multiple symbols"):
                project_symbol(root, "C1002", root / "Other.kicad_sym")

    def test_placement_avoids_anchors_and_wire_segments(self):
        def point(x):
            return SimpleNamespace(x=x * 25_400_000, y=25_400_000)

        items = [SimpleNamespace(position=point(1)), SimpleNamespace(start=point(4), end=point(2))]
        self.assertEqual(placement_point(items), (127.0, 25.4))

    def test_separate_plugin_launches_current_board(self):
        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=root) as temp:
            project = Path(temp)
            plugin = project / "kicad-jlcpcb-importer-QT"
            plugin.symlink_to(root / "qt-plugin", target_is_directory=True)
            manifest = json.loads((plugin / "plugin.json").read_text("utf8"))
            identifier = manifest["identifier"]
            self.assertNotEqual(identifier, PLUGIN_IDENTIFIER)
            action = manifest["actions"][0]
            self.assertEqual(action["name"], "JLCPCB Importer QT")
            self.assertEqual(action["scopes"], ["pcb"])
            for key in ("icons-dark", "icons-light"):
                for icon in action[key]:
                    self.assertTrue((plugin / icon).is_file())

            client = _FakeClient(str(project))
            client.ping = Mock()
            client.get_plugin_settings_path = Mock(return_value=str(project / "settings"))
            client.get_kicad_binary_path = Mock(return_value=str(project / "kicad-cli"))
            api = SimpleNamespace(KiCad=Mock(return_value=client))
            run_window = Mock(return_value=0)
            modules = {"kipy": api, "src.qt6.__main__": SimpleNamespace(run_window=run_window)}
            with patch.dict(sys.modules, modules), patch.object(sys, "path", list(sys.path)), \
                    patch.dict(os.environ, KICAD_API_SOCKET="simulated"), \
                    patch.object(SingleInstanceCoordinator, "for_kicad_environment") as factory:
                entry = runpy.run_path(str(plugin / action["entrypoint"]))
                self.assertEqual(entry["main"](), 0)
                factory.assert_called_once_with(identifier)
                client.get_plugin_settings_path.assert_called_once_with(identifier)
                self.assertEqual(api.KiCad.call_args.kwargs["client_name"], identifier)
                run_window.assert_called_once_with(
                    project, name=manifest["name"], coordinator=factory.return_value
                )
                factory.return_value.close.assert_called_once()
