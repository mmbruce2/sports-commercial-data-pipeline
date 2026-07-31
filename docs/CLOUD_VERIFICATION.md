# Cloud Verification

## Evidence status

Status: **VERIFIED - BOUNDED PRIVATE SNOWFLAKE SMOKE**

Verification date: **2026-07-30**

This is the retained non-secret summary of destination readback from a private
Snowflake Enterprise trial. It covers deterministic synthetic portfolio data only.
It contains no Indianapolis Colts, NFL, Ticketmaster, Salesforce, Fanatics, employer,
vendor, customer, or real fan data.

This evidence supports a small live Snowflake implementation claim. It does not
support professional data-engineering tenure, enterprise scale, production
deployment, public availability, users, adoption, business outcomes, or operation of
a real sports organization's data.

## Verified environment

| Item | Verified value |
| --- | --- |
| Platform | Snowflake |
| Edition | Enterprise trial |
| Cloud region | `AZURE_CENTRALUS` |
| Database | `SPORTS_COMMERCIAL_PORTFOLIO` |
| Warehouse | `SPORTS_PIPELINE_WH` |
| Warehouse size | X-Small |
| Final observed warehouse state | `SUSPENDED` |
| Data classification | Deterministic synthetic portfolio fixture |

The final warehouse state was manually checked at the real Snowflake destination.
`AUTO_SUSPEND = 60` is configured, but configuration alone was not treated as proof
of suspension.

Snowflake's `AZURE_CENTRALUS` region proves Azure-hosted Snowflake infrastructure. It
does not prove an Azure SQL, Azure Data Factory, Azure Blob Storage, Entra, Power BI,
or other Azure integration.

## Executed implementation

The live run executed the Snowflake path represented by:

1. `sql/snowflake/00_bootstrap.sql`
2. `sql/snowflake/10_tables.sql`
3. `sql/snowflake/15_smoke_seed.sql`
4. `sql/snowflake/20_merge.sql`
5. `sql/snowflake/30_marts.sql`
6. `sql/snowflake/40_governance.sql`
7. `sql/snowflake/50_quality.sql`
8. `sql/snowflake/60_acceptance_evidence.sql`

Verified object families:

- X-Small warehouse, database, and `RAW`, `STG`, `SECURE`, `ANALYTICS`, and `AUDIT`
  schemas;
- six raw source tables with physical `RAW_ROW_ID` lineage;
- six staging views that carry `RAW_ROW_ID` and calculate `SOURCE_ROW_HASH`;
- three secure current-state dimensions;
- three secure current-state facts;
- three secure analytics marts;
- audit batch, file, and reject tables, including reject `SOURCE_ROW_ID`;
- secure quality-results view;
- synthetic data-classification tag;
- synthetic email-hash masking policy.

The bootstrap also creates an internal Snowflake stage and CSV file format. The
verified smoke fixture did not use that stage: it was inserted directly into the raw
tables by SQL.

## Smoke batch result

Batch: `batch_snowflake_smoke_003`

| Measure | Verified value |
| --- | ---: |
| Input rows | 9 |
| Accepted rows | 7 |
| Rejected rows | 2 |

The transaction-wrapped seed contains one event, two fans, one campaign, one consent
event, three ticket orders, and one engagement. Two ticket-order rows are deliberately
invalid in the fixture: one has zero quantity and one references a missing fan.

The current-state merge was executed again for the same smoke batch. It returned
`skipped`; the retained batch start time, finish time, and reject-identity fingerprint
all remained unchanged. This verifies a bounded audit-preserving no-op for this
fixture; it is not a concurrency, throughput, recovery-time, or production-scale
test. Re-running the seed after success was also verified to stop before its
transaction with `BATCH_ALREADY_SUCCEEDED`.

The Snowflake smoke is separate from the full local acceptance. The larger
deterministic Python fixture was not uploaded to Snowflake and remains verified only
against the local SQLite reference warehouse.

## Quality readback

`ANALYTICS.QUALITY_RESULTS` returned:

| Measure | Verified value |
| --- | ---: |
| Total checks | 19 |
| Passing checks | 19 |
| Failing checks | 0 |

The checks cover:

