"""Common project configuration and batch import for Qt and the CLI."""

import json
import sys

from .plugin_paths import PLUGIN_PATH
from .part_search import parse_lcsc_ids


def merge(base, overrides):
    result = base.copy()
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            value = merge(result[key], value)
        result[key] = value
    return result


def load_settings(project):
    defaults = json.loads((PLUGIN_PATH / "settings.default.json").read_text("utf8"))
    if project is None:
        return defaults
    config = project / "jlcpcb_importer.json"
    saved = json.loads(config.read_text("utf8")) if config.exists() else {}
    if not isinstance(saved, dict) or not isinstance(saved.get("general", {}), dict):
        raise ValueError("Invalid project settings")
    return merge(defaults, saved)


def import_parts(host, codes, progress=None, *, on_state=None):
    from ..importers.importer import EasyedaImporter

    ids = parse_lcsc_ids(",".join(codes))
    if not ids:
        raise ValueError("Expected LCSC IDs such as C1002")
    importer = EasyedaImporter(host.project_path, sys.executable, host,
                               host.settings["general"]["library_scope"])
    results = []
    for index, code in enumerate(ids, 1):
        if on_state:
            on_state(code, "importing", "")
        host.log(f"Importing {code} ({index}/{len(ids)})")
        try:
            ok, path = importer.import_part(code)
            item = dict(code=code, ok=bool(ok), path=str(path),
                        artifacts=getattr(importer, "last_artifacts", {}) if ok else {})
            if not ok:
                item["error"] = str(getattr(importer, "last_error", None) or "Import failed")
            host.log(f"{code} · {path} · {item['artifacts']}" if ok else f"{code} failed")
        except Exception as exc:
            item = dict(code=code, ok=False, error=str(exc))
            host.log(f"{code}: {exc}")
        results.append(item)
        if on_state:
            on_state(code, "imported" if item["ok"] else "failed", item.get("error", ""))
        if progress:
            progress(100 * index / len(ids))
    return results
