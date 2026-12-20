"""Run with python3 -m src.qt6 [project-directory]."""

import argparse
import logging
import os
from pathlib import Path
import sys

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtQml import QQmlApplicationEngine

from .backend import Backend
from ..core.plugin_paths import PLUGIN_PATH


class ConsoleHandler(logging.Handler):
    """Forward worker logs through the backend's queued Qt signal."""

    def __init__(self, backend):
        super().__init__()
        self.backend = backend

    def emit(self, record):
        self.backend.log(self.format(record))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("--offline", action="store_true", help="Disable online actions and images")
    args = parser.parse_args()
    if not args.project.is_dir():
        parser.error("Project must be a directory")
    # Prefer installed packages. Older checkouts may also bundle import dependencies.
    if (PLUGIN_PATH / "lib").is_dir():
        sys.path.append(str(PLUGIN_PATH / "lib"))
    return run_window(args.project.resolve(), offline=args.offline)


class WindowEvents(QObject):
    """Deliver IPC callbacks on Qt's main thread."""

    activate = Signal()
    hostExited = Signal()

    def __init__(self, window, backend, coordinator):
        super().__init__()
        self.window = window
        self.backend = backend
        self.coordinator = coordinator
        self.closing = False
        self.window.closeAccepted.connect(self.begin_close)
        self.activate.connect(self.raise_window)
        self.hostExited.connect(self.close_when_idle)
        coordinator.set_activation_callback(self.activate.emit)

    @Slot()
    def begin_close(self):
        # A second click must start a fresh process even while Qt is still exiting.
        self.closing = True
        self.coordinator.stop_accepting()

    @Slot()
    def raise_window(self):
        if self.closing:
            return
        if self.window.windowState() == Qt.WindowState.WindowMinimized:
            self.window.showNormal()
        elif not self.window.isVisible():
            self.window.show()
        self.window.raise_()
        self.window.requestActivate()

    @Slot()
    def close_when_idle(self):
        if self.backend.busy:
            QTimer.singleShot(250, self.close_when_idle)
        else:
            self.window.close()


def run_window(project, *, offline=False, name="JLCPCB Importer", coordinator=None, schematic=None):
    QQuickStyle.setStyle("Fusion")
    if project is None:
        from PySide6.QtWidgets import QApplication, QFileDialog

        app = QApplication([sys.argv[0]])
        filename, _ = QFileDialog.getOpenFileName(
            None, "Choose the KiCad project for library imports", "",
            "KiCad project or root schematic (*.kicad_pro *.kicad_sch)"
        )
        if not filename:
            return 0
        project = Path(filename).resolve().parent
        os.environ["KIPRJMOD"] = str(project)
    else:
        app = QGuiApplication([sys.argv[0]])
    app.setApplicationName(name)
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parents[2] / "qt-plugin" / "chip_48.png")))
    backend = Backend(project, offline, schematic=schematic)
    handler = ConsoleHandler(backend)
    logger = logging.getLogger()
    logger.addHandler(handler)

    def configure_logging():
        debug = backend.settings["general"].get("debug_log", False)
        logger.setLevel(logging.DEBUG if debug else logging.INFO)

    backend.settingsChanged.connect(configure_logging)
    configure_logging()
    engine = QQmlApplicationEngine()
    backend.register_photos(engine)
    engine.setInitialProperties({"backend": backend})
    lifecycle = None
    try:
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("Main.qml"))))
        if not engine.rootObjects():
            return 1
        if coordinator is not None:
            from ..core.kicad_lifecycle import KicadLifecycleMonitor

            window = engine.rootObjects()[0]
            window.setTitle(f"{name}  ·  {project}")
            events = WindowEvents(window, backend, coordinator)
            window.closeAccepted.connect(lambda: app.exit(0))
            lifecycle = KicadLifecycleMonitor(events.hostExited.emit)
            lifecycle.start()
            QTimer.singleShot(0, events.raise_window)
        return app.exec()
    finally:
        if lifecycle is not None:
            lifecycle.close()
        logger.removeHandler(handler)
        backend.shutdown()
        del engine


if __name__ == "__main__":
    sys.exit(main())
