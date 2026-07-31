# Architecture

## Scope and truth boundary

This repository is a reproducible portfolio simulation of commercial data engineering for
sports and live entertainment. Every source row is deterministic synthetic test data.
The project contains no Indianapolis Colts, NFL, Ticketmaster, Salesforce, Fanatics,
or other production data and is not affiliated with those organizations.

The implemented paths are:

- Python 3.12, CSV source batches, checksum-controlled JSON manifests, and a local
  SQLite reference warehouse; and
- Snowflake SQL executed in a private Enterprise trial hosted in
  `AZURE_CENTRALUS`.

The Snowflake bootstrap, tables, staging views, current-state merges, three secure
analytics marts, quality view, one masking-policy binding, and four classification-tag
references were live-verified on 2026-07-30. This demonstrates project work only. It
does not establish professional data-engineering tenure, enterprise scale, production
deployment, real users, business adoption, or business outcomes.

Snowflake's Azure region identifies its hosting environment. It is not evidence of an
Azure SQL, Azure Data Factory, Azure Blob Storage, Entra, Power BI, API, Matillion,
Melissa, Salesforce, Ticketmaster, Fanatics, NFL, or other vendor integration. The
optional Python packages named in `pyproject.toml` remain dependencies only; the full
Python acceptance path still runs against local SQLite.

## System context

```mermaid
flowchart LR
    G["Deterministic synthetic generator"] --> B["CSV batch files"]
    G --> M["manifest.json"]
    B --> P["Python batch processor"]
    M --> P
    C["Exact source contracts"] --> P
    P --> A["Audit controls"]
    P --> Q["Row quarantine"]
    P --> W["SQLite dimensions and facts"]
    W --> R["Reporting marts"]
    A --> V["Quality and acceptance reports"]
    Q --> V
    R --> V
    S["Snowflake SQL scripts"] --> C1["Enterprise trial in AZURE_CENTRALUS"]
    C1 --> C2["RAW / STG / SECURE / ANALYTICS / AUDIT"]
    C2 --> C3["Three secure marts and quality view"]
```

The local pipeline has no network dependency. It reads a batch directory, validates
its manifest and files, applies accepted rows inside one SQLite transaction, and
records the outcome. The separate Snowflake path is SQL-based and was manually
executed and read back in the private trial; it did not run the full Python fixture or
connect an external data source.

## Implemented components

| Component | Implementation | Responsibility |
| --- | --- | --- |
| Source contracts | `src/sports_pipeline/contracts.py` | Exact CSV headers, parsing, required values, identifiers, timestamps, enums, and row-level rules |
| Fixture generator | `src/sports_pipeline/generator.py` | Reproducible full, incremental, quarantine, schema-drift, and recovery batches |
| Batch processor | `src/sports_pipeline/pipeline.py` | Manifest validation, checksum verification, transactional loading, foreign keys, row fingerprints, idempotency, quarantine, and audit state |
| Warehouse quality | `src/sports_pipeline/quality.py` | Reconciliation, referential, temporal, domain, capacity, identity, row-hash, and mart-coverage checks |
| Operator interface | `src/sports_pipeline/cli.py` | `generate`, `run`, `verify`, and end-to-end `acceptance` commands |
| Reference warehouse | SQLite | Local dimensions, facts, marts, batch controls, file controls, and rejected-row evidence |
| Cloud warehouse SQL | `sql/snowflake/*.sql` | Snowflake bootstrap, raw/audit/secure tables, staging, merges, secure marts, governance, quality, and evidence readback |
| Verified cloud environment | Snowflake Enterprise trial in `AZURE_CENTRALUS` | Bounded nine-row batch 003 load and audit-preserving skipped replay; not a production deployment |

## Source and batch boundary

Each batch is one directory containing `manifest.json` plus one or more CSV files.
The manifest has exactly four top-level fields:

- `batch_id`
- `schema_version`
- `created_at`
- `files`

Each file entry has exactly `entity`, `file`, `row_count`, and `sha256`. Source files
must be direct children of the batch directory. The processor rejects path traversal,
unexpected entities, duplicate entity entries, missing files, checksum mismatches,
row-count mismatches, unsupported schema versions, and non-exact headers.

The manifest is not cryptographically signed. It contains file SHA-256 checksums, and
the processor records a SHA-256 fingerprint of the manifest itself. This proves
deterministic integrity within the local exercise; it does not provide signer identity
or a production trust chain.

Entities are processed in dependency order:

1. `events`
2. `fans`
3. `campaigns`
4. `consents`
5. `ticket_orders`
6. `engagements`

This allows fact foreign keys to be checked against dimensions loaded earlier in the
same transaction.

## Processing flow

`process_batch()` follows this sequence:

