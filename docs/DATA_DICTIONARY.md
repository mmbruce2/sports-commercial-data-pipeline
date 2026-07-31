# Data Dictionary

## Scope

This dictionary describes the implemented deterministic synthetic CSV contracts, the
SQLite reference warehouse, and the live-verified Snowflake smoke schema. It does not
describe Indianapolis Colts, NFL, vendor, or other production schemas. All identifiers
and commercial activity are fabricated for a synthetic portfolio simulation.

SQLite stores dates and timezone-aware timestamps as normalized ISO text. Currency is
stored as integer cents. Every source field is required by its exact CSV contract.
Snowflake uses native `DATE`, `TIMESTAMP_TZ`, `NUMBER`, `VARCHAR`, and `VARIANT`
types. Its verified account is an Enterprise trial hosted in `AZURE_CENTRALUS`; that
hosting fact is not an Azure data-source integration.

## Common conventions

| Convention | Meaning |
| --- | --- |
| Identifier | Lowercase value matching `^[a-z][a-z0-9_]{2,63}$` |
| Date | ISO `YYYY-MM-DD` text |
| Timestamp | ISO timestamp with an explicit timezone; generated fixtures use UTC `Z` |
| Money | Non-negative integer cents |
| `source_updated_at` | Source-declared modification timestamp used for current-state conflict ordering |
| `source_row_hash` | Lowercase SHA-256 of the canonical parsed source row; added by the processor |
| Natural key | Source identifier used directly as the SQLite primary key |
| Synthetic identity | Opaque fabricated identifier or hash; never a real person |

The current design has no generated surrogate keys and no nullable source-contract
columns.

## Snowflake physical mapping

The Snowflake scripts use database `SPORTS_COMMERCIAL_PORTFOLIO` and X-Small
warehouse `SPORTS_PIPELINE_WH`.

| Schema | Implemented objects | Purpose |
| --- | --- | --- |
| `RAW` | Six source tables, `CSV_V1` file format, and internal `SPORTS_CSV_STAGE` | Synthetic landing rows and load metadata |
| `STG` | Six views | Typed source projection plus calculated `SOURCE_ROW_HASH` |
| `SECURE` | Three dimensions, three facts, one tag, and one masking policy | Current-state models and synthetic identity derivatives |
| `ANALYTICS` | Three secure marts and secure `QUALITY_RESULTS` view | Reporting-safe synthetic outputs and check results |
| `AUDIT` | `ETL_BATCH`, `ETL_FILE`, and `ETL_REJECT` | Batch reconciliation and quarantine evidence |

Raw Snowflake tables add physical `RAW_ROW_ID`, `LOAD_BATCH_ID`, and `LOADED_AT` to
the source fields. Staging carries `RAW_ROW_ID`; secure current-state tables add
`SOURCE_ROW_HASH` and `LOAD_BATCH_ID`; reject rows retain entity plus
`SOURCE_ROW_ID`. Merge preflight requires non-null, unique raw identities within each
entity, and rejection reconciliation counts distinct `(ENTITY, SOURCE_ROW_ID)` pairs.
Declared primary keys are `NOT ENFORCED`, so merge logic and quality checks, rather
than a Snowflake uniqueness constraint, protect current-state behavior.

The internal stage was created, but the verified smoke fixture used direct,
transaction-wrapped SQL inserts. No Azure Blob Storage, external stage, API, or
vendor source was loaded.

## Batch manifest

`manifest.json` has this exact shape:

| Field | Type | Rule |
| --- | --- | --- |
| `batch_id` | text | Required; begins with `batch_` and is unique to manifest content |
| `schema_version` | text | Must equal `1.0` |
| `created_at` | text | Deterministic ISO UTC timestamp in generated fixtures |
| `files` | array | Non-empty list of exact file entries |

Each `files` entry has:

| Field | Type | Rule |
| --- | --- | --- |
| `entity` | text | One of `events`, `fans`, `campaigns`, `consents`, `ticket_orders`, or `engagements` |
| `file` | text | Direct child of the batch directory |
| `row_count` | integer | Must equal the observed CSV data-row count |
| `sha256` | text | Must equal the calculated file SHA-256 |

