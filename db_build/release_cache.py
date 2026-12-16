"""Download and rotate only verified catalog-cache release assets using gh."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from .progress import report, stage


TAG = "catalog-cache"
ASSET = re.compile(r"merged-cache(?:-[0-9]+-[0-9]+)?\.zip")


def snapshots(assets):
    return sorted(
        (a for a in assets if ASSET.fullmatch(a["name"]) and a["state"] == "uploaded"),
        key=lambda a: a["id"], reverse=True,
    )


def listing():
    result = subprocess.check_output(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/releases/tags/{TAG}"]
    )
    release = json.loads(result)
    if not release["prerelease"] or release["draft"]:
        raise ValueError("Expected a published cache prerelease")
    assets = snapshots(release["assets"])
    if not assets:
        raise ValueError("Missing seed archive")
    return assets


def verify(path: Path, asset: dict):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    if path.stat().st_size != asset["size"] or "sha256:" + digest.hexdigest() != asset["digest"]:
        raise ValueError("Cache release checksum or length mismatch")


def download(path: Path):
    latest = listing()[0]
    with stage(f"Download {latest['name']}", output=path):
        subprocess.run(["gh", "release", "download", TAG, "--pattern", latest["name"],
                        "--output", str(path)], check=True)
    with stage("Verify release cache SHA-256"):
        verify(path, latest)
    print(latest["id"])


def publish(path: Path, previous_id: int):
    if not ASSET.fullmatch(path.name) or path.name == "merged-cache.zip":
        raise ValueError("Expected a unique cache asset name")
    before = listing()
    if before[0]["id"] != previous_id:
        raise ValueError("Cache changed during build")
    with stage(f"Upload {path.name} ({path.stat().st_size / 2**20:.1f} MiB)"):
        subprocess.run(["gh", "release", "upload", TAG, str(path)], check=True)
    after = listing()
    if after[0]["name"] != path.name or (
        [a["id"] for a in after[1:]] != [a["id"] for a in before]
    ):
        raise ValueError("Unexpected cache release change")
    with stage("Verify uploaded cache SHA-256"):
        verify(path, after[0])
    for expired in after[2:]:
        report(f"Pruning old snapshot {expired['name']}")
        subprocess.run(["gh", "api", "--method", "DELETE",
                        f"repos/{{owner}}/{{repo}}/releases/assets/{expired['id']}"], check=True)
    if [item["id"] for item in listing()] != [after[0]["id"], previous_id]:
        raise ValueError("Cache rotation failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--publish-after", type=int)
    options = parser.parse_args()
    if options.publish_after is None:
        download(options.path)
    else:
        publish(options.path, options.publish_after)
