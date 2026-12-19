"""KiCad Schematic Editor action. The PCB action remains usable with KiCad 10."""

from ipc_qt import main

if __name__ == "__main__":
    raise SystemExit(main(schematic=True))