## Source and target entities

### `events.csv` -> `dim_event`

Grain: one current row per synthetic sports event.

Primary key: `event_id`.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `event_id` | `TEXT` | Synthetic event natural key |
| `event_name` | `TEXT` | Display label |
| `event_date` | `TEXT` | ISO event date |
| `venue_name` | `TEXT` | Fictional venue label |
| `market` | `TEXT` | Fictional commercial market label |
| `capacity` | `INTEGER` | Greater than zero |
| `source_updated_at` | `TEXT` | Current-state ordering timestamp |
| `source_row_hash` | `TEXT` | Processor-added 64-character SHA-256 |

### `fans.csv` -> `dim_fan`

Grain: one current row per synthetic fan.

Primary key: `fan_id`. `fan_token` is also unique.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `fan_id` | `TEXT` | Opaque synthetic natural key |
| `fan_token` | `TEXT` | Opaque synthetic reporting token |
| `email_hash` | `TEXT` | Lowercase 64-character SHA-256 of a generated `example.invalid` address |
| `home_market` | `TEXT` | Coarse fictional regional label |
| `created_at` | `TEXT` | Synthetic identity creation timestamp |
| `source_updated_at` | `TEXT` | Current-state ordering timestamp |
| `source_row_hash` | `TEXT` | Processor-added canonical row fingerprint |

`email_hash` is pseudonymous even though its input is fabricated. It is not exposed by
the fan-profile mart.

### `campaigns.csv` -> `dim_campaign`

Grain: one current row per synthetic campaign.

Primary key: `campaign_id`.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `campaign_id` | `TEXT` | Synthetic campaign natural key |
| `campaign_name` | `TEXT` | Display label |
| `channel` | `TEXT` | `email`, `sms`, `push`, or `social` |
| `starts_at` | `TEXT` | Timezone-aware campaign start |
| `ends_at` | `TEXT` | Timezone-aware campaign end; later than `starts_at` |
| `source_updated_at` | `TEXT` | Current-state ordering timestamp |
| `source_row_hash` | `TEXT` | Processor-added canonical row fingerprint |

### `consents.csv` -> `fact_consent_event`

Grain: one immutable synthetic consent decision.

Primary key: `consent_event_id`.

Foreign key: `fan_id -> dim_fan.fan_id`.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `consent_event_id` | `TEXT` | Immutable event identifier |
| `fan_id` | `TEXT` | Synthetic fan reference |
| `channel` | `TEXT` | `email`, `sms`, or `push` |
| `consent_status` | `TEXT` | `granted` or `revoked` |
| `effective_at` | `TEXT` | Time the synthetic decision becomes effective |
| `source_updated_at` | `TEXT` | Source modification timestamp |
| `source_row_hash` | `TEXT` | Processor-added canonical row fingerprint |

A changed consent decision requires a new `consent_event_id`. Reusing an identifier
with changed content is a source collision.

### `ticket_orders.csv` -> `fact_ticket_order`

Grain: one synthetic ticket order. `quantity` may represent more than one ticket.

Primary key: `order_id`.

Foreign keys:

- `fan_id -> dim_fan.fan_id`
- `event_id -> dim_event.event_id`
- `campaign_id -> dim_campaign.campaign_id`

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `order_id` | `TEXT` | Synthetic order natural key |
| `fan_id` | `TEXT` | Synthetic purchaser reference |
| `event_id` | `TEXT` | Synthetic event reference |
| `campaign_id` | `TEXT` | Synthetic attribution reference |
| `ordered_at` | `TEXT` | Timezone-aware order timestamp |
| `quantity` | `INTEGER` | Greater than zero |
| `unit_price_cents` | `INTEGER` | Non-negative per-ticket price in cents |
| `order_status` | `TEXT` | `completed`, `refunded`, or `cancelled` |
| `source_updated_at` | `TEXT` | Current-state ordering timestamp |
| `source_row_hash` | `TEXT` | Processor-added canonical row fingerprint |

