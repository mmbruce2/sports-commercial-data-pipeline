# Runbook

## Operating boundary

This runbook operates a deterministic portfolio simulation. It does not connect to the
Indianapolis Colts, NFL, Power BI, Ticketmaster, Salesforce, Fanatics, or another
production system and must never be pointed at real fan or customer data.

The full Python acceptance proves a CSV/SQLite path on one machine. A separate
Snowflake SQL smoke path was live-verified in a private Enterprise trial hosted in
`AZURE_CENTRALUS` on 2026-07-30. Neither path proves a production deployment,
enterprise throughput, real users, professional tenure, or business impact.

## Prerequisites

- Python 3.12
- `uv`
- Local filesystem access to this repository

From the repository root:

```bash
uv sync --extra dev
```

The `cloud` optional dependency group only installs client libraries. It is not
required for local acceptance and was not the source of the retained Snowflake
verification. Never store cloud credentials in this repository.

## Primary acceptance drill

Use a fresh work directory for every complete acceptance run. The acceptance command
expects to observe the first load as `succeeded` and its immediate replay as
`skipped`; reusing a prior warehouse changes those expected step statuses.

```bash
acceptance_dir="var/acceptance-$(date -u +%Y%m%dT%H%M%SZ)"
uv run sports-pipeline acceptance --work-dir "$acceptance_dir"
```

The command returns exit code `0` only when batch behavior, all quality checks, and
the exact evidence values pass.

Generated evidence is local and ignored by Git:

```text
<work-dir>/
├── artifacts/
│   ├── acceptance-report.json
│   ├── acceptance-report.md
│   └── quality-report.json
├── fixtures/
│   └── batches/
└── warehouse.db
```

Review `acceptance-report.md` first, then use the JSON reports for exact machine-
readable evidence.

## Expected acceptance sequence

| Step | Expected status | Input | Accepted | Rejected |
| --- | --- | ---: | ---: | ---: |
| Full load | `succeeded` | 2,468 | 2,468 | 0 |
| Identical replay | `skipped` | 2,468 | 2,468 | 0 |
| Incremental load | `succeeded` | 376 | 376 | 0 |
| Row quarantine | `succeeded` | 3 | 1 | 2 |
| Schema drift | `failed_as_expected` | 0 | 0 | 0 |
| Recovery load | `succeeded` | 1 | 1 | 0 |

Expected final warehouse state:

| Object | Rows |
| --- | ---: |
| `dim_event` | 14 |
| `dim_fan` | 270 |
| `dim_campaign` | 7 |
| `fact_consent_event` | 330 |
| `fact_ticket_order` | 821 |
| `fact_engagement` | 1,400 |
| `etl_batch` | 5 |
| `etl_reject` | 2 |

Other exact evidence:

- completed-order revenue: `11,455,000` cents;
- reject codes: one `ROW_VALIDATION` and one `FOREIGN_KEY`;
- recovered `event_002.capacity`: `7200`;
- warehouse quality checks: 17 passing checks.

These are deterministic fixture expectations, not real organizational metrics.

## Verified Snowflake smoke path

The retained evidence is [Cloud Verification](CLOUD_VERIFICATION.md). The executed SQL
path is:

1. `sql/snowflake/00_bootstrap.sql`
2. `sql/snowflake/10_tables.sql`
3. `sql/snowflake/15_smoke_seed.sql`
4. `sql/snowflake/20_merge.sql`
5. `sql/snowflake/30_marts.sql`
6. `sql/snowflake/40_governance.sql`
7. `sql/snowflake/50_quality.sql`
8. `sql/snowflake/60_acceptance_evidence.sql`

`15_smoke_seed.sql` replaces the six-table fixture inside one transaction.
`20_merge.sql` was executed again against the same smoke batch to verify a true
audit no-op. The 2026-07-30 destination readback showed:

| Evidence | Verified value |
| --- | --- |
| Snowflake edition | Enterprise trial |
| Region | `AZURE_CENTRALUS` |
| Warehouse | `SPORTS_PIPELINE_WH`, X-Small |
| Smoke batch | `batch_snowflake_smoke_003` |
| Batch reconciliation | 9 input, 7 accepted, 2 rejected |
| Replay | Returned `skipped`; batch timestamps and reject identities unchanged |
| Secure marts | 3 |
| Quality | 19 passed, 0 failed |
| Masking-policy references | 1 |
| Classification-tag references | 4 |
| Final warehouse state | Manually verified `SUSPENDED` |

