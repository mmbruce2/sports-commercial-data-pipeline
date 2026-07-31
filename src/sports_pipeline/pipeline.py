"""Atomic, idempotent batch processing against a local reference warehouse."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sports_pipeline.contracts import CONTRACTS, ENTITY_ORDER, RowValidationError


class BatchProcessingError(RuntimeError):
    """Raised when a batch cannot be trusted or committed."""


class BatchCollisionError(BatchProcessingError):
    """Raised when a reused batch ID points at different content."""


@dataclass(frozen=True)
class BatchResult:
    batch_id: str
    status: str
    manifest_sha256: str
    input_rows: int
    accepted_rows: int
    rejected_rows: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS etl_batch (
    batch_id TEXT PRIMARY KEY,
    manifest_sha256 TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    input_rows INTEGER NOT NULL DEFAULT 0,
    accepted_rows INTEGER NOT NULL DEFAULT 0,
    rejected_rows INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS etl_file (
    batch_id TEXT NOT NULL REFERENCES etl_batch(batch_id),
    entity TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    declared_rows INTEGER NOT NULL,
    observed_rows INTEGER NOT NULL,
    accepted_rows INTEGER NOT NULL,
    rejected_rows INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('succeeded', 'failed')),
    PRIMARY KEY (batch_id, entity)
);

CREATE TABLE IF NOT EXISTS etl_reject (
    reject_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL REFERENCES etl_batch(batch_id),
    entity TEXT NOT NULL,
    row_number INTEGER NOT NULL,
    error_code TEXT NOT NULL,
    error_message TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_event (
    event_id TEXT PRIMARY KEY,
    event_name TEXT NOT NULL,
    event_date TEXT NOT NULL,
    venue_name TEXT NOT NULL,
    market TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    source_updated_at TEXT NOT NULL,
    source_row_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_fan (
    fan_id TEXT PRIMARY KEY,
    fan_token TEXT NOT NULL UNIQUE,
    email_hash TEXT NOT NULL,
    home_market TEXT NOT NULL,
    created_at TEXT NOT NULL,
    source_updated_at TEXT NOT NULL,
    source_row_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_campaign (
    campaign_id TEXT PRIMARY KEY,
    campaign_name TEXT NOT NULL,
    channel TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    source_updated_at TEXT NOT NULL,
    source_row_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_consent_event (
    consent_event_id TEXT PRIMARY KEY,
    fan_id TEXT NOT NULL REFERENCES dim_fan(fan_id),
    channel TEXT NOT NULL,
    consent_status TEXT NOT NULL,
    effective_at TEXT NOT NULL,
    source_updated_at TEXT NOT NULL,
    source_row_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_ticket_order (
    order_id TEXT PRIMARY KEY,
    fan_id TEXT NOT NULL REFERENCES dim_fan(fan_id),
    event_id TEXT NOT NULL REFERENCES dim_event(event_id),
    campaign_id TEXT NOT NULL REFERENCES dim_campaign(campaign_id),
    ordered_at TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    order_status TEXT NOT NULL,
    source_updated_at TEXT NOT NULL,
    source_row_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_engagement (
    engagement_id TEXT PRIMARY KEY,
    fan_id TEXT NOT NULL REFERENCES dim_fan(fan_id),
    campaign_id TEXT NOT NULL REFERENCES dim_campaign(campaign_id),
    event_type TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    source_updated_at TEXT NOT NULL,
    source_row_hash TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_order_event ON fact_ticket_order(event_id);
CREATE INDEX IF NOT EXISTS idx_order_fan ON fact_ticket_order(fan_id);
CREATE INDEX IF NOT EXISTS idx_order_campaign ON fact_ticket_order(campaign_id);
CREATE INDEX IF NOT EXISTS idx_engagement_campaign ON fact_engagement(campaign_id);
CREATE INDEX IF NOT EXISTS idx_consent_fan_channel
    ON fact_consent_event(fan_id, channel, effective_at);

CREATE VIEW IF NOT EXISTS mart_event_performance AS
SELECT
    event.event_id,
    event.event_name,
    event.event_date,
    event.capacity,
    COALESCE(SUM(
        CASE WHEN orders.order_status = 'completed' THEN orders.quantity ELSE 0 END
    ), 0) AS tickets_sold,
    COALESCE(SUM(
        CASE
            WHEN orders.order_status = 'completed'
            THEN orders.quantity * orders.unit_price_cents
            ELSE 0
        END
    ), 0) AS gross_revenue_cents,
    COUNT(DISTINCT CASE WHEN orders.order_status = 'completed' THEN orders.fan_id END)
        AS unique_buyers,
    ROUND(
        1.0 * COALESCE(SUM(
            CASE WHEN orders.order_status = 'completed' THEN orders.quantity ELSE 0 END
        ), 0) / event.capacity,
        4
    ) AS capacity_utilization
FROM dim_event AS event
LEFT JOIN fact_ticket_order AS orders ON orders.event_id = event.event_id
GROUP BY event.event_id, event.event_name, event.event_date, event.capacity;

CREATE VIEW IF NOT EXISTS mart_campaign_performance AS
WITH engagement_rollup AS (
    SELECT
        campaign_id,
        COUNT(*) AS engagement_events,
        COUNT(DISTINCT fan_id) AS engaged_fans,
        SUM(CASE WHEN event_type = 'click' THEN 1 ELSE 0 END) AS clicks
    FROM fact_engagement
    GROUP BY campaign_id
),
order_rollup AS (
    SELECT
        campaign_id,
        COUNT(*) AS attributed_orders,
        COUNT(DISTINCT fan_id) AS purchasing_fans,
        SUM(
            CASE
                WHEN order_status = 'completed'
                THEN quantity * unit_price_cents
                ELSE 0
            END
        ) AS attributed_revenue_cents
    FROM fact_ticket_order
    GROUP BY campaign_id
)
SELECT
    campaign.campaign_id,
    campaign.campaign_name,
    campaign.channel,
    COALESCE(engagement.engagement_events, 0) AS engagement_events,
    COALESCE(engagement.engaged_fans, 0) AS engaged_fans,
    COALESCE(engagement.clicks, 0) AS clicks,
    COALESCE(orders.attributed_orders, 0) AS attributed_orders,
    COALESCE(orders.purchasing_fans, 0) AS purchasing_fans,
    COALESCE(orders.attributed_revenue_cents, 0) AS attributed_revenue_cents
FROM dim_campaign AS campaign
LEFT JOIN engagement_rollup AS engagement
    ON engagement.campaign_id = campaign.campaign_id
LEFT JOIN order_rollup AS orders
    ON orders.campaign_id = campaign.campaign_id;

CREATE VIEW IF NOT EXISTS mart_fan_profile AS
WITH order_rollup AS (
    SELECT
        fan_id,
        COUNT(*) AS total_orders,
        SUM(CASE WHEN order_status = 'completed' THEN quantity ELSE 0 END)
            AS completed_tickets,
        SUM(
            CASE
                WHEN order_status = 'completed'
                THEN quantity * unit_price_cents
                ELSE 0
            END
        ) AS lifetime_value_cents
    FROM fact_ticket_order
    GROUP BY fan_id
),
engagement_rollup AS (
    SELECT fan_id, COUNT(*) AS engagement_events
    FROM fact_engagement
    GROUP BY fan_id
)
SELECT
    fan.fan_id,
    fan.fan_token,
    fan.home_market,
    COALESCE(orders.total_orders, 0) AS total_orders,
    COALESCE(orders.completed_tickets, 0) AS completed_tickets,
    COALESCE(orders.lifetime_value_cents, 0) AS lifetime_value_cents,
    COALESCE(engagement.engagement_events, 0) AS engagement_events,
    (
        SELECT consent.consent_status
        FROM fact_consent_event AS consent
        WHERE consent.fan_id = fan.fan_id AND consent.channel = 'email'
        ORDER BY
            consent.effective_at DESC,
            consent.source_updated_at DESC,
            consent.consent_event_id DESC
        LIMIT 1
    ) AS latest_email_consent
FROM dim_fan AS fan
LEFT JOIN order_rollup AS orders ON orders.fan_id = fan.fan_id
LEFT JOIN engagement_rollup AS engagement ON engagement.fan_id = fan.fan_id;
"""


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _connect(database_path: Path) -> sqlite3.Connection:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA_SQL)
    return connection