Completed-order revenue is `quantity * unit_price_cents`. Refund and cancellation
statuses contribute zero to the revenue calculations implemented in the marts.

### `engagements.csv` -> `fact_engagement`

Grain: one synthetic fan-campaign interaction.

Primary key: `engagement_id`.

Foreign keys:

- `fan_id -> dim_fan.fan_id`
- `campaign_id -> dim_campaign.campaign_id`

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `engagement_id` | `TEXT` | Synthetic interaction natural key |
| `fan_id` | `TEXT` | Synthetic fan reference |
| `campaign_id` | `TEXT` | Synthetic campaign reference |
| `event_type` | `TEXT` | `delivered`, `open`, `click`, or `unsubscribe` |
| `occurred_at` | `TEXT` | Timezone-aware interaction timestamp |
| `source_updated_at` | `TEXT` | Current-state ordering timestamp |
| `source_row_hash` | `TEXT` | Processor-added canonical row fingerprint |

`event_type` describes a marketing interaction and is unrelated to the sports event
dimension.

## Control tables

### `etl_batch`

Grain: one manifest-controlled batch identifier.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `batch_id` | `TEXT` | Primary key |
| `manifest_sha256` | `TEXT` | Fingerprint of `manifest.json` |
| `schema_version` | `TEXT` | Accepted source schema version |
| `status` | `TEXT` | `running`, `succeeded`, or `failed` |
| `started_at` | `TEXT` | Processor clock timestamp |
| `finished_at` | `TEXT` | Nullable until completion |
| `input_rows` | `INTEGER` | Observed source rows |
| `accepted_rows` | `INTEGER` | Written rows plus accepted no-ops |
| `rejected_rows` | `INTEGER` | Quarantined rows |
| `message` | `TEXT` | Bounded operator-readable outcome |

An identical replay of a succeeded batch returns `skipped` to the CLI but does not add
`skipped` to the stored status domain or create a second batch row.

### `etl_file`

Grain: one entity file per batch.

Primary key: `(batch_id, entity)`.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `batch_id` | `TEXT` | Foreign key to `etl_batch` |
| `entity` | `TEXT` | Contract name |
| `relative_path` | `TEXT` | File name within the batch directory |
| `sha256` | `TEXT` | Verified source-file checksum |
| `declared_rows` | `INTEGER` | Manifest row count |
| `observed_rows` | `INTEGER` | Parsed CSV data-row count |
| `accepted_rows` | `INTEGER` | Accepted writes and no-ops |
| `rejected_rows` | `INTEGER` | Row-level quarantines |
| `status` | `TEXT` | Currently committed as `succeeded`; failed structural work is rolled back |

### `etl_reject`

Grain: one rejected CSV row.

| Field | SQLite type | Rule or meaning |
| --- | --- | --- |
| `reject_id` | `INTEGER` | Auto-incremented primary key |
| `batch_id` | `TEXT` | Foreign key to `etl_batch` |
| `entity` | `TEXT` | Source contract |
| `row_number` | `INTEGER` | One-based file row including the header offset; first data row is `2` |
| `error_code` | `TEXT` | `ROW_VALIDATION`, `FOREIGN_KEY`, `SOURCE_COLLISION`, or `STALE_ROW` |
| `error_message` | `TEXT` | Operator-readable reason |
| `payload_json` | `TEXT` | Original source row serialized with stable key order |

The payload is safe only because current sources are synthetic. It would require a
stricter restricted/quarantined data boundary for real PII.

## Reporting marts

### `mart_event_performance`

Grain: one row per `dim_event`.

| Field | Definition |
| --- | --- |
| `event_id` | Event key |
| `event_name` | Current event label |
| `event_date` | Current event date |
| `capacity` | Current event capacity |
| `tickets_sold` | Sum of quantity for `completed` orders |
| `gross_revenue_cents` | Sum of `quantity * unit_price_cents` for `completed` orders |
| `unique_buyers` | Distinct fans with a `completed` order |
| `capacity_utilization` | `tickets_sold / capacity`, rounded to four decimals |