1. Read and validate the manifest structure, schema version, and batch identifier.
2. Calculate the manifest SHA-256 fingerprint.
3. Compare the batch identifier and manifest fingerprint with `etl_batch`.
4. Skip an identical batch that already succeeded, or raise a batch collision when
   the same identifier points to different manifest content.
5. Start a SQLite `BEGIN IMMEDIATE` transaction.
6. Validate each file checksum and exact CSV header.
7. Parse each row through its source contract.
8. Reject invalid rows or unresolved foreign keys to `etl_reject`.
9. Calculate a canonical SHA-256 `source_row_hash` for each valid row.
10. Apply the timestamp/hash change rules below.
11. Reconcile `input_rows = accepted_rows + rejected_rows`.
12. Commit the modeled rows, file controls, rejects, and successful batch outcome
    together.

The target models use natural source identifiers rather than generated surrogate
keys. This keeps the local exercise compact and deterministic.

## Warehouse model

### Dimensions

- `dim_event`: one current row per event.
- `dim_fan`: one current row per synthetic fan identity.
- `dim_campaign`: one current row per campaign.

### Facts

- `fact_consent_event`: one consent decision per immutable consent event identifier.
- `fact_ticket_order`: one order per order identifier.
- `fact_engagement`: one campaign interaction per engagement identifier.

### Marts

- `mart_event_performance`: ticket volume, completed-order revenue, buyers, and
  capacity utilization by event.
- `mart_campaign_performance`: engagement activity, clicks, attributed orders,
  purchasing fans, and completed-order revenue by campaign.
- `mart_fan_profile`: order, ticket, value, engagement, and latest email-consent
  summary by synthetic fan.

SQLite implements these as local views. Snowflake implements the same three outputs as
secure views under `ANALYTICS`:

- `ANALYTICS.MART_EVENT_PERFORMANCE`
- `ANALYTICS.MART_CAMPAIGN_PERFORMANCE`
- `ANALYTICS.MART_FAN_PROFILE`

All three Snowflake views were executed in the live trial. They have not been
connected to Power BI or another reporting platform.

## SCD-like timestamp and hash behavior

The implementation is current-state modeling with SCD-like change controls, not a
complete Type 2 slowly changing dimension design. Dimensions, orders, and engagements
retain `source_updated_at` and `source_row_hash`.

For a repeated business key:

| Incoming state | Action |
| --- | --- |
| Key does not exist | Insert |
| Newer `source_updated_at` | Update the current row in place |
| Equal timestamp and equal row hash | Accept as a no-op |
| Equal timestamp and different row hash | Quarantine as `SOURCE_COLLISION` |
| Older timestamp | Quarantine as `STALE_ROW` |

Consent differs intentionally. `consent_event_id` is treated as immutable:

- an unseen identifier is inserted;
- the same identifier with the same row hash is a no-op;
- the same identifier with any changed payload is quarantined as
  `SOURCE_COLLISION`, regardless of timestamp.

This preserves consent-event history by requiring a new identifier for a new
decision. The system does not retain prior versions of mutable event, fan, campaign,
order, or engagement rows.

The Snowflake merge path implements the same current-state pattern with physical
`RAW_ROW_ID`, `SOURCE_UPDATED_AT`, `SOURCE_ROW_HASH`, and `LOAD_BATCH_ID`. Rejects
retain entity plus `SOURCE_ROW_ID`, so reconciliation counts rejected physical rows
rather than only distinct business keys. It fails closed on a reused batch identifier
with a null or different seed fingerprint and on null or duplicate per-entity raw row
identities. An exact replay on 2026-07-30 returned `skipped` without changing the
retained batch timestamps or reject identities. This was a small idempotency smoke
check, not a production concurrency or scale test.

## Transaction, failure, and recovery model

Row-level failures do not automatically fail a batch. Contract violations, missing
foreign keys, stale rows, and source collisions are written to `etl_reject`; valid
rows in that batch may still commit. A successful batch with rejects is labeled
`committed with quarantined rows`.

Structural failures are atomic. Manifest failures, unsafe paths, checksum mismatches,
schema drift, missing files, and row-count mismatches roll back target rows, file
controls, and rejects created inside the transaction. The processor then records the
batch as `failed` with a bounded error message.

Snowflake uses two explicit transactions: one replaces the six-table seed fixture,
and another owns the audit reset, rejects, merges, and reconciliation. The seed checks
for successful audit evidence before changing raw rows, while the merge checks the
batch fingerprint and per-entity physical row identities before beginning its
transaction. Exact replay reruns only the merge script; the live negative check
confirmed that rerunning the seed after success stops before its transaction.

Recovery is explicit rather than automatic:

1. Diagnose the failed batch from `etl_batch.message`.
2. Correct the source or contract outside the failed batch.
3. Assign a new batch identifier and produce a new manifest.
4. Process the recovery batch.
5. Run warehouse quality checks.