def _upsert_sql(entity: str) -> str:
    contract = CONTRACTS[entity]
    fields = (*contract.fields, "source_row_hash")
    columns = ", ".join(fields)
    placeholders = ", ".join(f":{field}" for field in fields)
    updates = ", ".join(
        f"{field} = excluded.{field}" for field in fields if field != contract.primary_key
    )
    return (
        f"INSERT INTO {contract.target_table} ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT({contract.primary_key}) DO UPDATE SET {updates} "
        f"WHERE excluded.source_updated_at > {contract.target_table}.source_updated_at"
    )


UPSERT_SQL = {entity: _upsert_sql(entity) for entity in CONTRACTS}


def _row_hash(row: Mapping[str, Any]) -> str:
    canonical = json.dumps(dict(row), separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _change_disposition(
    connection: sqlite3.Connection,
    entity: str,
    row: Mapping[str, Any],
    source_row_hash: str,
) -> tuple[str, str | None]:
    contract = CONTRACTS[entity]
    primary_key_value = row[contract.primary_key]
    existing = connection.execute(
        f"""
        SELECT source_updated_at, source_row_hash
        FROM {contract.target_table}
        WHERE {contract.primary_key} = ?
        """,
        (primary_key_value,),
    ).fetchone()
    if not existing:
        return "write", None

    incoming_time = row["source_updated_at"]
    existing_time = existing["source_updated_at"]
    if entity == "consents":
        if source_row_hash == existing["source_row_hash"]:
            return "noop", None
        return (
            "reject",
            "SOURCE_COLLISION: consent_event_id is immutable and payload changed",
        )
    if incoming_time > existing_time:
        return "write", None
    if incoming_time == existing_time and source_row_hash == existing["source_row_hash"]:
        return "noop", None
    if incoming_time == existing_time:
        return (
            "reject",
            "SOURCE_COLLISION: equal source_updated_at carries a different payload",
        )
    return (
        "reject",
        f"STALE_ROW: incoming {incoming_time} predates current {existing_time}",
    )


def _read_manifest(batch_dir: Path) -> tuple[dict[str, Any], str]:
    manifest_path = batch_dir / "manifest.json"
    if not manifest_path.is_file():
        raise BatchProcessingError(f"missing manifest: {manifest_path}")
    manifest_sha = _sha256(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BatchProcessingError(f"invalid manifest: {exc}") from exc

    required = {"batch_id", "schema_version", "created_at", "files"}
    if set(manifest) != required:
        raise BatchProcessingError(
            f"manifest fields must be exactly {sorted(required)}, received {sorted(manifest)}"
        )
    if manifest["schema_version"] != "1.0":
        raise BatchProcessingError(f"unsupported schema_version: {manifest['schema_version']!r}")
    if not isinstance(manifest["files"], list) or not manifest["files"]:
        raise BatchProcessingError("manifest files must be a non-empty list")
    if not isinstance(manifest["batch_id"], str) or not manifest["batch_id"].startswith("batch_"):
        raise BatchProcessingError("batch_id must start with 'batch_'")
    return manifest, manifest_sha


def _safe_source_path(batch_dir: Path, relative_name: str) -> Path:
    candidate = (batch_dir / relative_name).resolve()
    root = batch_dir.resolve()
    if candidate.parent != root:
        raise BatchProcessingError(f"source file must be directly inside batch: {relative_name}")
    return candidate


def _foreign_key_error(
    connection: sqlite3.Connection,
    entity: str,
    row: Mapping[str, Any],
) -> str | None:
    contract = CONTRACTS[entity]
    for field, (target_table, target_field) in contract.foreign_keys.items():
        value = row[field]
        found = connection.execute(
            f"SELECT 1 FROM {target_table} WHERE {target_field} = ? LIMIT 1",
            (value,),
        ).fetchone()
        if not found:
            return f"{field}={value!r} is absent from {target_table}.{target_field}"
    return None


def _record_reject(
    connection: sqlite3.Connection,
    *,
    batch_id: str,
    entity: str,
    row_number: int,
    error_code: str,
    error_message: str,
    payload: Mapping[str, Any],
) -> None:
    connection.execute(
        """
        INSERT INTO etl_reject (
            batch_id, entity, row_number, error_code, error_message, payload_json
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            batch_id,
            entity,
            row_number,
            error_code,
            error_message,
            json.dumps(dict(payload), sort_keys=True),
        ),
    )


def _mark_failed(
    connection: sqlite3.Connection,
    *,
    batch_id: str,
    manifest_sha: str,
    schema_version: str,
    started_at: str,
    message: str,
) -> None:
    with connection:
        connection.execute(
            """
            INSERT INTO etl_batch (
                batch_id, manifest_sha256, schema_version, status, started_at,
                finished_at, input_rows, accepted_rows, rejected_rows, message
            ) VALUES (?, ?, ?, 'failed', ?, ?, 0, 0, 0, ?)
            ON CONFLICT(batch_id) DO UPDATE SET
                manifest_sha256 = excluded.manifest_sha256,
                schema_version = excluded.schema_version,
                status = 'failed',
                started_at = excluded.started_at,
                finished_at = excluded.finished_at,
                input_rows = 0,
                accepted_rows = 0,
                rejected_rows = 0,
                message = excluded.message
            """,
            (
                batch_id,
                manifest_sha,
                schema_version,
                started_at,
                _now(),
                message[:1000],
            ),
        )


def process_batch(database_path: Path, batch_dir: Path) -> BatchResult:
    """Validate and atomically apply one manifest-controlled batch."""

    manifest, manifest_sha = _read_manifest(batch_dir)
    batch_id = manifest["batch_id"]
    schema_version = manifest["schema_version"]
    started_at = _now()
    connection = _connect(database_path)

    existing = connection.execute(
        "SELECT * FROM etl_batch WHERE batch_id = ?",
        (batch_id,),
    ).fetchone()
    if existing:
        if existing["manifest_sha256"] != manifest_sha:
            connection.close()
            raise BatchCollisionError(
                f"batch_id {batch_id!r} already exists with different manifest content"
            )
        if existing["status"] == "succeeded":
            result = BatchResult(
                batch_id=batch_id,
                status="skipped",
                manifest_sha256=manifest_sha,
                input_rows=existing["input_rows"],
                accepted_rows=existing["accepted_rows"],
                rejected_rows=existing["rejected_rows"],
                message="idempotent replay skipped; identical batch already succeeded",
            )
            connection.close()
            return result

    input_rows = 0
    accepted_rows = 0
    rejected_rows = 0

    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            INSERT INTO etl_batch (
                batch_id, manifest_sha256, schema_version, status, started_at, message
            ) VALUES (?, ?, ?, 'running', ?, '')
            ON CONFLICT(batch_id) DO UPDATE SET
                status = 'running',
                started_at = excluded.started_at,
                finished_at = NULL,
                input_rows = 0,
                accepted_rows = 0,
                rejected_rows = 0,
                message = ''
            """,
            (batch_id, manifest_sha, schema_version, started_at),
        )
        connection.execute("DELETE FROM etl_file WHERE batch_id = ?", (batch_id,))
        connection.execute("DELETE FROM etl_reject WHERE batch_id = ?", (batch_id,))

        entries_by_entity: dict[str, dict[str, Any]] = {}
        for entry in manifest["files"]:
            expected_entry_fields = {"entity", "file", "row_count", "sha256"}
            if not isinstance(entry, dict) or set(entry) != expected_entry_fields:
                raise BatchProcessingError(
                    f"file entry must contain exactly {sorted(expected_entry_fields)}"
                )
            entity = entry["entity"]
            if entity not in CONTRACTS:
                raise BatchProcessingError(f"unsupported entity: {entity!r}")
            if entity in entries_by_entity:
                raise BatchProcessingError(f"duplicate entity file in manifest: {entity}")
            entries_by_entity[entity] = entry

        for entity in ENTITY_ORDER:
            if entity not in entries_by_entity:
                continue
            entry = entries_by_entity[entity]
            contract = CONTRACTS[entity]
            source_path = _safe_source_path(batch_dir, entry["file"])
            if not source_path.is_file():
                raise BatchProcessingError(f"missing source file: {entry['file']}")
            observed_sha = _sha256(source_path)
            if observed_sha != entry["sha256"]:
                raise BatchProcessingError(
                    f"hash mismatch for {entry['file']}: "
                    f"declared {entry['sha256']}, observed {observed_sha}"
                )

            file_input = 0
            file_accepted = 0
            file_rejected = 0
            with source_path.open("r", encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                if tuple(reader.fieldnames or ()) != contract.fields:
                    raise BatchProcessingError(
                        f"schema drift in {entry['file']}: expected {contract.fields}, "
                        f"observed {tuple(reader.fieldnames or ())}"
                    )
                for row_number, raw_row in enumerate(reader, start=2):
                    file_input += 1
                    try:
                        parsed = contract.parse(raw_row)
                    except RowValidationError as exc:
                        file_rejected += 1
                        _record_reject(
                            connection,
                            batch_id=batch_id,
                            entity=entity,
                            row_number=row_number,
                            error_code="ROW_VALIDATION",
                            error_message=str(exc),
                            payload=raw_row,
                        )
                        continue

                    foreign_key_error = _foreign_key_error(connection, entity, parsed)
                    if foreign_key_error:
                        file_rejected += 1
                        _record_reject(
                            connection,
                            batch_id=batch_id,
                            entity=entity,
                            row_number=row_number,
                            error_code="FOREIGN_KEY",
                            error_message=foreign_key_error,
                            payload=raw_row,
                        )
                        continue

                    source_row_hash = _row_hash(parsed)
                    disposition, disposition_message = _change_disposition(
                        connection,
                        entity,
                        parsed,
                        source_row_hash,
                    )
                    if disposition == "reject":
                        file_rejected += 1
                        error_code = str(disposition_message).split(":", 1)[0]
                        _record_reject(
                            connection,
                            batch_id=batch_id,
                            entity=entity,
                            row_number=row_number,
                            error_code=error_code,
                            error_message=str(disposition_message),
                            payload=raw_row,
                        )
                        continue
                    if disposition == "write":
                        connection.execute(
                            UPSERT_SQL[entity],
                            {**parsed, "source_row_hash": source_row_hash},
                        )
                    file_accepted += 1

            if file_input != entry["row_count"]:
                raise BatchProcessingError(
                    f"row-count mismatch for {entry['file']}: "
                    f"declared {entry['row_count']}, observed {file_input}"
                )

            connection.execute(
                """
                INSERT INTO etl_file (
                    batch_id, entity, relative_path, sha256, declared_rows,
                    observed_rows, accepted_rows, rejected_rows, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'succeeded')
                """,
                (
                    batch_id,
                    entity,
                    entry["file"],
                    observed_sha,
                    entry["row_count"],
                    file_input,
                    file_accepted,
                    file_rejected,
                ),
            )
            input_rows += file_input
            accepted_rows += file_accepted
            rejected_rows += file_rejected

        if input_rows != accepted_rows + rejected_rows:
            raise BatchProcessingError(
                "batch reconciliation failed: input_rows != accepted_rows + rejected_rows"
            )

        message = (
            "committed with quarantined rows" if rejected_rows else "committed without rejects"
        )
        connection.execute(
            """
            UPDATE etl_batch SET
                status = 'succeeded',
                finished_at = ?,
                input_rows = ?,
                accepted_rows = ?,
                rejected_rows = ?,
                message = ?
            WHERE batch_id = ?
            """,
            (
                _now(),
                input_rows,
                accepted_rows,
                rejected_rows,
                message,
                batch_id,
            ),
        )
        connection.commit()
        result = BatchResult(
            batch_id=batch_id,
            status="succeeded",
            manifest_sha256=manifest_sha,
            input_rows=input_rows,
            accepted_rows=accepted_rows,
            rejected_rows=rejected_rows,
            message=message,
        )
        connection.close()
        return result
    except Exception as exc:
        connection.rollback()
        error = exc if isinstance(exc, BatchProcessingError) else BatchProcessingError(str(exc))
        _mark_failed(
            connection,
            batch_id=batch_id,
            manifest_sha=manifest_sha,
            schema_version=schema_version,
            started_at=started_at,
            message=str(error),
        )
        connection.close()
        if isinstance(exc, BatchProcessingError):
            raise
        raise error from exc


def warehouse_counts(database_path: Path) -> dict[str, int]:
    """Return stable entity and control-table counts for evidence reports."""

    connection = _connect(database_path)
    tables = (
        "dim_event",
        "dim_fan",
        "dim_campaign",
        "fact_consent_event",
        "fact_ticket_order",
        "fact_engagement",
        "etl_batch",
        "etl_reject",
    )
    counts = {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables
    }
    connection.close()
    return counts