### `mart_campaign_performance`

Grain: one row per `dim_campaign`.

| Field | Definition |
| --- | --- |
| `campaign_id` | Campaign key |
| `campaign_name` | Current campaign label |
| `channel` | Current campaign channel |
| `engagement_events` | All engagement fact rows |
| `engaged_fans` | Distinct fans with any engagement row |
| `clicks` | Engagement rows where `event_type = 'click'` |
| `attributed_orders` | All attributed order rows, regardless of status |
| `purchasing_fans` | Distinct fans with any attributed order row, regardless of status |
| `attributed_revenue_cents` | Completed-order revenue only |

### `mart_fan_profile`

Grain: one row per `dim_fan`.

| Field | Definition |
| --- | --- |
| `fan_id` | Opaque synthetic fan key |
| `fan_token` | Opaque synthetic reporting token |
| `home_market` | Current coarse synthetic market |
| `total_orders` | All order rows, regardless of status |
| `completed_tickets` | Quantity from completed orders |
| `lifetime_value_cents` | Completed-order revenue |
| `engagement_events` | All engagement rows |
| `latest_email_consent` | Latest email consent ordered by `effective_at`, `source_updated_at`, then `consent_event_id`, descending |

`latest_email_consent` can be null when a fan has no email-consent event, although the
default generated fixture gives each fan one.

## Deterministic acceptance fixture

The default seed is `20260730` and the fixed base time is
`2026-08-01T12:00:00Z`.

| Batch | Events | Fans | Campaigns | Consents | Orders | Engagements | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `batch_001_full` | 12 | 250 | 6 | 300 | 700 | 1,200 | 2,468 |
| `batch_002_incremental` | 3 | 21 | 2 | 30 | 120 | 200 | 376 |
| `batch_003_quarantine` | 0 | 0 | 0 | 0 | 3 | 0 | 3 |
| `batch_004_schema_drift` | 1 malformed row | 0 | 0 | 0 | 0 | 0 | 1 |
| `batch_005_recovery` | 1 | 0 | 0 | 0 | 0 | 0 | 1 |

After the full, incremental, quarantine, expected failure, and recovery sequence, the
expected committed counts are:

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

These counts are deterministic acceptance expectations, not enterprise volume,
production throughput, or user activity.

## Verified Snowflake smoke fixture

`sql/snowflake/15_smoke_seed.sql` defines batch
`batch_snowflake_smoke_003`:

| Entity | Raw rows in the seed |
| --- | ---: |
| Events | 1 |
| Fans | 2 |
| Campaigns | 1 |
| Consents | 1 |
| Ticket orders | 3 |
| Engagements | 1 |
| Total | 9 |

Two order rows are intentionally invalid: one has zero quantity and one references a
missing fan. The 2026-07-30 live readback verified 9 input rows, 7 accepted rows, and
2 rejected rows. Re-executing the merge returned `skipped` without changing the batch
timestamps or reject identities. The batch audit fingerprint matches the SHA-256 of
the seed SQL file, and rerunning the seed after success was verified to stop before
changing raw rows. This smoke result is independent of the larger local SQLite
acceptance fixture.

The live Snowflake governance readback also verified:

| Object or reference | Verified count |
| --- | ---: |
| Masking-policy binding for `SECURE.EMAIL_HASH_MASK` | 1 |
| `SECURE.DATA_CLASSIFICATION` tag references | 4 |
| Rows in `ANALYTICS.QUALITY_RESULTS` | 19 |
| Passing quality rows | 19 |
| Failing quality rows | 0 |

The four tag references are on:

- `SECURE.DIM_FAN.FAN_ID`
- `SECURE.DIM_FAN.EMAIL_HASH`
- `SECURE.FACT_CONSENT_EVENT.CONSENT_STATUS`
- `SECURE.FACT_TICKET_ORDER.UNIT_PRICE_CENTS`

The masking policy is bound to `SECURE.DIM_FAN.EMAIL_HASH`. The binding was verified;
behavior under a separate non-administrative role was not part of this smoke check.