The acceptance drill demonstrates this with an intentional `seat_count` header drift
followed by a separate recovery batch that updates `event_002.capacity` to `7200`.

## Lineage and audit coverage

The local lineage chain includes:

- batch identifier, schema version, manifest SHA-256, timestamps, status, counts, and
  message in `etl_batch`;
- source entity, relative file, file SHA-256, declared and observed rows, accepted and
  rejected rows, and status in `etl_file`;
- batch, entity, CSV row number, reason code, message, and original row payload in
  `etl_reject`;
- source modification timestamp and canonical source-row SHA-256 on every modeled
  row.

The local SQLite target rows do not persist `batch_id` or source filename. Therefore
the local implementation provides batch/file controls and target-row fingerprints,
but not a complete direct target-row-to-file lineage join. Field-level lineage, a
data catalog, and retention metadata are not implemented.

Snowflake adds `RAW_ROW_ID` and `LOAD_BATCH_ID` to raw tables, carries
`LOAD_BATCH_ID` into secure current-state tables, and records entity plus
`SOURCE_ROW_ID` on rejects. The live smoke readback verified the reconciliation of 9
input rows, 7 accepted rows, and 2 rejected physical rows. Its audit fingerprint is
the SHA-256 of the seed SQL file, not the local JSON/CSV manifest chain. The seed is
inserted by SQL rather than copied from a manifest or external stage.

## Quality and acceptance

The acceptance command exercises:

- a 2,468-row full load;
- an identical replay that is skipped;
- a 376-row incremental load;
- a three-row quarantine batch with one accepted and two rejected rows;
- an atomic schema-drift failure;
- a one-row recovery update;
- 17 warehouse quality checks;
- exact final counts, reject codes, recovery value, and completed-order revenue.

A fresh local acceptance run on 2026-07-30 passed. This is bounded local evidence for
the deterministic fixture and SQLite reference path only.

The separate Snowflake smoke verification on the same date passed all 19 checks in
`ANALYTICS.QUALITY_RESULTS`. It also verified one binding of
`SECURE.EMAIL_HASH_MASK`, four references to `SECURE.DATA_CLASSIFICATION`, an
audit-preserving skipped replay, and an X-Small `SPORTS_PIPELINE_WH` manually observed
in `SUSPENDED` state. See [Cloud Verification](CLOUD_VERIFICATION.md).

## Stack and data-engineering role mapping

| Role responsibility | Implemented evidence | Boundary |
| --- | --- | --- |
| Data warehouse modeling | Three dimensions, three facts, and three marts in SQLite; corresponding secure current-state models and marts live-verified in Snowflake | Smoke scale only; no performance-tuning, concurrency, or enterprise-volume evidence |
| ETL/ELT pipelines and migrations | Manifest-controlled Python loads locally; staged current-state `MERGE` SQL in Snowflake | No live API, NFL, vendor, Azure storage, ADF, or production feed |
| Validation, deduplication, and classification | Exact contracts, file checksums, row hashes, timestamps, foreign keys, reason-coded quarantine | No enterprise master-data or identity-resolution platform |
| Monitoring and troubleshooting | Local batch/file/reject controls plus Snowflake audit and 19-check quality view | Command-run visibility only; no scheduler, alerts, service-level objective, or production operations |
| Commercial modeled data | Synthetic ticket, campaign, engagement, fan, event, and consent models | No real sales, marketing, CRM, ticketing, or fan behavior |
| Privacy, consent, lineage, and governance | Synthetic identifiers and consent history, Snowflake secure schemas/views, one verified masking-policy binding, and four verified tag references | No legal compliance certification, least-privilege role proof, production consent enforcement, or data catalog |
| Python, SQL, version control, and CI readiness | Python package, SQLite SQL, deterministic CLI, 17 passing local tests, dialect-aware Snowflake/T-SQL parsing, a pre-publication safety gate, and a checked-in CI workflow | Project-applied evidence only; remote CI must be verified at its current destination, and this is not professional tenure |
| Snowflake | Enterprise trial in `AZURE_CENTRALUS`; bootstrap through evidence readback executed | Private trial smoke implementation only, not production |
| Azure, Power BI, and named vendors | Snowflake Azure hosting only | No Azure SQL/ADF/Blob, dashboard, API, NFL, CRM, ticketing, or vendor integration |

## Scale and deployment limits

The verified local fixture ends with 14 events, 270 fans, 7 campaigns, 330 consent
events, 821 ticket orders, and 1,400 engagement events. The verified Snowflake smoke
batch contains only 9 source rows, of which 7 were accepted and 2 rejected. Both are
designed for deterministic acceptance, not load or concurrency testing.

A private Snowflake trial environment now exists, but there is no public deployment,
deployed service, scheduler, API, external Azure data source, Power BI connection,
production support model, or real user base. Any broader cloud, employer-facing,
scale, or production claim must be separately implemented and verified at its final
destination.
