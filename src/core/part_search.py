"""Safe SQL construction for the parts FTS5 database."""

from __future__ import annotations

import json
import re
from typing import Mapping


SEARCH_COLUMNS = (
    "LCSC Part",
    "MFR.Part",
    "Package",
    "Solder Joint",
    "Library Type",
    "Stock",
    "Manufacturer",
    "Description",
    "Price",
    "First Category",
    "Attributes",
)

ORDER_COLUMNS = frozenset(SEARCH_COLUMNS[:9])


def parse_lcsc_ids(keyword: str) -> list[str]:
    """Recognize a complete ID list without consuming mixed keyword searches."""
    codes = [item.strip().upper() for item in keyword.strip().removesuffix(",").split(",")]
    if all(re.fullmatch(r"C[0-9]+", code) for code in codes):
        return list(dict.fromkeys(codes))
    return []


def _fts_string(value: object) -> str:
    """Return one FTS5 string literal, including escaped double quotes."""

    return '"' + str(value or "").replace('"', '""') + '"'


def build_parts_search_query(
    parameters: Mapping[str, object],
    order_by: str,
    order_dir: str,
    *,
    include_datasheet: bool = False,
    use_quotes: bool = False,
    ids_only: bool = False,
    row_ids=None,
) -> tuple[str, list[object]]:
    """Build a bound-parameter query for the user-facing part search."""

    if order_by not in ORDER_COLUMNS:
        raise ValueError(f"Unsupported search sort column: {order_by}")
    direction = str(order_dir or "ASC").upper()
    if direction not in {"ASC", "DESC"}:
        raise ValueError(f"Unsupported search sort direction: {order_dir}")

    keyword = str(parameters.get("keyword") or "").strip()
    part_number = str(parameters.get("part_no") or "")
    if not keyword and not part_number and not ids_only and row_ids is None:
        return "", []

    match_terms: list[str] = []
    where: list[str] = []
    values: list[object] = []

    codes = parse_lcsc_ids(keyword)
    if codes:
        # Trigram MATCH narrows the candidates but also finds longer IDs.
        # Two-character codes have no trigrams, so use only IN for those lists.
        if all(len(code) >= 3 for code in codes):
            alternatives = " OR ".join(_fts_string(code) for code in codes)
            match_terms.append(f'"LCSC Part":({alternatives})')
        placeholders = ",".join("?" for _ in codes)
        where.append(f'"LCSC Part" IN ({placeholders})')
        values.extend(codes)
    else:
        for word in keyword.split():
            if len(word) < 3:
                where.append('"Description" LIKE ?')
                values.append(f"%{word}%")
            else:
                match_terms.append(_fts_string(word))

    fts_filters = (
        ("manufacturer", "Manufacturer"),
        ("package", "Package"),
        ("category", "First Category"),
        ("subcategory", "Second Category"),
        ("part_no", "MFR.Part"),
    )
    for key, column in fts_filters:
        value = str(parameters.get(key) or "")
        if not value or (key == "category" and value == "All"):
            continue
        if len(value) < 3:
            where.append(f'"{column}" = ? COLLATE NOCASE')
            values.append(value)
        else:
            match_terms.append(f'{_fts_string(column)}:{_fts_string(value)}')

    if parameters.get("solder_joints"):
        where.append('CAST("Solder Joint" AS TEXT)=?')
        values.append(str(parameters["solder_joints"]))
    if row_ids is not None:
        where.append("parts.rowid IN (SELECT value FROM json_each(?))")
        values.append(json.dumps(row_ids))

    if match_terms:
        where.insert(0, "parts MATCH ?")
        values.insert(0, " AND ".join(match_terms))

    library_types = []
    if parameters.get("basic"):
        library_types.append("Basic")
    if parameters.get("extended"):
        library_types.append("Extended")
    if library_types:
        placeholders = ",".join("?" for _ in library_types)
        where.append(f'"Library Type" IN ({placeholders})')
        values.extend(library_types)

    source = "parts"
    fields = {}
    if use_quotes:
        source += ' LEFT JOIN temp.quotes q ON q.code = parts."LCSC Part"'
        fields = {
            "Stock": 'COALESCE(q.quantity, parts."Stock")',
            "Price": 'COALESCE(q.tiers, parts."Price")',
            "Attributes": """CASE WHEN q.code IS NOT NULL AND json_valid("Attributes")
                            THEN json_remove("Attributes", '$."Last known"') ELSE "Attributes" END""",
        }
    stock = fields.get("Stock", '"Stock"')
    if parameters.get("stock"):
        where.append(f"CAST({stock} AS INTEGER) > 0")

    if not where:
        return "", []

    if ids_only:
        return "SELECT parts.rowid FROM parts WHERE " + " AND ".join(where), values

    selected = SEARCH_COLUMNS + (("Datasheet",) if include_datasheet else ())
    columns = ",".join(fields.get(column, f'"{column}"') for column in selected)
    if order_by == "Stock":
        # Archived and unknown quantities belong after real counts, including zero.
        ordering = (
            f"CASE WHEN {stock} GLOB '[0-9]*' AND {stock} NOT GLOB '*[^0-9]*' "
            f"THEN CAST({stock} AS INTEGER) END {direction} NULLS LAST"
        )
    elif order_by == "Price":
        # Compare the first unit price, not the quantity range preceding it.
        price = fields.get("Price", '"Price"')
        ordering = (f"NULLIF(CAST(substr({price}, instr({price}, ':') + 1) AS REAL), 0) "
                    f"{direction} NULLS LAST")
    else:
        ordering = f'"{order_by}" COLLATE naturalsort {direction}'
    query = (
        f"SELECT {columns} FROM {source} WHERE "
        + " AND ".join(where)
        + f" ORDER BY {ordering}"
    )
    if not codes:
        query += " LIMIT 1000"
    return query, values
