"""Launch from a standalone package or a symlink to the development checkout."""

import json
from pathlib import Path
import sys

PLUGIN_DIR = Path(__file__).resolve().parent
SOURCE_ROOT = PLUGIN_DIR if (PLUGIN_DIR / "src").is_dir() else PLUGIN_DIR.parent
sys.path.insert(0, str(SOURCE_ROOT))

from src.core.kicad_ipc import KicadIpcProvider
from src.core.single_instance import SingleInstanceCoordinator


def main(*, schematic=False):
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text("utf8"))
    identifier = manifest["identifier"]
    # The PCB and schematic editors can share one KiCad socket.
    key = identifier + ".schematic" if schematic else identifier
    coordinator = SingleInstanceCoordinator.for_kicad_environment(key)
    try:
        if not coordinator.acquire():
            return 0
        provider_type = KicadIpcProvider
        if schematic:
            from src.core.schematic_ipc import SchematicIpcProvider

            provider_type = SchematicIpcProvider
        provider = provider_type.connect(identifier)
        provider.prepare_environment()
        project = provider.get_project_context().project_path
        if not project.is_dir():
            raise RuntimeError(f"KiCad project directory is unavailable: {project}")

        from src.qt6.__main__ import run_window

        if schematic:
            return run_window(project, name=manifest["name"] + " · Schematic",
                              coordinator=coordinator, schematic=provider)
        return run_window(project, name=manifest["name"], coordinator=coordinator)
    finally:
        coordinator.close()


if __name__ == "__main__":
    sys.exit(main())
