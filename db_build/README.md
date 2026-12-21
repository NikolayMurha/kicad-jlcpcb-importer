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
