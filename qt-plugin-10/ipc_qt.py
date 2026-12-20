"""Run the shared Qt launcher with KiCad 10's stable Python dependencies."""

from pathlib import Path
import runpy


def main(*, schematic=False):
    launcher = Path(__file__).resolve().parents[1] / "qt-plugin" / "ipc_qt.py"
    return runpy.run_path(str(launcher))["main"](schematic=schematic)


if __name__ == "__main__":
    raise SystemExit(main())
