# Catalog compatibility

Each build has a UTC revision (`generated_at`, stored as `meta.last_update`
without the trailing Z). A new revision can use the same schema.

The root download is reserved for schema 1. Clients as old as 2025.10.08
read the numeric `chunk_num_fts5.txt` and `parts-fts5.db.zip.NNN` directly.
Keep the column names, category order, FTS5 search and value formats stable.

The builder copies SQLite `PRAGMA user_version` into the `schema_version`
field of `database-info.json`. Readers should list supported schema numbers
independently of the builder. Plugin release dates
are independent of the catalog format. Increment the schema number when a
change would break existing readers.

A schema-aware reader checks the manifest before downloading and validates the SQLite
file before replacement and at startup. Unversioned databases are treated
as schema 1 after legacy format and column checks.

## Attribute normalization

Keep the upstream and rolling caches unchanged. The converter writes the
canonical package to the searchable FTS5 column and canonical attribute names
and values to the component JSON. It copies the original category pair,
part number and LCSC ID. Bilingual brand names use the Latin name where present.
The normalizer preserves test conditions and ranges and distinguishes pin
counts, pitch, size and orientation. Ambiguous or untranslated values stay
as supplied, including contradictory switch markings and `Plugin` in
`Number of Rows`. Partial translations of unknown package descriptions are
discarded so these descriptions remain distinct.
If two names refer to the same field but give conflicting values, both fields
remain available. The generated catalog has no alternate spelling table.

Version 2 of the build rules combines field aliases and field-specific values
in `approved_labels.json` with translations in `technical_terms.json` and
`package_terms.json`. The parsers in `attributes.py` and `labels.py` handle
complete measurements, package designations and qualified labels. They can
derive Package Size, Number of Pins, Pitch and Mounting Style when the package
states them explicitly and the corresponding attribute is missing. For
example, `SMD3528-2P` and `SMD3528-4P` retain separate package labels and
share the size code `3528`. A size match does not imply compatible footprints.
The size code is indexed as text to retain leading zeros.

Some supplier translations have conflicting meanings. For these, the builder
checks the individual part description before choosing a label. For example,
it reads "Brick nogging" as vertical SMD only when the description says
"Surface Mount,Vertical" and no conflicting mounting evidence is present.
This decision runs outside the field/value cache.

The full build constructs the category and attribute index from these final
rows before installation. Each choice in `attribute_values` has a label and
part count. Scalar measurements also store a number and unit for range filters.
`attribute_index` associates each choice with its part row IDs. A category's
labels, search results and imported metadata therefore come from the same data.
The smaller Pages build skips this index.

`build_meta.attribute_normalization` identifies the rules used to create the
rows. `parametric_schema` identifies the index structure independently.
Use `--deep-validate` to verify counts against the index before publishing.

### Review new supplier spellings

Run these offline commands from the catalog checkout with a raw source database
or an unnormalized catalog with an embedded attribute index. Pick a fresh
directory for each run.

```sh
python3 -m db_build.review cache.sqlite3 review-run
python3 -m db_build.review_local review-run audit-run
python3 -m db_build.review_batches review-run --scope all
```

`inventory.sqlite3` counts every technical field and spelling by category.
The export omits supplier names, product names, stock and identifiers. The
vocabulary records frequencies and up to three example category pairs.
The audit checks each source pair against the inventory, rejects missing or
repeated items and verifies that a second normalization gives the same result.
For manual review, `phrases.jsonl` groups English text fragments by field
after normalization. It splits at commas and semicolons and skips fragments
with digits. The complete pairs remain in `decisions.jsonl`.
The file `spelling.jsonl` lists original text pairs differing by one letter
and still producing different labels. It compares names with names and values
within each canonical field. It excludes digits and short codes. Review these
suggestions manually since a single letter can distinguish EPROM from EEPROM.
The vocabulary audit covers context-free rules. Verify description-dependent
decisions on the generated part rows.
`decisions.jsonl` records every decision. `unresolved.jsonl` collects flagged
values kept verbatim. `dictionary.json` is a snapshot of all effective changes
for inspection. Only the rules in this directory are loaded during builds.

The optional batch step writes `all.jsonl` and a coverage summary, including
numeric values and singleton spellings. Use `--scope unresolved` for smaller
requests from `translate.jsonl` and `variants.jsonl`. Optional
`python3 -m db_build.review_gpt review-run offline-requests` formats all
batches into a pilot and remaining files and estimates costs locally. It
does not send requests or install suggestions. Neither API access nor audit
files are required for catalog builds.

After checking meaning across categories, add approved name aliases to
`names` in `approved_labels.json`. Put value aliases under the canonical
field name in `values`. For instance, a lens color alias has no effect on
emitted color. Avoid global aliases for category-dependent meanings. Keep
optical finishes, package pin counts, limits and rated values distinct.
Add a regression test and rerun the inventory before building. Only builder
code and reviewed rules affect the published catalog.

## Two download channels

Generate the legacy Pages chunks before merging, using the fresh upstream
cache and `--legacy-pages --deep-validate`. The builder groups similar records
within each batch of 100,000 source rows by category, subcategory, manufacturer
and part number. This improves standard ZIP DEFLATE compression at level 9
without dropping active parts or fields. The full release keeps its original
row order. Use the LCSC ID to identify a part across builds, as SQLite row IDs
can change.
The complete site must fit 1,000,000,000 bytes with 1 MB reserved for tar
overhead. An oversized build stops before publication.

The merged database goes to the `parts-database` prerelease as
`parts-fts5-v1.db.zip`. Verify the candidate on GitHub before moving the
current asset to `parts-fts5-v1.previous.db.zip`. Publish the same
`database-info.json` on Pages and in the release. It describes the full ZIP
and includes the Pages catalog statistics under `legacy`. Older clients read
only the original chunk URLs. New clients verify the schema, length and SHA-256
before installing the release. A failed download leaves the installed file
intact. A partial ZIP can resume only for the same digest.

## Rolling cache

The daily workflow reads the newest uploaded snapshot in the
`catalog-cache` prerelease. Bootstrap once with `merged-cache.zip` containing
one source-db-v2 file named `cache.sqlite3`. A missing or invalid seed stops
publication. The build verifies the GitHub SHA-256 digest before extraction.

Run `python3 -m db_build.catalog_cache current.sqlite3 previous.zip next.zip`
on a disposable copy of the upstream cache. This replaces that copy with the
merged database and writes its compressed successor. Current rows win by
LCSC ID. Absent IDs retain their last stock, price tiers and observation timestamp.
The full catalog exposes the UTC observation date in the `Last known`
attribute (`Unknown` if unavailable). A new present row supersedes the
previous observation, including a confirmed zero. Legacy Pages still
contain only current parts. Use `--include-not-present --deep-validate` when converting.

After Pages deploys, upload a unique snapshot and verify it before pruning
older snapshots. Keep the two most recent complete assets. For rollback,
download and verify the older asset before removing the faulty newest asset
while no builds are active. The next run reads the remaining good snapshot.

## Live progress

Actions enables `CATALOG_PROGRESS=1`. Set the same variable locally to see
stage durations, updates every 30 seconds during long operations, output
sizes during compression and conversion progress every 100,000 parts.
Progress goes to stderr so the release download command still returns
only the asset ID on stdout.
