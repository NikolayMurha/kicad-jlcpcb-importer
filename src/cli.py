"""Search the local catalog or import LCSC parts without KiCad or Qt."""

import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from .core.bom_parser import parse_bom_lcsc_ids
from .core.catalog import Catalog
from .core.part_search import parse_lcsc_ids
from .core.plugin_paths import PLUGIN_PATH, get_plugin_data_path
from .core.standalone import import_parts, load_settings


def positive_number(raw):
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def run(args):
    catalog = Catalog(get_plugin_data_path() / "parts-fts5.db")
    if args.command == "search":
        catalog.info()
        return catalog.search(vars(args))[:args.limit], 0

    project = args.project.resolve()
    if not project.is_dir():
        raise ValueError("Expected an existing project directory")
    settings = load_settings(project)
    general = settings["general"]
    if args.format:
        general["lib_format"] = args.format
    if args.scope:
        if args.scope != general["library_scope"] and not args.lib_path:
            general["lib_path"] = "${KIPRJMOD}/../library" if args.scope == "shared" else "${KIPRJMOD}/libraries"
        general["library_scope"] = args.scope
    if args.lib_path:
        general["lib_path"] = args.lib_path
    if args.prefix:
        general["lib_prefix"] = args.prefix
    codes = list(args.ids)
    if args.bom:
        codes.extend(parse_bom_lcsc_ids(args.bom))
    ids = parse_lcsc_ids(",".join(codes))
    if not ids:
        raise ValueError("Expected LCSC IDs or a BOM containing LCSC IDs")
    result = dict(project=str(project), ids=ids, dry_run=args.dry_run,
                  settings={key: general[key] for key in ("lib_format", "library_scope", "lib_path", "lib_prefix")})
    if args.dry_run:
        return result, 0
    catalog.info()
    host = SimpleNamespace(project_path=project, settings=settings, library=catalog,
                           log=lambda msg: print(str(msg).rstrip(), file=sys.stderr))
    result["results"] = import_parts(host, ids)
    return result, int(not all(item["ok"] for item in result["results"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="command")
    search = sub.add_parser("search", help="Return catalog records as JSON")
    search.add_argument("keyword")
    for key in ("manufacturer", "category", "subcategory", "package", "part-no", "solder-joints"):
        search.add_argument("--" + key)
    for key in ("stock", "basic", "extended"):
        search.add_argument("--" + key, action="store_true")
    search.add_argument("--qty", type=positive_number, default=1)
    search.add_argument("--limit", type=positive_number, default=20)
    imp = sub.add_parser("import", help="Download and import parts into a project")
    imp.add_argument("ids", nargs="*")
    imp.add_argument("--project", type=Path, default=Path.cwd())
    imp.add_argument("--bom", type=Path)
    imp.add_argument("--format", choices=["kicad", "easyeda_pro"])
    imp.add_argument("--scope", choices=["project", "shared", "system"])
    imp.add_argument("--lib-path")
    imp.add_argument("--prefix")
    imp.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if (PLUGIN_PATH / "lib").is_dir():
        sys.path.append(str(PLUGIN_PATH / "lib"))
    try:
        with redirect_stdout(sys.stderr):
            result, status = run(args)
    except Exception as exc:
        result, status = {"error": str(exc)}, 2
    print(json.dumps(result, ensure_ascii=False, default=str))
    return status


if __name__ == "__main__":
    sys.exit(main())
