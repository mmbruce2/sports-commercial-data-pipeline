# Privacy and Data-Handling Boundary

## Non-negotiable scope

This is a reproducible portfolio simulation using deterministic synthetic data only. It
contains no Indianapolis Colts, NFL, Ticketmaster, Salesforce, Fanatics, employer,
vendor, customer, or real fan data.

Do not place real names, email addresses, phone numbers, street addresses, account
identifiers, payment data, tickets, consent records, CRM exports, application data,
credentials, or production extracts anywhere in this repository or its generated
batch directories.

The privacy controls here demonstrate project-level design judgment. They are not a
legal compliance certification, production governance program, enterprise security
control, or proof of professional privacy engineering.

## Synthetic identity design

The generator creates:

- opaque `fan_id` values such as `fan_0001`;
- separate opaque `fan_token` values such as `token_0001`;
- fabricated addresses under the reserved `example.invalid` domain;
- a lowercase SHA-256 `email_hash` rather than the fabricated address itself;
- coarse synthetic regional values such as `Central Indiana`.

No name, direct email, phone number, street address, date of birth, payment value,
device identifier, or government identifier is generated.

Plain SHA-256 is acceptable here only because the input addresses are deterministic
fabrications under a reserved domain. It is not an adequate production
pseudonymization design for real email addresses because low-entropy identity values
can be guessed and rehashed. A real system would require a keyed construction such as
HMAC with secrets managed outside the repository.

## Classification

| Data element | Portfolio classification | Current handling |
| --- | --- | --- |
| `fan_id` | Synthetic pseudonymous identifier | Stored in dimension, facts, and fan mart |
| `fan_token` | Synthetic opaque reporting token | Stored in fan dimension and fan mart |
| `email_hash` | Synthetic pseudonymous identity derivative | Stored in `dim_fan`; excluded from marts |
| `home_market` | Synthetic coarse location | Stored in fan dimension and fan mart |
| Consent channel/status/history | Synthetic privacy-sensitive behavior | Stored in `fact_consent_event`; latest email state appears in fan mart |
| Ticket and engagement activity | Synthetic commercial behavior | Stored in facts and aggregated marts |
| Reject payload | Copy of the rejected synthetic source row | Stored as JSON in `etl_reject` |
| Manifest and file controls | Technical lineage | Stored in `etl_batch` and `etl_file` |

Although these values are fabricated, the design treats identity derivatives,
consent, and reject payloads as if they deserve a restricted boundary. This prevents a
portfolio shortcut from becoming a pattern for real data handling.

## Implemented privacy-related controls

- The generator uses only deterministic synthetic identities.
- Fabricated email inputs use the reserved `example.invalid` domain.
- Source contracts accept a 64-character lowercase hash rather than direct email.
- Consent decisions are modeled as separate history events.
- A consent event identifier is immutable after insertion.
- The fan mart excludes `email_hash`.
- Warehouse quality verifies hash shape and declared consent domains.
- Snowflake stores current-state models under `SECURE` and exposes three reporting
  outputs as secure views under `ANALYTICS`.
- One Snowflake masking-policy binding on `SECURE.DIM_FAN.EMAIL_HASH` was verified
  live on 2026-07-30.
- Four Snowflake classification-tag references were verified on synthetic identifier,
  identity-derivative, consent, and commercial columns.
- Generated databases, batch data, and acceptance outputs live under ignored `data/`
  or `var/` paths by convention.
- `.env` and local database files are ignored by Git.

These controls reduce accidental exposure inside this exercise; they do not create an
enterprise privacy program.

## Consent semantics and limits

`fact_consent_event` records a fabricated decision at a fabricated effective time for
one synthetic fan and channel. Allowed channels are `email`, `sms`, and `push`;
allowed states are `granted` and `revoked`.

The implementation preserves event history by refusing to mutate an existing
`consent_event_id`. A new decision requires a new identifier. The fan mart derives the
latest email state by ordering `effective_at`, `source_updated_at`, and then
`consent_event_id` descending.

The pipeline does not:

