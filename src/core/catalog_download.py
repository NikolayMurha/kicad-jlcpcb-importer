"""Verified download of the full catalog. Partial files belong to one digest."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re

RELEASE_URL = (
    "https://github.com/NikolayMurha/kicad-jlcpcb-importer/"
    "releases/download/parts-database/"
)


def download_full_catalog(request, directory: Path, info: dict, progress) -> Path:
    schema = info["schema_version"]
    url = RELEASE_URL + f"parts-fts5-v{schema}.db.zip"
    size = info.get("archive_size")
    checksum = info.get("sha256")
    if (info.get("download_url") != url or type(size) is not int or size <= 0
            or not isinstance(checksum, str) or not re.fullmatch("[0-9a-f]{64}", checksum)):
        raise ValueError("Invalid full catalog download metadata")

    path = directory / f"catalog-{checksum}.part"
    for old in directory.glob("catalog-*.part"):
        if old != path and re.fullmatch(r"catalog-[0-9a-f]{64}\.part", old.name):
            old.unlink(missing_ok=True)
    if path.exists() and path.stat().st_size > size:
        path.unlink()
    digest = hashlib.sha256()
    with path.open("a+b") as target:
        target.seek(0)
        while data := target.read(1024 * 1024):
            digest.update(data)
        offset = target.tell()
        if offset < size:
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            with request.get(url, stream=True, timeout=300, headers=headers) as response:
                response.raise_for_status()
                if response.status_code == 206:
                    if response.headers.get("Content-Range") != f"bytes {offset}-{size-1}/{size}":
                        raise ValueError("Unexpected catalog byte range")
                elif response.status_code == 200:
                    target.seek(0)
                    target.truncate()
                    digest = hashlib.sha256()
                else:
                    raise ValueError("Unexpected catalog download response")
                for data in response.iter_content(chunk_size=1024 * 1024):
                    if target.tell() + len(data) > size:
                        raise ValueError("Catalog exceeds the manifest size")
                    target.write(data)
                    digest.update(data)
                    progress(target.tell() * 100.0 / size)
        if target.tell() != size:
            raise ValueError("Catalog download was interrupted. Retry to resume.")
    if digest.hexdigest() != checksum:
        path.unlink()
        raise ValueError("Catalog checksum mismatch. Retry after publication completes.")
    return path
