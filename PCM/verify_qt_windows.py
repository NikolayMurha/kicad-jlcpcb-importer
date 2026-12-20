"""Exercise the packaged Qt PCB action with a simulated KiCad client."""

import json
import os
from pathlib import Path
import runpy
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import Mock, patch


def main():
    root = Path("package/plugins").resolve()
    tag = os.environ["TAG"]
    assert (root / "VERSION").read_text(encoding="utf-8").strip() == tag
    manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
    action, = [a for a in manifest["actions"] if a["scopes"] == ["pcb"]]
    sys.path.insert(0, str(root))
    import kipy
    from PySide6.QtCore import QObject, QTimer
    from PySide6.QtGui import QGuiApplication
    from src.qt6 import __main__ as ui

    assert Path(ui.__file__).resolve().is_relative_to(root)
    project = Path("Test project").resolve()
    project.mkdir(exist_ok=True)
    client = Mock()
    client.get_version.return_value = SimpleNamespace(major=10, minor=0, patch=9, full_version="10.0.9")
    client.get_plugin_settings_path.return_value = str(project / "settings")
    client.get_kicad_binary_path.return_value = str(project / "kicad-cli.exe")
    client.get_board.return_value.document = SimpleNamespace(
        board_filename="demo.kicad_pcb", project=SimpleNamespace(path=str(project), name="demo")
    )
    os.environ["KICAD_API_SOCKET"] = "simulated"
    original = ui.WindowEvents.__init__
    verified = False

    def observe(self, window, backend, *args, **kwargs):
        original(self, window, backend, *args, **kwargs)

        def check():
            nonlocal verified
            try:
                print("Qt platform:", QGuiApplication.platformName())
                assert QGuiApplication.platformName() == os.environ["QT_QPA_PLATFORM"]
                assert window.isVisible()
                assert window.findChild(QObject, "results") is not None
                if (root / "src/qt6/CategoryPanel.qml").exists():
                    assert window.findChild(QObject, "categoryPanel") is not None
                assert backend.qtVersion == tag.removeprefix("qt6-")
                assert backend.project_path == project
                assert not backend.busy
                dialog = window.findChild(QObject, "downloadDialog")
                if dialog and dialog.property("visible"):
                    dialog.close()
                assert window.close()
                verified = True
            except Exception:
                traceback.print_exc()
                QGuiApplication.exit(1)

        QTimer.singleShot(2500, check)
        QTimer.singleShot(30000, lambda: QGuiApplication.exit(1))

    with patch.object(kipy, "KiCad", return_value=client), patch.object(ui.WindowEvents, "__init__", observe):
        try:
            runpy.run_path(str(root / action["entrypoint"]), run_name="__main__")
        except SystemExit as result:
            assert result.code == 0, result.code
    assert verified
    client.ping.assert_called_once()
    print(f"PASS: {tag} PCB launcher, QML window and close with simulated KiCad IPC")


if __name__ == "__main__":
    main()