- Azure-hosted Snowflake region;
- presence of a successful batch;
- batch input/accepted/rejected reconciliation;
- current-batch rejected counts against distinct entity and physical-row identities;
- one non-null, unique physical row identity per current-batch source entity;
- ticket-to-fan, ticket-to-event, and ticket-to-campaign references;
- engagement references;
- consent references;
- order domain values;
- order/event timing;
- engagement/campaign timing;
- event capacity;
- synthetic email-hash shape;
- current-state source-row-hash shape;
- fan-mart coverage;
- event-mart coverage;
- exclusion of `EMAIL_HASH` from analytics views.

Passing checks establish the declared conditions for the nine-row fixture at the time
of readback. They do not establish correctness for other sources, larger volumes, or
production use.

## Governance readback

The compact evidence query verified:

| Governance evidence | Verified count |
| --- | ---: |
| Masking-policy references | 1 |
| Classification-tag references | 4 |

The masking policy `SECURE.EMAIL_HASH_MASK` is bound to
`SECURE.DIM_FAN.EMAIL_HASH`.

`SECURE.DATA_CLASSIFICATION` is referenced by:

- `SECURE.DIM_FAN.FAN_ID`
- `SECURE.DIM_FAN.EMAIL_HASH`
- `SECURE.FACT_CONSENT_EVENT.CONSENT_STATUS`
- `SECURE.FACT_TICKET_ORDER.UNIT_PRICE_CENTS`

This verifies object bindings. It does not verify masked query output under a separate
non-administrative role, a least-privilege role model, legal compliance, data-subject
rights, retention enforcement, or production consent activation.

## Lineage represented in Snowflake

The smoke path carries:

- deterministic `RAW_ROW_ID` values for physical raw-row identity;
- `LOAD_BATCH_ID` from raw rows into secure current-state models;
- `SOURCE_UPDATED_AT` for update ordering;
- `SOURCE_ROW_HASH` calculated in staging;
- audit input, accepted, and rejected counts;
- `SOURCE_ROW_ID` and entity from each rejected physical row into quarantine;
- reason-coded reject records with synthetic payload evidence.

The batch audit identity is bound to the SHA-256 of the current
`sql/snowflake/15_smoke_seed.sql` file. The merge fails closed when an existing batch
identifier has a null or different fingerprint, and the seed refuses to replace raw
rows beneath a successful audit record. This does not verify the local Python
manifest checksum, individual file checksums, exact CSV headers, or file-row
reconciliation inside Snowflake.

## Explicitly unverified

The 2026-07-30 cloud run did not implement or verify:

- Azure SQL;
- Azure Data Factory;
- Azure Blob Storage or an external stage;
- Power BI;
- Python-to-Snowflake ingestion;
- APIs or live third-party feeds;
- Salesforce, Ticketmaster, Fanatics, Matillion, Melissa, or NFL integrations;
- real PII, real consent, real ticketing, real CRM, or real fan behavior;
- a dedicated least-privilege Snowflake role model;
- scheduling, alerts, service-level objectives, or production support;
- load, concurrency, failover, backup, disaster recovery, or performance tuning;
- live different-manifest batch-ID collision, raw-row-identity, and
  equal-time/different-payload fixtures; those fail-closed branches are implemented
  and covered by local contract checks, but the live fixture exercised only their
  normal paths;
- a public deployment or real users.

## Safe claim

The strongest supportable description is:

> Executed a synthetic sports-commercial warehouse smoke path in a private Snowflake
> Enterprise trial hosted in Azure Central US, including raw and audit tables, staging
> fingerprints, current-state merges, three secure marts, bounded quarantine,
> governance bindings, an audit-preserving skipped replay, and 19 passing quality
> checks.

Always pair that sentence with these limits: nine synthetic input rows, private trial,
no real organization or vendor data, no full Python cloud load, no Azure data-service
integration, no Power BI, no production deployment, no users, and no professional
tenure claim.

## Evidence source

The aggregate readback is implemented in
`sql/snowflake/60_acceptance_evidence.sql`. This Markdown file intentionally excludes
account identifiers, credentials, tokens, private keys, query IDs, browser state, and
raw cloud exports.