- block message delivery based on consent;
- evaluate purpose, jurisdiction, policy version, age, or lawful basis;
- prove that campaign engagement occurred under a valid consent state;
- implement deletion, access, correction, or portability requests;
- enforce retention or legal holds;
- provide a preference center;
- provide human privacy review;
- certify compliance with GDPR, CCPA/CPRA, CAN-SPAM, TCPA, or another law.

Consent data in this project is a modeled governance concept, not a production
enforcement mechanism.

## Current access and security boundary

The project now has two verified storage paths:

- a local SQLite reference database controlled by the local filesystem; and
- a private Snowflake Enterprise trial hosted in `AZURE_CENTRALUS`.

The Snowflake path separates `RAW`, `STG`, `SECURE`, `ANALYTICS`, and `AUDIT`
schemas. Its secure email-hash column has a bound masking policy, and four columns have
classification-tag references. The evidence query verified the policy and tag
bindings, not masked output under a separate non-administrative role. The scripts use
`SYSADMIN`; no dedicated least-privilege ingestion, privacy, analyst, or reporting
roles were created or verified.

The exact bounded readback is retained in
[Cloud Verification](CLOUD_VERIFICATION.md).

Snowflake's Azure region is infrastructure hosting only. There is no Azure SQL, Azure
Data Factory, Azure Blob Storage, external stage, Azure identity, Power BI workspace,
API, or vendor integration in the verified path. The internal Snowflake stage exists,
but the smoke fixture was inserted directly with SQL.

Do not add credentials to:

- repository files;
- `.env` files committed to Git;
- manifests or CSVs;
- CLI arguments or shell history;
- acceptance reports;
- reject payloads.

The retained cloud evidence contains no account identifier, credentials, tokens,
private keys, query IDs, or source rows beyond the declared synthetic smoke fixture.
The optional Snowflake and Azure Python dependencies do not by themselves authorize
or establish a connection.

## Reject and lineage sensitivity

SQLite `etl_reject.payload_json` and Snowflake `AUDIT.ETL_REJECT.PAYLOAD` preserve
rejected synthetic source content so an operator can understand a failure. Snowflake
also links a reject to one physical raw input with entity plus `SOURCE_ROW_ID`. That
is useful for this fixture, but it would be a sensitive duplication path with real
PII.

Before adapting the pattern to real data, quarantine would need:

- a restricted schema and role;
- field-level redaction or tokenization;
- short retention;
- encryption and access logging;
- a controlled replay process;
- deletion propagation;
- a rule preventing secrets or prohibited fields from being serialized.

The current implementation does not provide those controls and therefore must remain
synthetic-only.

## Hypothetical production hardening

The following is an architectural roadmap, not implemented capability:

1. Add dedicated least-privilege ingestion, privacy, analyst, reporting, and audit
   roles and verify grants from each role.
2. Replace plain hashing with keyed HMAC and store the key in an approved secret
   manager.
3. Expand the current single masking-policy binding and four tag references into a
   reviewed classification and policy matrix.
4. Add row policies, audited grants, access tests, and production-grade monitoring.
5. Carry `batch_id`, source file, and source record identifiers into target lineage.
6. Add consent-purpose, policy-version, capture-source, and jurisdiction fields.
7. Enforce consent at outbound activation, not only in reporting.
8. Define raw, quarantine, consent, and aggregate retention policies.
9. Implement tested deletion and correction propagation.
10. Add security review, threat modeling, monitoring, incident response, and legal
    validation before any real data arrives.

None of these should be described as completed until implemented and verified in the
actual destination.

## Safe review checklist

Before sharing or rerunning this portfolio:

- Confirm every source is generated by `sports_pipeline.generator`.
- Confirm all email-derived values originate from `example.invalid`.
- Search generated samples and reports for unexpected direct identifiers.
- Keep generated `data/`, `var/`, and database files out of Git.
- Inspect `etl_reject` before sharing evidence because it contains copied rows.
- Keep Snowflake evidence bounded to aggregate readback and suspend the X-Small
  warehouse after manual verification.
- Share aggregate reports rather than warehouse files when possible.
- Reaffirm that counts represent fixture rows, not fans, customers, users, revenue,
  scale, or outcomes from a real organization.
