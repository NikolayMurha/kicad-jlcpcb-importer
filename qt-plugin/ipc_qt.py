"""KiCad development plugin. Resolve the checkout even when installed via symlink."""

import json
from pathlib import Path
import sys

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR.parent))

from src.core.kicad_ipc import KicadIpcProvider
from src.core.single_instance import SingleInstanceCoordinator


def main():
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text("utf8"))
    identifier = manifest["identifier"]
    coordinator = SingleInstanceCoordinator.for_kicad_environment(identifier)
    try:
        if not coordinator.acquire():
            return 0
        provider = KicadIpcProvider.connect(identifier)
        provider.prepare_environment()
        project = provider.get_project_context().project_path
        if not project.is_dir():
            raise RuntimeError(f"KiCad project directory is unavailable: {project}")

        from src.qt6.__main__ import run_window

        return run_window(project, name=manifest["name"], coordinator=coordinator)
    finally:
        coordinator.close()


if __name__ == "__main__":
    sys.exit(main())
