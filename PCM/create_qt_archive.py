"""Build the KiCad IPC Qt ZIP from the committed source tree."""

from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED


def build():
    root = Path(__file__).resolve().parents[1]

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root)

    revision = git("rev-parse", "HEAD").decode().strip()
    version = git("show", revision + ":qt-plugin/VERSION").decode().strip()
    if not re.fullmatch(r"qt6-\d{4}\.\d{2}\.\d{2}(?:-beta\.\d+)?", version):
        raise ValueError("Expected qt6-YYYY.MM.DD or qt6-YYYY.MM.DD-beta.N")
    folder = PurePosixPath("kicad-jlcpcb-importer-QT")
    output = root / "cache" / f"JLCPCB-Importer-QT-{version[4:]}.zip"
    output.parent.mkdir(exist_ok=True)
    paths = git("ls-tree", "-r", "--name-only", revision, "--", "LICENCE.md", "qt-plugin", "src/core",
                "src/importers", "src/qt6", "src/__init__.py", "src/ui/__init__.py",
                "src/ui/footprint_editor.py", "src/ui/symbol_editor.py", "src/cli.py", "settings.default.json",
                "icons/mdi-check.png", "icons/mdi-magnify.png", "icons/mdi-chevron-down.png")
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name in paths.decode().splitlines():
            path = PurePosixPath(name)
            if path.name.startswith("test_") or path.suffix not in {
                ".py", ".png", ".svg", ".qml", ".json", ".txt"
            } and name not in {"qt-plugin/VERSION", "LICENCE.md"}:
                continue
            # Ship the shared standalone launcher with KiCad 10's stable API.
            # The qt-plugin-10 development launcher itself needs the checkout.
            source = name
            if name in {"qt-plugin/plugin.json", "qt-plugin/requirements.txt"}:
                source = "qt-plugin-10/" + path.name
            data = git("show", f"{revision}:{source}")
            target = name.removeprefix("qt-plugin/")
            archive.writestr(str(folder / target), data)
            if name == "qt-plugin/chip_48.png":
                # QML and the standalone window use the development asset path.
                archive.writestr(str(folder / name), data)
    print(sha256(output.read_bytes()).hexdigest(), output.name)


if __name__ == "__main__":
    build()
