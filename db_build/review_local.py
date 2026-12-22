"""Audit every vocabulary entry with the same dictionary used by the database builder."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from .attributes import attribute_name, attribute_value
from .labels import needs_review
from .review_batches import _key, _rows


def spelling_candidates(terms):
    """Compare original spellings within each field. Never apply fuzzy matches."""
    for field, entries in terms.items():
        variants = defaultdict(list)
        for raw in entries:
            variants[raw.casefold()].append(raw)
        for full, (target, count) in entries.items():
            key = full.casefold()
            shorter = {key[:i] + key[i+1:] for i, ch in enumerate(key) if "a" <= ch <= "z"}
            for candidate in sorted(shorter & variants.keys()):
                for raw in variants[candidate]:
                    label, hits = entries[raw]
                    if label != target:
                        yield dict(field=field, raw=raw, count=hits, label=label,
                                   other=full, other_count=count, other_label=target)


def audit(directory: Path, output: Path):
    expected = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    fields, labels = {}, defaultdict(dict)
    seen = set()
    counts = {}
    spellings = defaultdict(dict)
    stats = Counter(names=0, values=0, occurrences=0)
    unresolved = Counter()
    phrases = Counter()
    output.mkdir(exist_ok=False, parents=True)
    with (output / "unresolved.jsonl").open("x", encoding="utf-8") as pending, \
            (output / "decisions.jsonl").open("x", encoding="utf-8") as out:
        for row in _rows(directory / "vocabulary.jsonl"):
            raw, kind = row["raw"], row["kind"]
            if kind == "name":
                key = _key(kind, raw)
                name = result = attribute_name(raw)
                if raw != result:
                    fields[raw] = result
                stable = attribute_name(result)
            elif kind == "value":
                source = row["source_field"]
                key = _key(kind, source, raw)
                name = attribute_name(source)
                result = attribute_value(name, raw)
                stable = attribute_value(name, result)
                counts[source, raw] = row["count"]
                stats["occurrences"] += row["count"]
                for part in re.split("[,;]", result):
                    part = part.strip()
                    if re.search("[a-zA-Z]{3}", part) and not re.search(r"\d", part):
                        phrases[name, part] += row["count"]
                if needs_review(name, result):
                    unresolved[name] += 1
                    stats["unresolved_occurrences"] += row["count"]
                    pending.write(json.dumps({**row, "field": name, "label": result},
                                             ensure_ascii=False) + "\n")
                elif raw != result:
                    labels[name][raw] = result
                if source != name or raw != result:
                    stats["changed_occurrences"] += row["count"]
            else:
                raise ValueError(f"Unknown item kind {kind}")
            if (needs_review(name, result) and result != raw) or result != stable:
                raise ValueError(f"Unstable normalization for {name}, {raw!r} -> {result!r} -> {stable!r}")
            if key in seen:
                raise ValueError(f"Repeated item {key}")
            if len(raw) >= 4 and re.search("[A-Za-z]{3}", raw) and not re.search(r"\d", raw):
                group = spellings[None if kind == "name" else name]
                previous = group.get(raw, (result, 0))[1]
                group[raw] = (result, previous + row["count"])
            seen.add(key)
            stats[kind + "s"] += 1
            if raw != result:
                stats["changed_" + kind + "s"] += 1
            out.write(json.dumps(dict(id=key, kind=kind, field=name, raw=raw, label=result,
                                      count=row["count"]), ensure_ascii=False) + "\n")
    if any(stats[key] != expected[key] for key in ("names", "values", "occurrences")):
        raise ValueError("Incomplete vocabulary")
    with closing(sqlite3.connect((directory / "inventory.sqlite3").resolve().as_uri() + "?mode=ro",
                                 uri=True)) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        stats["category_pairs"] = db.execute(
            "SELECT count(*) FROM (SELECT DISTINCT category,subcategory FROM inventory)").fetchone()[0]
        stats["categories"] = db.execute("SELECT count(DISTINCT category) FROM inventory").fetchone()[0]
        stats["distinct_raw_values"] = db.execute("SELECT count(DISTINCT raw) FROM inventory").fetchone()[0]
        fields_in_source = set()
        for field, raw, hits in db.execute(
                "SELECT field,raw,sum(occurrences) FROM inventory GROUP BY field,raw"):
            fields_in_source.add(field)
            if counts.pop((field, raw), None) != hits:
                raise ValueError(f"Source mismatch for {field}, {raw!r}")
        if counts or any(_key("name", field) not in seen for field in fields_in_source):
            raise ValueError("Vocabulary differs from the source inventory")
    stats["unresolved"] = sum(unresolved.values())
    stats["distinct_phrases"] = len({phrase for field, phrase in phrases})
    with (output / "phrases.jsonl").open("x", encoding="utf-8") as out:
        for (field, phrase), hits in sorted(phrases.items()):
            out.write(json.dumps(dict(field=field, phrase=phrase, occurrences=hits),
                                 ensure_ascii=False) + "\n")
    with (output / "spelling.jsonl").open("x", encoding="utf-8") as out:
        for pair in spelling_candidates(spellings):
            out.write(json.dumps(pair, ensure_ascii=False) + "\n")
            stats["spelling_candidates"] += 1
    stats["distinct_names"] = len({attribute_name(field) for field in fields_in_source})
    report = {**stats, "unresolved_by_field": dict(unresolved)}
    for file, data in [("summary.json", report), ("dictionary.json", dict(names=fields, values=labels))]:
        (output / file).write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(audit(args.directory, args.output))
