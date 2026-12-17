"""Wrap the published Qt plugin in the KiCad PCM directory layout."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

tag = sys.argv[1]
if not re.fullmatch(r"qt6-\d{4}\.\d{2}\.\d{2}(?:-beta\.\d+)?", tag):
    raise ValueError("Expected a Qt release tag")
source = Path(f"JLCPCB-Importer-QT-{tag[4:]}.zip")
dest = Path(f"KiCAD-PCM-QT-{tag[4:]}.zip")
pcm = Path(__file__).parent
metadata = json.loads((pcm / "qt-package.json").read_text())
metadata["versions"] = [dict(version=tag[4:].split("-")[0], status="testing", runtime="ipc",
                             platforms=["linux", "macos", "windows"], kicad_version="10.0",
                             keep_on_update=["^jlcpcb/.*", "^cache/.*"])]
prefix = "kicad-jlcpcb-importer-QT/"


def add(archive, name, data):
    item = ZipInfo(name)
    item.external_attr = 0o100644 << 16
    archive.writestr(item, data, compress_type=ZIP_DEFLATED)


with ZipFile(source) as src, ZipFile(dest, "w") as out:
    manifest = json.loads(src.read(prefix + "plugin.json"))
    if manifest["identifier"] != metadata["identifier"] or src.read(prefix + "VERSION").decode().strip() != tag:
        raise ValueError("Release identity mismatch")
    for name in src.namelist():
        if not name.startswith(prefix) or ".." in name.split("/") or "\\" in name:
            raise ValueError(name)
        if not name.endswith("/"):
            add(out, "plugins/" + name[len(prefix):], src.read(name))
    add(out, "resources/icon.png", (pcm / "qt-icon.png").read_bytes())
    add(out, "metadata.json", json.dumps(metadata, indent=4) + "\n")

with ZipFile(dest) as package:
    if any(item.external_attr >> 16 != 0o100644 for item in package.infolist()):
        raise ValueError("Unexpected permissions in Qt PCM archive")
    install_size = sum(item.file_size for item in package.infolist())

with open(os.environ["GITHUB_ENV"], "a") as env:
    print("DOWNLOAD_SHA256=" + sha256(dest.read_bytes()).hexdigest(), file=env)
    print("DOWNLOAD_SIZE=" + str(dest.stat().st_size), file=env)
    print("INSTALL_SIZE=" + str(install_size), file=env)
    print(f"DOWNLOAD_URL=https://github.com/NikolayMurha/kicad-jlcpcb-importer/releases/download/{tag}/{dest.name}", file=env)
