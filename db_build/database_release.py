"""Prepare a legacy Pages catalog and publish a verified full database ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from .progress import stage
from .release_cache import verify


TAG = "parts-database"
ACTIVE = "parts-fts5-v1.db.zip"
PREVIOUS = "parts-fts5-v1.previous.db.zip"
INFO = "database-info.json"
PAGES_LIMIT = 1_000_000_000


def check_pages(pages: Path) -> None:
    """Limit the whole upload, including space for tar headers and padding."""
    count = int((pages / "chunk_num_fts5.txt").read_text(encoding="utf-8"))
    chunks = {f"parts-fts5.db.zip.{i:03d}" for i in range(1, count + 1)}
    expected = chunks | {"chunk_num_fts5.txt", INFO}
    if not chunks or {p.name for p in pages.iterdir()} != expected:
        raise ValueError("Unexpected legacy Pages contents")
    total = sum((pages / name).stat().st_size for name in expected)
    print(f"Legacy Pages files: {total:,} bytes of {PAGES_LIMIT:,}", flush=True)
    if total + 1_000_000 > PAGES_LIMIT:
        raise ValueError("Legacy catalog exceeds Pages budget including tar overhead")


def prepare(work: Path, pages: Path, release: Path, repository: str) -> None:
    legacy = json.loads((pages / INFO).read_text(encoding="utf-8"))
    full = json.loads((work / INFO).read_text(encoding="utf-8"))
    if legacy["schema_version"] != 1 or full["schema_version"] != 1:
        raise ValueError("Expected schema 1 for both v1 catalogs")
    if not 0 < legacy["parts_count"] <= full["parts_count"]:
        raise ValueError("Invalid catalog counts")
    source = work / "parts-fts5.db.zip"
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        while data := stream.read(1024 * 1024):
            digest.update(data)
    full.update(
        download_url=f"https://github.com/{repository}/releases/download/{TAG}/{ACTIVE}",
        sha256=digest.hexdigest(),
        archive_size=source.stat().st_size,
        legacy=legacy,
    )
    payload = json.dumps(full, indent=2) + "\n"
    (pages / INFO).write_text(payload, encoding="utf-8")
    check_pages(pages)
    release.mkdir()
    source.rename(release / ACTIVE)
    (release / INFO).write_text(payload, encoding="utf-8")


def _assets():
    data = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/releases/tags/{TAG}"]
    ))
    if not data["prerelease"] or data["draft"]:
        raise ValueError("Expected the published Parts Database prerelease")
    return {asset["name"]: asset for asset in data["assets"] if asset["state"] == "uploaded"}


def _rename(asset, name):
    subprocess.run(["gh", "api", "--silent", "--method", "PATCH",
                    f"repos/{{owner}}/{{repo}}/releases/assets/{asset['id']}",
                    "-f", f"name={name}"], check=True)


def publish(release: Path):
    archive = release / ACTIVE
    manifest = release / INFO
    info = json.loads(manifest.read_text(encoding="utf-8"))
    verify(archive, {"size": info["archive_size"], "digest": "sha256:" + info["sha256"]})
    tags = json.loads(subprocess.check_output(
        ["gh", "release", "list", "--limit", "1000", "--json", "tagName"]
    ))
    if TAG not in {item["tagName"] for item in tags}:
        subprocess.run(["gh", "release", "create", TAG, "--prerelease", "--latest=false",
                        "--target", os.environ["GITHUB_SHA"], "--title", "Parts Database",
                        "--notes", "Full KiCad parts catalog, including archived components.",
                        str(archive), str(manifest)], check=True)
    else:
        assets = _assets()
        if assets.get(ACTIVE, {}).get("digest") != "sha256:" + info["sha256"]:
            # Keep the current asset online throughout the long upload.
            candidate = release / f"pending-{info['sha256']}.zip"
            if candidate.name not in assets:
                os.link(archive, candidate)
                subprocess.run(["gh", "release", "upload", TAG, str(candidate)], check=True)
                assets = _assets()
            verify(archive, assets[candidate.name])
            if ACTIVE in assets:
                if PREVIOUS in assets:
                    subprocess.run(["gh", "release", "delete-asset", TAG, PREVIOUS, "--yes"],
                                   check=True)
                _rename(assets[ACTIVE], PREVIOUS)
            try:
                _rename(assets[candidate.name], ACTIVE)
            except subprocess.CalledProcessError:
                if ACTIVE in assets and ACTIVE not in _assets():
                    _rename(assets[ACTIVE], ACTIVE)
                raise
        subprocess.run(["gh", "release", "upload", TAG, str(manifest), "--clobber"], check=True)
    published = _assets()
    verify(archive, published[ACTIVE])
    verify(manifest, published[INFO])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "publish"))
    args = parser.parse_args()
    if args.operation == "prepare":
        prepare(Path("db_build/db_working"), Path("pages"), Path("full"),
                os.environ["GITHUB_REPOSITORY"])
    else:
        with stage("Publish full catalog and verify GitHub SHA-256"):
            publish(Path("full"))
