"""Run the shared Qt launcher with the PCB-only development manifest for KiCad 10."""

from pathlib import Path
import runpy


if __name__ == "__main__":
    launcher = Path(__file__).resolve().parents[1] / "qt-plugin" / "ipc_qt.py"
    runpy.run_path(str(launcher), run_name="__main__")