This smoke path used direct SQL inserts into Snowflake raw tables. After a successful
load, rerunning the seed was verified to raise `BATCH_ALREADY_SUCCEEDED` before its
transaction; exact replay runs only `20_merge.sql`. If a seed client is interrupted
before `COMMIT`, issue `ROLLBACK` in that same session before retrying. The path did
not upload the full local fixture, call the Python ingestion CLI, or connect Azure
Blob Storage, Azure Data Factory, Azure SQL, Power BI, an API, or a vendor platform.

### Read-only Snowflake evidence

With an already authenticated, authorized Snowflake session:

```sql
USE ROLE SYSADMIN;
USE DATABASE SPORTS_COMMERCIAL_PORTFOLIO;

SELECT *
FROM ANALYTICS.QUALITY_RESULTS
ORDER BY CHECK_NAME;

SELECT
    BATCH_ID,
    STATUS,
    INPUT_ROWS,
    ACCEPTED_ROWS,
    REJECTED_ROWS,
    MANIFEST_SHA256,
    MESSAGE
FROM AUDIT.ETL_BATCH
WHERE BATCH_ID = 'batch_snowflake_smoke_003';
```

`sql/snowflake/60_acceptance_evidence.sql` provides the compact region, batch,
quality, masking-policy, and tag-reference readback. Running warehouse queries may
resume compute because `AUTO_RESUME = TRUE`.

After an authorized verification session:

```sql
ALTER WAREHOUSE SPORTS_PIPELINE_WH SUSPEND;
SHOW WAREHOUSES LIKE 'SPORTS_PIPELINE_WH';
```

Confirm `state = SUSPENDED` at the real destination. Do not infer suspension merely
from `AUTO_SUSPEND = 60`.

## Focused commands

### Generate fixtures

```bash
uv run sports-pipeline generate \
  --output var/manual-fixtures \
  --seed 20260730
```

This writes five batch directories beneath
`var/manual-fixtures/batches/`.

### Process one batch

```bash
uv run sports-pipeline run \
  --database var/manual/warehouse.db \
  --batch var/manual-fixtures/batches/batch_001_full
```

For the modeled dependency sequence, process the full batch before incremental,
quarantine, or recovery batches.

### Verify a current warehouse

```bash
uv run sports-pipeline verify \
  --database var/manual/warehouse.db
```

`verify` returns exit code `0` when every check passes and `1` when any check fails.

### Run repository checks

The canonical pre-publication command scans release-candidate files for credential
material, private local paths, and oversized artifacts, then runs every check below
against the locked environment and a fresh temporary acceptance directory:

```bash
python3 scripts/release_check.py
```

The component commands remain available for focused diagnosis:

```bash
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv run --locked sqlfluff lint --dialect snowflake --ignore linting sql/snowflake
uv run --locked sqlfluff lint --dialect tsql --ignore linting sql/azure_sql
uv run --locked sports-pipeline acceptance --work-dir var/acceptance-check
```

Use a fresh acceptance directory. These commands validate the current local code,
tests, SQL syntax trees, and deterministic reference path. SQL parsing is not cloud
execution, and a local pass is not a deployed CI result unless a real CI destination
also reports success.

## Read-only operator inspection

Batch state:

```bash
sqlite3 -readonly -header -column var/manual/warehouse.db \
  "SELECT batch_id,status,input_rows,accepted_rows,rejected_rows,message
   FROM etl_batch ORDER BY batch_id;"
```

Rejected rows:

```bash
sqlite3 -readonly -header -column var/manual/warehouse.db \
  "SELECT batch_id,entity,row_number,error_code,error_message
   FROM etl_reject ORDER BY reject_id;"
```

Final counts:

```bash
sqlite3 -readonly -header -column var/manual/warehouse.db \
  "SELECT 'events' AS object,COUNT(*) AS rows FROM dim_event
   UNION ALL SELECT 'fans',COUNT(*) FROM dim_fan
   UNION ALL SELECT 'campaigns',COUNT(*) FROM dim_campaign
   UNION ALL SELECT 'consents',COUNT(*) FROM fact_consent_event
   UNION ALL SELECT 'orders',COUNT(*) FROM fact_ticket_order
   UNION ALL SELECT 'engagements',COUNT(*) FROM fact_engagement;"
```

Do not share the database or reject payloads as if they were employer or customer
data. They are generated acceptance artifacts.

## Failure classes

### Batch-level structural failure

Examples:

