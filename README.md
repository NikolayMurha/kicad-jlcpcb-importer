# JLCPCB parts catalog

The `catalog` branch builds one SQLite catalog for Classic and Qt.
See [catalog compatibility](db_build/README.md) for the schema, legacy
Pages chunks, full release archive and rolling cache.

## Test the builder

The tests exercise the real plugin downloader and installer. From this
branch, point `PYTHONPATH` at the root of a Classic or Qt checkout.
Run these commands in a Python environment with SQLite FTS5 support.

```sh
python3 -m pip install humanize click
PYTHONPATH=/path/to/plugin CATALOG_PROGRESS=0 python3 -m unittest discover -s db_build/tests
```

Pushes and pull requests to `catalog` test both `main` and `qt6`.
The tests use small fixtures and do not publish data.

## Publication

The [daily workflow](https://github.com/NikolayMurha/kicad-jlcpcb-importer/blob/main/.github/workflows/update_parts_database.yml)
runs at 05:00 UTC or by manual dispatch from `main`. After the split is
merged into `main`, each run checks out `catalog` and deploys from the
same commit it built. Review changes to this branch as production code.
The `database` branch stores generated metadata only.
