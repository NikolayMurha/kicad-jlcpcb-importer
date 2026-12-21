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
from ..core.schematic_ipc import SchematicIpcProvider, _stage_client, placement_point, project_symbol
from ..core.single_instance import SingleInstanceCoordinator
from ..core.test_kicad_ipc import _FakeClient


class _ApiError(Exception):
    code = 5


def _schematic_modules(client, run_window):
    return {
        "kipy": SimpleNamespace(KiCad=Mock(return_value=client)),
        "kipy.kicad": SimpleNamespace(DocumentType=SimpleNamespace(DOCTYPE_SCHEMATIC=2),
                                      DocumentSpecifier=SimpleNamespace),
        "kipy.errors": SimpleNamespace(ApiError=_ApiError),
        "kipy.proto.common.envelope_pb2": SimpleNamespace(AS_UNHANDLED=5),
        "src.qt6.__main__": SimpleNamespace(run_window=run_window),
    }


class QtPluginTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "Unix socket paths")
    def test_stage_socket_is_short_and_cleaned_up_on_timeout(self):
        server = Mock()
        factory = Mock(return_value=server)
        server.wait_for_ready.side_effect = TimeoutError("not ready")
        modules = {"kipy": SimpleNamespace(KiCad=Mock()), "kipy.server": SimpleNamespace(KiCadServer=factory)}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, KICAD_API_SOCKET="ipc:///test/editor.sock"), \
                patch("src.core.schematic_ipc.TemporaryDirectory") as folder:
            folder.return_value.__enter__.return_value = "/test/private"
            with self.assertRaisesRegex(TimeoutError, "not ready"):
                with _stage_client("kicad-cli", Path("і" * 55), 15000):
                    self.fail("A failed server must not reach placement")
            factory.assert_called_once_with("kicad-cli", socket_path="/test/private/api")
            folder.return_value.__exit__.assert_called_once()
            server.stop.assert_called_once()

    def test_placement_only_waits_for_target_library(self):
        types = SimpleNamespace(LT_SYMBOL=1, LTS_PROJECT=2, LLS_LOADING=3, LLS_LOADED=4)
        client = Mock()
        provider = SchematicIpcProvider(client)
        client.get_library_statuses.return_value = [
            SimpleNamespace(nickname="Other", status=types.LLS_LOADING),
            SimpleNamespace(nickname="Test", status=types.LLS_LOADED),
        ]
        client.get_library_symbols.return_value = ["Test:Part"]
        with patch.dict(sys.modules, {"kipy.proto.common.types.library_types_pb2": types}):
            self.assertTrue(provider._editor_has_symbol("Test:Part", False))
            client.reload_library.assert_not_called()
            self.assertTrue(provider._editor_has_symbol("Test:Part", True))
            client.reload_library.assert_called_once_with(types.LT_SYMBOL, types.LTS_PROJECT, ["Test"])
            self.assertFalse(provider._editor_has_symbol("New:Part", True))
            client.wait_for_libraries.assert_not_called()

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
        modules = _schematic_modules(client, run_window)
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

    def test_schematic_10_uses_manager_directory_without_board_or_placement(self):
        plugin = Path(__file__).resolve().parents[2] / "qt-plugin-10"
        manifest = json.loads((plugin / "plugin.json").read_text("utf8"))
        action, = [a for a in manifest["actions"] if a["scopes"] == ["schematic"]]
        with TemporaryDirectory(dir=".") as temp:
            project = Path(temp).resolve()
            (project / "Demo.kicad_pro").write_text("{}")
            client = _FakeClient(str(project))
            client.ping = Mock()
            client.get_board = Mock(side_effect=AssertionError("PCB access"))
            client.get_project = Mock()
            expand = client.get_project.return_value.expand_text_variables
            expand.return_value = [str(project), "Demo"]
            run_window = Mock(return_value=0)
            with patch.dict(sys.modules, _schematic_modules(client, run_window)), \
                    patch.object(sys, "path", [str(plugin), *sys.path]), \
                    patch.dict(os.environ, KICAD_API_SOCKET="simulated"), \
                    patch.object(SingleInstanceCoordinator, "for_kicad_environment"):
                with self.assertRaises(SystemExit) as status:
                    runpy.run_path(str(plugin / action["entrypoint"]), run_name="__main__")
                self.assertEqual(status.exception.code, 0)
                self.assertEqual(run_window.call_args.args, (project,))
                self.assertIsNone(run_window.call_args.kwargs["schematic"])
                self.assertEqual(os.environ["KIPRJMOD"], str(project))
                client.get_board.assert_not_called()
                expand.return_value = ["${KIPRJMOD}", "Demo"]
                self.assertEqual(SchematicIpcProvider.for_launch("test"), (None, None))

    def test_standalone_schematic_asks_for_project_only_for_missing_api(self):
        client = Mock()
        client.ping.side_effect = _ApiError()
        with patch.dict(sys.modules, _schematic_modules(client, Mock())), \
                patch.dict(os.environ, KICAD_API_SOCKET="simulated", KICAD_USER_SETTINGS_PATH="settings"):
            self.assertEqual(SchematicIpcProvider.for_launch("test"), (None, None))
            self.assertEqual(Path(os.environ["JLCPCB_PLUGIN_SETTINGS_PATH"]), Path("settings/plugins/test"))
            client.ping.side_effect.code = 6
            with self.assertRaises(_ApiError):
                SchematicIpcProvider.for_launch("test")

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

    def test_placement_uses_sheet_center_without_selection(self):
        self.assertEqual(placement_point([], [], (297_000_000, 210_000_000)), (148.59, 105.41))
        self.assertEqual(placement_point([], [], (210_000_000, 297_000_000)), (105.41, 148.59))

    def test_placement_nearest_to_selected_group(self):
        def point(x):
            return SimpleNamespace(x=x * 25_400_000, y=50_800_000)

        group = [SimpleNamespace(position=point(x)) for x in (1, 2, 5)]
        sheet = (297_000_000, 210_000_000)
        self.assertEqual(placement_point(group, group, sheet), (76.2, 50.8))
        wire = SimpleNamespace(start=point(5), end=point(1))
        self.assertEqual(placement_point([*group, wire], group, sheet), (76.2, 36.83))
        self.assertEqual(placement_point(group, group[:1], sheet), (25.4, 36.83))

    def test_placement_allows_for_pins_and_sheet_rectangles(self):
        page = (127_000_000, 127_000_000)
        origin = SimpleNamespace(x=25_400_000, y=63_500_000)
        large = SimpleNamespace(pins=[SimpleNamespace(position=SimpleNamespace(x=30_480_000, y=0))])
        symbol = SimpleNamespace(position=origin, definition=large)
        self.assertEqual(placement_point([symbol], [], page), (69.85, 63.5))
        anchor = SimpleNamespace(position=SimpleNamespace(x=30_480_000, y=63_500_000))
        self.assertEqual(placement_point([anchor], [], page, large), (67.31, 63.5))
        block = SimpleNamespace(position=SimpleNamespace(x=0, y=0),
                                size=SimpleNamespace(x=page[0], y=page[1]))
        with self.assertRaisesRegex(ValueError, "No clear placement point"):
            placement_point([block], [], page)

    def test_separate_plugin_launches_current_board(self):
        root = Path(__file__).resolve().parents[2]
        for directory in ("qt-plugin-10", "qt-plugin"):
            with self.subTest(directory=directory):
                self._check_board_launch(root, directory)

    def _check_board_launch(self, root, directory):
        with TemporaryDirectory(dir=root) as temp:
            project = Path(temp)
            plugin = project / "kicad-jlcpcb-importer-QT"
            plugin.symlink_to(root / directory, target_is_directory=True)
            manifest = json.loads((plugin / "plugin.json").read_text("utf8"))
            identifier = manifest["identifier"]
            self.assertNotEqual(identifier, PLUGIN_IDENTIFIER)
            if directory == "qt-plugin-10":
                nightly = json.loads((root / "qt-plugin" / "plugin.json").read_text("utf8"))
                self.assertEqual(identifier, nightly["identifier"])
                self.assertEqual(manifest["actions"][0], nightly["actions"][0])
                self.assertTrue((plugin / "requirements.txt").is_file())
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
                with self.assertRaises(SystemExit) as status:
                    runpy.run_path(str(plugin / action["entrypoint"]), run_name="__main__")
                self.assertEqual(status.exception.code, 0)
                factory.assert_called_once_with(identifier)
                client.get_plugin_settings_path.assert_called_once_with(identifier)
                self.assertEqual(api.KiCad.call_args.kwargs["client_name"], identifier)
                run_window.assert_called_once_with(
                    project, name=manifest["name"], coordinator=factory.return_value
                )
                factory.return_value.close.assert_called_once()