- missing or malformed `manifest.json`;
- unexpected manifest fields;
- unsupported `schema_version`;
- unsafe source path;
- duplicate or unsupported entity;
- missing source file;
- source-file checksum mismatch;
- exact-header/schema drift;
- observed row count differing from the manifest.

Behavior:

- the transaction rolls back;
- modeled changes and `etl_file` rows from that attempt are not committed;
- `etl_batch` is recorded as `failed`;
- the CLI raises `BatchProcessingError` and exits nonzero.

### Row-level quarantine

Examples:

- invalid identifiers, dates, timestamps, enums, quantities, prices, or capacity;
- unresolved foreign keys;
- equal-timestamp payload collision;
- stale update;
- attempted mutation of an existing consent event.

Behavior:

- the row is written to `etl_reject`;
- other valid rows can commit;
- the successful batch reconciles input to accepted plus rejected rows;
- the outcome message says `committed with quarantined rows`.

Accepted rows include exact no-ops within a newly processed batch. A no-op is trusted
input that requires no target mutation.

### Batch identifier collision

If a stored `batch_id` is reused with a different manifest SHA-256,
`BatchCollisionError` is raised before processing. Do not overwrite or disguise the
old batch. Correct the source and issue a new batch identifier.

### Idempotent replay

If both the batch identifier and manifest SHA-256 match a previously succeeded batch,
the processor returns `skipped`. It does not reprocess rows or change warehouse
counts.

## Recovery procedure

1. Stop and read the CLI error and `etl_batch.message`.
2. Confirm whether the failure is structural or row-level.
3. Inspect the manifest, exact header, checksum, row count, and contract version.
4. For row quarantine, inspect the reason code and source row without changing
   already accepted evidence.
5. Correct the source-generation or contract issue.
6. Produce a new batch identifier and manifest.
7. Process the new batch.
8. Run `verify`.
9. Record the final report rather than claiming recovery from an attempted command
   alone.

The acceptance fixture models this process:

- `batch_004_schema_drift` replaces `capacity` with `seat_count` and fails atomically.
- `batch_005_recovery` uses the valid contract and updates `event_002.capacity`.

The recovery batch does not rewrite the failed batch or erase its audit record.

## Troubleshooting

### `no such column: source_row_hash`

The database was created by an older schema. The current implementation creates
tables if absent but does not migrate existing SQLite tables. Use a new empty work
directory or a new database path, then rerun the full acceptance sequence. Do not
present an old database as current verification.

### Acceptance reports `failed` on a second run

The acceptance drill expects first-load statuses. Use a fresh work directory rather
than reusing a completed acceptance database.

### `schema drift in ...`

Compare the observed header to the exact field tuple in
`src/sports_pipeline/contracts.py`. Column names and order must both match. Do not
silently accept or rename an unexpected production-like field.

### `hash mismatch`

The file contents changed after the manifest was created. Regenerate the batch and
manifest together. Do not edit the checksum to force acceptance without understanding
the change.

### `FOREIGN_KEY`

Load the referenced dimension in the correct dependency order, or correct the
synthetic identifier. Do not create placeholder dimension rows solely to make the
check pass.

### `SOURCE_COLLISION`

Two different payloads claim the same immutable identity or timestamp. Resolve the
source contract and issue a new, correctly ordered event. Do not choose one payload
arbitrarily.

### `STALE_ROW`

The incoming timestamp predates the modeled current row. Investigate source ordering.
The current implementation quarantines rather than regressing state.

### Quality check failure

Read the failed check's `observed`, `expected`, and `detail` fields in the JSON output.
Fix the source or transformation rule and rerun from a fresh acceptance directory.
Do not alter expected values simply to turn the report green.

### Snowflake quality failure

Query `ANALYTICS.QUALITY_RESULTS` and inspect the failed row. Check the smoke seed,
staging projection, audit rejects, current-state merge, and secure mart that owns the
failing condition. Do not change the expected result to force a pass. Re-run the
compact evidence query, then manually verify the X-Small warehouse is suspended.

## Evidence handoff

For a reviewer, provide:

- the repository commit or exact source state;
- `acceptance-report.md`;
- `acceptance-report.json`;
- `quality-report.json`;
- `docs/CLOUD_VERIFICATION.md`;
- the explicit synthetic/private truth boundary.

Do not describe the result as a production deployment, enterprise pipeline, real fan
dataset, employer implementation, customer outcome, user adoption, or professional
tenure. The bounded Snowflake smoke result may be described exactly as retained;
broader Azure, dashboard, API, vendor, scale, and production claims require separate
implementation and final-destination verification.
