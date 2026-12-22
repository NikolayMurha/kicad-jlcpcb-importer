"""Extract unique labels for offline review before updating approved_labels.json."""

from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from .attributes import METADATA, _UNITS, attribute_name, attribute_value
from .db_source import SourceDatabase
from .labels import HAN, needs_review

# Identifiers and supplier descriptions are not technical vocabularies.
EXCLUDED = METADATA | {"Manufacturer", "Product Name", "LCSC Part Number", "LCSC Stock",
                       "LCSC Quantity 1", "LCSC Quantity 3"}
EMPTY = {"", "-", "—", "N/A", "null"}


def _observations(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='attribute_values'").fetchone():
            if db.execute("SELECT 1 FROM build_meta WHERE key='attribute_normalization'").fetchone():
                raise ValueError("Review the unnormalized input to retain supplier spellings")
            yield from db.execute("""SELECT a.name,v.label,c.category,c.subcategory,v.part_count
                FROM attribute_values v JOIN attributes a ON a.id=v.attribute_id
                JOIN attribute_categories c ON c.id=a.category_id""")
            return
    for part in SourceDatabase(path, include_not_present=True).iter_parts():
        fields = part.lcsc_attributes if part.lcsc_attributes is not None else part.jlc_attributes
        for key, value in {**fields, "Package": part.package}.items():
            if isinstance(value, (str, int, float)):
                yield key, str(value).strip(), part.category, part.subcategory, 1


def _inventory(path, db):
    db.execute("""CREATE TABLE inventory(
        field TEXT, raw TEXT, category TEXT, subcategory TEXT, occurrences INTEGER,
        PRIMARY KEY(field,raw,category,subcategory)) WITHOUT ROWID""")
    data = ((key, text, first, second, n)
            for key, text, first, second, n in _observations(path)
            if attribute_name(key) not in EXCLUDED and text not in EMPTY)
    db.executemany("""INSERT INTO inventory VALUES (?,?,?,?,?)
        ON CONFLICT(field,raw,category,subcategory)
        DO UPDATE SET occurrences=occurrences+excluded.occurrences""", data)
    db.commit()


def _groups(db):
    """One record per spelling and field. Include the most frequent category contexts."""
    for field, count, size in db.execute("""SELECT field,sum(occurrences),count(DISTINCT raw)
            FROM inventory GROUP BY field ORDER BY 2 DESC,1"""):
        name = attribute_name(field)
        yield {"kind": "name", "raw": field, "label": name, "count": count, "choices": size}
        for raw, n, samples in db.execute("""SELECT raw,sum(occurrences),count(*) FROM inventory
                WHERE field=? GROUP BY raw ORDER BY 2 DESC,1""", (field,)):
            label = attribute_value(name, raw)
            contexts = db.execute("""SELECT category,subcategory,occurrences FROM inventory
                WHERE field=? AND raw=? ORDER BY 3 DESC,1,2 LIMIT 3""", (field, raw)).fetchall()
            yield {"kind": "value", "field": name, "source_field": field, "raw": raw,
                   "label": label, "count": n, "contexts": contexts, "category_count": samples}


def export(source: Path, directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    stats = dict(occurrences=0, names=0, values=0, han=0, unresolved=0, affected=0)
    with closing(sqlite3.connect(directory / "inventory.sqlite3")) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        _inventory(source, db)
        db.execute("""CREATE TABLE labels(
            field TEXT, raw TEXT, label TEXT, hits INTEGER, group_key TEXT)""")
        with (directory / "vocabulary.jsonl").open("w", encoding="utf-8") as out, \
                (directory / "translate.jsonl").open("w", encoding="utf-8") as pending:
            for row in _groups(db):
                raw, label = row["raw"], row["label"]
                if row["kind"] == "name":
                    stats["names"] += 1
                else:
                    stats["values"] += 1
                    stats["occurrences"] += row["count"]
                    # Never suggest merging opposite signs, SI prefixes or part codes.
                    key = label
                    if row["field"] not in _UNITS and row["field"] != "Package" and not re.search(r"[0-9]", label):
                        key = re.sub(r"(?<=[a-z])[-_](?=[a-z])", " ", " ".join(label.casefold().split()))
                    db.execute("INSERT INTO labels VALUES(?,?,?,?,?)",
                               (row["field"], raw, label, row["count"], key))
                line = json.dumps(row, ensure_ascii=False) + "\n"
                out.write(line)
                if HAN.search(raw):
                    stats["han"] += 1
                    if needs_review(row.get("field"), label):
                        stats["unresolved"] += 1
                        stats["affected"] += row["count"]
                        pending.write(line)
        db.execute("CREATE INDEX by_label ON labels(field,group_key)")
        db.commit()
        with (directory / "variants.jsonl").open("w", encoding="utf-8") as out:
            for field, key, n in db.execute("""SELECT field,group_key,sum(hits) FROM labels
                    WHERE label!='Unclassified' GROUP BY field,group_key
                    HAVING count(DISTINCT label)>1 ORDER BY 3 DESC,1,2"""):
                choices = db.execute("""SELECT label,sum(hits) FROM labels WHERE field=? AND group_key=?
                        GROUP BY label ORDER BY 2 DESC,1""", (field, key)).fetchall()
                out.write(json.dumps(dict(field=field, count=n, choices=choices), ensure_ascii=False)+"\n")
    (directory / "summary.json").write_text(json.dumps(stats, indent=2)+"\n", encoding="utf-8")
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path, help="New output directory for local review")
    args = parser.parse_args()
    print(export(args.source, args.directory))
