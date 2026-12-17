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
from ..core.single_instance import SingleInstanceCoordinator
from ..core.test_kicad_ipc import _FakeClient


class QtPluginTest(unittest.TestCase):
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
