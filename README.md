# Sports Commercial Data Pipeline

[![pipeline-ci](https://github.com/mmbruce2/sports-commercial-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/mmbruce2/sports-commercial-data-pipeline/actions/workflows/ci.yml)

A reproducible data-engineering portfolio project modeled on commercial
sales, marketing, CRM, consent, and fan-engagement workflows in sports and live
entertainment.

The project uses deterministic synthetic data only. It is not affiliated with the
Indianapolis Colts, the NFL, Ticketmaster, Salesforce, or any other employer or
vendor. It contains no real fan data and does not represent professional
data-engineering tenure or a production deployment.

## Hiring-manager overview

This repository is a compact, inspectable example of translating business data into
reliable operational systems. It demonstrates:

- exact source contracts, checksum-controlled ingestion, and atomic warehouse loads;
- idempotent replay, reason-coded quarantine, schema-drift failure, and recovery;
- business-facing dimensions, facts, and marts for events, campaigns, ticket orders,
  engagement, fan profiles, and consent history;
- automated reconciliation, referential, temporal, privacy, and capacity checks; and
- a local SQLite reference implementation plus a bounded Snowflake smoke path with
  secure views, a masking-policy binding, classification tags, and retained readback.

The strongest evidence is the behavior that can be rerun from a fresh clone. The
cloud evidence is intentionally smaller and separately bounded below.

## Current scope

- Python ingestion controlled by checksum-verified file manifests and exact source
  contracts.
- Atomic local full and incremental warehouse loads.
- Idempotent replay, row-level quarantine, schema-drift failure, and recovery.
- A local SQLite reference warehouse plus a bounded, live-verified Snowflake smoke
  path in an Enterprise trial hosted in `AZURE_CENTRALUS`.
- Modeled event, fan, campaign, ticket-order, engagement, and consent data.
- Event, campaign, and fan-profile marts, implemented as secure views in Snowflake.
- Automated quality checks and tests, plus a CI workflow that parses both SQL
  dialects and reruns the deterministic local acceptance.

## Local acceptance

```bash
uv sync --locked --extra dev
uv run --locked sports-pipeline acceptance --work-dir var/acceptance
uv run --locked pytest
uv run --locked ruff check .
```

Use a fresh acceptance work directory. The reference warehouse intentionally has no
schema-migration layer; retained evidence is versioned by the source commit that
generated it.

The acceptance command generates fixed synthetic batches, runs the full and
incremental paths, proves an identical replay is skipped, quarantines two bad records,
rejects a schema-drift batch atomically, runs a corrected recovery batch, and writes
openable reports under `var/acceptance/artifacts/`.

## Verification summary

As of 2026-07-31, the full local release gate passes 17 tests, Ruff lint and format
checks, Snowflake and T-SQL parsing, and the deterministic acceptance drill. The
acceptance fixture finishes with 14 events, 270 fans, 7 campaigns, 330 consent
events, 821 ticket orders, 1,400 engagement events, five batch audit records, and two
reason-coded rejects. These are fixed synthetic test values, not users, scale, or
business outcomes.

Run the same pre-publication gate with:

```bash
python3 scripts/release_check.py
```

The gate scans every tracked or non-ignored release-candidate file for known secret
formats, credential-like filenames, private local paths, and files larger than 10
MiB before installing the locked development environment and running the complete
verification sequence. CI runs the same static release scan before its existing
verification steps.

## Data provenance

The local batches are generated deterministically by
`src/sports_pipeline/generator.py` with seed `20260730`. Identifiers, event activity,
orders, engagement, consent decisions, and commercial values are fabricated. Email
inputs use the reserved `example.invalid` domain and are stored only as synthetic
SHA-256 derivatives. The separate Snowflake smoke fixture is declared directly in
`sql/snowflake/15_smoke_seed.sql`; it does not contain or derive from an employer,
league, vendor, customer, or real person.

Generated CSV files, databases, batch directories, and acceptance evidence remain
ignored. See [Privacy](docs/PRIVACY.md) and the [Data Dictionary](docs/DATA_DICTIONARY.md)
for the exact handling boundary.

## Development and ownership boundary

Max Bruce maintains this portfolio and is responsible for its scope, review,
verification, and public claims. Coding and documentation were developed with AI
assistance. Treat the repository as reviewed project work, not evidence of solely
unaided authorship, professional data-engineering tenure, or work performed for a
named organization.

## Verified Snowflake smoke path

On 2026-07-30, the Snowflake SQL path was executed and read back in a private
Enterprise trial hosted in `AZURE_CENTRALUS`. The bootstrap, raw and audit tables,
staging views, current-state merges, three secure analytics marts, and governance
objects were created. Synthetic batch `batch_snowflake_smoke_003` reconciled 9 input
rows to 7 accepted and 2 rejected rows. An identical replay returned `skipped`
without changing the batch timestamps or reject identities. All 19 Snowflake quality
checks passed, one masking-policy binding and four tag references were verified, and
the X-Small warehouse was manually verified `SUSPENDED`.

See [Cloud Verification](docs/CLOUD_VERIFICATION.md) for the retained, bounded
evidence.

## Truth boundary

Only the local SQLite acceptance path and the bounded Snowflake smoke path above may
be described as completed. Snowflake's Azure region verifies hosting, not an Azure
data integration. The full Python acceptance remains local SQLite. No Azure SQL,
Azure Data Factory, Azure Blob Storage, Power BI, API, Salesforce, Ticketmaster,
Matillion, Melissa, Fanatics, NFL, or other vendor integration was executed. This is
not professional tenure, enterprise scale, a public deployment, or a production
system. The local suite passes 17 tests and both SQL dialect trees parse locally. A
checked-in CI workflow is present, but remote CI status is a destination fact and
must be verified on the repository's current Actions page after any release.
