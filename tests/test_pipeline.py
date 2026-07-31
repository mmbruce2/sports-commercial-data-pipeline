from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from sports_pipeline.contracts import CONTRACTS
from sports_pipeline.generator import DEFAULT_SEED, generate_demo
from sports_pipeline.pipeline import (
    BatchCollisionError,
    BatchProcessingError,
    process_batch,
    warehouse_counts,
)

FULL_COUNTS = {
    "dim_event": 12,
    "dim_fan": 250,
    "dim_campaign": 6,
    "fact_consent_event": 300,
    "fact_ticket_order": 700,
    "fact_engagement": 1200,
    "etl_batch": 1,
    "etl_reject": 0,
}

INCREMENTAL_COUNTS = {
    "dim_event": 14,
    "dim_fan": 270,
    "dim_campaign": 7,
    "fact_consent_event": 330,
    "fact_ticket_order": 820,
    "fact_engagement": 1400,
    "etl_batch": 2,
    "etl_reject": 0,
}

TARGET_KEYS = {
    "dim_event": "event_id",
    "dim_fan": "fan_id",
    "dim_campaign": "campaign_id",
    "fact_consent_event": "consent_event_id",
    "fact_ticket_order": "order_id",
    "fact_engagement": "engagement_id",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _query(
    database_path: Path,
    sql: str,
    parameters: tuple[object, ...] = (),
) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(sql, parameters).fetchall()]


def _scalar(
    database_path: Path,
    sql: str,
    parameters: tuple[object, ...] = (),
) -> Any:
    with closing(sqlite3.connect(database_path)) as connection:
        return connection.execute(sql, parameters).fetchone()[0]


def _target_digest(database_path: Path) -> str:
    digest = hashlib.sha256()
    with closing(sqlite3.connect(database_path)) as connection:
        for table, primary_key in TARGET_KEYS.items():
            digest.update(f"{table}\n".encode())
            rows = connection.execute(f"SELECT * FROM {table} ORDER BY {primary_key}").fetchall()
            for row in rows:
                canonical = json.dumps(
                    list(row),
                    ensure_ascii=True,
                    separators=(",", ":"),
                )
                digest.update(canonical.encode())
                digest.update(b"\n")
    return digest.hexdigest()


def _write_batch(
    batch_dir: Path,
    batch_id: str,
    files: Mapping[
        str,
        tuple[tuple[str, ...], list[dict[str, object]]],
    ],
) -> Path:
    batch_dir.mkdir(parents=True)
    entries: list[dict[str, object]] = []
    for entity, (fieldnames, rows) in files.items():
        source_path = batch_dir / f"{entity}.csv"
        with source_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        entries.append(
            {
                "entity": entity,
                "file": source_path.name,
                "row_count": len(rows),
                "sha256": _sha256(source_path),
            }
        )

    manifest = {
        "batch_id": batch_id,
        "schema_version": "1.0",
        "created_at": "2026-10-01T12:00:00Z",
        "files": entries,
    }
    (batch_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return batch_dir


def _event_row(
    *,
    capacity: int,
    source_updated_at: str,
) -> dict[str, object]:
    return {
        "event_id": "event_001",
        "event_name": "Indianapolis Home Event 01",
        "event_date": "2026-08-08",
        "venue_name": "Central Indiana Stadium",
        "market": "Indianapolis",
        "capacity": capacity,
        "source_updated_at": source_updated_at,
    }


def test_source_timestamps_are_normalized_to_utc() -> None:
    row = _event_row(
        capacity=6600,
        source_updated_at="2026-08-01T08:00:00-04:00",
    )

    parsed = CONTRACTS["events"].parse(row)

    assert parsed["source_updated_at"] == "2026-08-01T12:00:00Z"


def test_generation_and_full_load_are_deterministic(tmp_path: Path) -> None:
    first = generate_demo(tmp_path / "first", seed=DEFAULT_SEED)
    second = generate_demo(tmp_path / "second", seed=DEFAULT_SEED)

    for batch_name in first:
        first_files = {
            path.relative_to(first[batch_name])
            for path in first[batch_name].iterdir()
            if path.is_file()
        }
        second_files = {
            path.relative_to(second[batch_name])
            for path in second[batch_name].iterdir()
            if path.is_file()
        }
        assert first_files == second_files
        for relative_path in first_files:
            assert (first[batch_name] / relative_path).read_bytes() == (
                second[batch_name] / relative_path
            ).read_bytes()

    first_database = tmp_path / "first.db"
    second_database = tmp_path / "second.db"
    first_result = process_batch(first_database, first["full"])
    second_result = process_batch(second_database, second["full"])

    assert (
        first_result.status,
        first_result.input_rows,
        first_result.accepted_rows,
        first_result.rejected_rows,
    ) == ("succeeded", 2468, 2468, 0)
    assert first_result.manifest_sha256 == second_result.manifest_sha256
    assert warehouse_counts(first_database) == FULL_COUNTS
    assert warehouse_counts(second_database) == FULL_COUNTS
    assert _target_digest(first_database) == _target_digest(second_database)


def test_incremental_counts_and_replay_are_idempotent(tmp_path: Path) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])

    incremental = process_batch(database_path, batches["incremental"])
    assert (
        incremental.status,
        incremental.input_rows,
        incremental.accepted_rows,
        incremental.rejected_rows,
    ) == ("succeeded", 376, 376, 0)
    assert warehouse_counts(database_path) == INCREMENTAL_COUNTS
    assert sum(INCREMENTAL_COUNTS[name] - FULL_COUNTS[name] for name in TARGET_KEYS) == 373

    event = _query(
        database_path,
        "SELECT capacity FROM dim_event WHERE event_id = 'event_001'",
    )
    fan = _query(
        database_path,
        "SELECT home_market FROM dim_fan WHERE fan_id = 'fan_0001'",
    )
    campaign = _query(
        database_path,
        """
        SELECT campaign_name
        FROM dim_campaign
        WHERE campaign_id = 'campaign_001'
        """,
    )
    assert event == [{"capacity": 7000}]
    assert fan == [{"home_market": "Indianapolis Metro"}]
    assert campaign == [{"campaign_name": "Home Event Campaign 01 - Optimized"}]

    before_replay = _target_digest(database_path)
    replay = process_batch(database_path, batches["incremental"])
    assert replay.status == "skipped"
    assert replay.manifest_sha256 == incremental.manifest_sha256
    assert (replay.input_rows, replay.accepted_rows, replay.rejected_rows) == (376, 376, 0)
    assert warehouse_counts(database_path) == INCREMENTAL_COUNTS
    assert _target_digest(database_path) == before_replay


def test_bad_rows_are_quarantined_with_exact_reason_codes(tmp_path: Path) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])
    process_batch(database_path, batches["incremental"])

    result = process_batch(database_path, batches["quarantine"])
    assert (
        result.status,
        result.input_rows,
        result.accepted_rows,
        result.rejected_rows,
    ) == ("succeeded", 3, 1, 2)
    assert _scalar(database_path, "SELECT COUNT(*) FROM fact_ticket_order") == 821

    rejects = _query(
        database_path,
        """
        SELECT row_number, error_code, error_message, payload_json
        FROM etl_reject
        WHERE batch_id = 'batch_003_quarantine'
        ORDER BY row_number
        """,
    )
    assert [
        (row["row_number"], row["error_code"], json.loads(row["payload_json"])["order_id"])
        for row in rejects
    ] == [
        (3, "ROW_VALIDATION", "order_q_002"),
        (4, "FOREIGN_KEY", "order_q_003"),
    ]
    assert rejects[0]["error_message"] == "quantity must be positive"
    assert rejects[1]["error_message"] == ("fan_id='fan_9999' is absent from dim_fan.fan_id")
    present_orders = _query(
        database_path,
        """
        SELECT order_id
        FROM fact_ticket_order
        WHERE order_id LIKE 'order_q_%'
        ORDER BY order_id
        """,
    )
    assert present_orders == [{"order_id": "order_q_001"}]

    replay = process_batch(database_path, batches["quarantine"])
    assert replay.status == "skipped"
    assert _scalar(database_path, "SELECT COUNT(*) FROM etl_reject") == 2
    assert _scalar(database_path, "SELECT COUNT(*) FROM fact_ticket_order") == 821


def test_late_schema_drift_rolls_back_prior_file_work(tmp_path: Path) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])
    before_digest = _target_digest(database_path)

    drift_batch = _write_batch(
        tmp_path / "batch_late_schema_drift",
        "batch_late_schema_drift",
        {
            "events": (
                CONTRACTS["events"].fields,
                [
                    _event_row(
                        capacity=7100,
                        source_updated_at="2026-10-01T12:00:00Z",
                    )
                ],
            ),
            "engagements": (
                (
                    "engagement_id",
                    "fan_id",
                    "campaign_id",
                    "event_type",
                    "event_at",
                    "source_updated_at",
                ),
                [
                    {
                        "engagement_id": "engagement_drift_001",
                        "fan_id": "fan_0001",
                        "campaign_id": "campaign_001",
                        "event_type": "open",
                        "event_at": "2026-10-01T12:00:00Z",
                        "source_updated_at": "2026-10-01T12:00:00Z",
                    }
                ],
            ),
        },
    )

    with pytest.raises(BatchProcessingError, match="schema drift in engagements.csv"):
        process_batch(database_path, drift_batch)

    assert _target_digest(database_path) == before_digest
    assert (
        _scalar(
            database_path,
            "SELECT capacity FROM dim_event WHERE event_id = 'event_001'",
        )
        == 6600
    )
    assert _query(
        database_path,
        """
        SELECT status, input_rows, accepted_rows, rejected_rows
        FROM etl_batch
        WHERE batch_id = 'batch_late_schema_drift'
        """,
    ) == [
        {
            "status": "failed",
            "input_rows": 0,
            "accepted_rows": 0,
            "rejected_rows": 0,
        }
    ]
    assert (
        _scalar(
            database_path,
            "SELECT COUNT(*) FROM etl_file WHERE batch_id = 'batch_late_schema_drift'",
        )
        == 0
    )


def test_transient_trigger_failure_rolls_back_and_identical_retry_succeeds(
    tmp_path: Path,
) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])
    before_digest = _target_digest(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        connection.executescript(
            """
            CREATE TRIGGER fail_incremental_once
            BEFORE INSERT ON fact_ticket_order
            WHEN NEW.order_id = 'order_00701'
            BEGIN
                SELECT RAISE(ABORT, 'injected transient failure');
            END;
            """
        )
        connection.commit()

    with pytest.raises(BatchProcessingError, match="injected transient failure"):
        process_batch(database_path, batches["incremental"])

    assert _target_digest(database_path) == before_digest
    assert warehouse_counts(database_path) == {
        **FULL_COUNTS,
        "etl_batch": 2,
    }
    assert (
        _scalar(
            database_path,
            "SELECT capacity FROM dim_event WHERE event_id = 'event_001'",
        )
        == 6600
    )
    assert _query(
        database_path,
        """
        SELECT status, message
        FROM etl_batch
        WHERE batch_id = 'batch_002_incremental'
        """,
    ) == [{"status": "failed", "message": "injected transient failure"}]
    assert (
        _scalar(
            database_path,
            "SELECT COUNT(*) FROM etl_file WHERE batch_id = 'batch_002_incremental'",
        )
        == 0
    )

    with closing(sqlite3.connect(database_path)) as connection:
        connection.execute("DROP TRIGGER fail_incremental_once")
        connection.commit()

    retry = process_batch(database_path, batches["incremental"])
    assert (
        retry.status,
        retry.input_rows,
        retry.accepted_rows,
        retry.rejected_rows,
    ) == ("succeeded", 376, 376, 0)
    assert warehouse_counts(database_path) == INCREMENTAL_COUNTS
    assert (
        _scalar(
            database_path,
            "SELECT capacity FROM dim_event WHERE event_id = 'event_001'",
        )
        == 7000
    )

    retry_digest = _target_digest(database_path)
    replay = process_batch(database_path, batches["incremental"])
    assert replay.status == "skipped"
    assert replay.manifest_sha256 == retry.manifest_sha256
    assert _target_digest(database_path) == retry_digest


def test_manifest_tamper_causes_hash_mismatch_without_target_writes(
    tmp_path: Path,
) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    events_path = batches["full"] / "events.csv"
    events_path.write_bytes(events_path.read_bytes() + b"\n")

    with pytest.raises(BatchProcessingError, match="hash mismatch for events.csv"):
        process_batch(database_path, batches["full"])

    assert warehouse_counts(database_path) == {
        name: 1 if name == "etl_batch" else 0 for name in FULL_COUNTS
    }
    assert _query(
        database_path,
        """
        SELECT status, input_rows, accepted_rows, rejected_rows
        FROM etl_batch
        WHERE batch_id = 'batch_001_full'
        """,
    ) == [
        {
            "status": "failed",
            "input_rows": 0,
            "accepted_rows": 0,
            "rejected_rows": 0,
        }
    ]
    assert _scalar(database_path, "SELECT COUNT(*) FROM etl_file") == 0


def test_reused_batch_id_with_changed_manifest_is_rejected(
    tmp_path: Path,
) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])
    before_digest = _target_digest(database_path)

    manifest_path = batches["full"] / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["created_at"] = "2026-10-02T12:00:00Z"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(BatchCollisionError, match="already exists with different"):
        process_batch(database_path, batches["full"])

    assert _target_digest(database_path) == before_digest
    assert warehouse_counts(database_path) == FULL_COUNTS
    assert (
        _scalar(
            database_path,
            "SELECT COUNT(*) FROM etl_batch WHERE batch_id = 'batch_001_full'",
        )
        == 1
    )


def test_equal_timestamp_changed_payload_is_quarantined(tmp_path: Path) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])
    before_digest = _target_digest(database_path)

    collision_batch = _write_batch(
        tmp_path / "batch_equal_timestamp_collision",
        "batch_equal_timestamp_collision",
        {
            "events": (
                CONTRACTS["events"].fields,
                [
                    _event_row(
                        capacity=6601,
                        source_updated_at="2026-08-01T12:00:00Z",
                    )
                ],
            )
        },
    )
    result = process_batch(database_path, collision_batch)

    assert (
        result.status,
        result.input_rows,
        result.accepted_rows,
        result.rejected_rows,
    ) == ("succeeded", 1, 0, 1)
    assert _target_digest(database_path) == before_digest
    assert (
        _scalar(
            database_path,
            "SELECT capacity FROM dim_event WHERE event_id = 'event_001'",
        )
        == 6600
    )
    assert _query(
        database_path,
        """
        SELECT error_code, error_message
        FROM etl_reject
        WHERE batch_id = 'batch_equal_timestamp_collision'
        """,
    ) == [
        {
            "error_code": "SOURCE_COLLISION",
            "error_message": (
                "SOURCE_COLLISION: equal source_updated_at carries a different payload"
            ),
        }
    ]


def test_stale_row_is_quarantined_without_regression(tmp_path: Path) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])
    process_batch(database_path, batches["incremental"])
    before_digest = _target_digest(database_path)

    stale_batch = _write_batch(
        tmp_path / "batch_stale_event",
        "batch_stale_event",
        {
            "events": (
                CONTRACTS["events"].fields,
                [
                    _event_row(
                        capacity=9999,
                        source_updated_at="2026-08-02T12:00:00Z",
                    )
                ],
            )
        },
    )
    result = process_batch(database_path, stale_batch)

    assert (
        result.status,
        result.input_rows,
        result.accepted_rows,
        result.rejected_rows,
    ) == ("succeeded", 1, 0, 1)
    assert _target_digest(database_path) == before_digest
    assert _query(
        database_path,
        """
        SELECT capacity, source_updated_at
        FROM dim_event
        WHERE event_id = 'event_001'
        """,
    ) == [{"capacity": 7000, "source_updated_at": "2026-09-05T12:00:00Z"}]
    reject = _query(
        database_path,
        """
        SELECT error_code, error_message
        FROM etl_reject
        WHERE batch_id = 'batch_stale_event'
        """,
    )
    assert reject[0]["error_code"] == "STALE_ROW"
    assert reject[0]["error_message"].startswith(
        "STALE_ROW: incoming 2026-08-02T12:00:00Z predates current 2026-09-05T12:00:00Z"
    )


def test_latest_consent_uses_source_timestamp_before_identifier_tiebreak(
    tmp_path: Path,
) -> None:
    batches = generate_demo(tmp_path / "fixtures")
    database_path = tmp_path / "warehouse.db"
    process_batch(database_path, batches["full"])

    consent_batch = _write_batch(
        tmp_path / "batch_consent_tiebreak",
        "batch_consent_tiebreak",
        {
            "consents": (
                CONTRACTS["consents"].fields,
                [
                    {
                        "consent_event_id": "consent_tie_z",
                        "fan_id": "fan_0001",
                        "channel": "email",
                        "consent_status": "granted",
                        "effective_at": "2027-01-01T12:00:00Z",
                        "source_updated_at": "2027-01-02T12:00:00Z",
                    },
                    {
                        "consent_event_id": "consent_tie_a",
                        "fan_id": "fan_0001",
                        "channel": "email",
                        "consent_status": "revoked",
                        "effective_at": "2027-01-01T12:00:00Z",
                        "source_updated_at": "2027-01-03T12:00:00Z",
                    },
                ],
            )
        },
    )

    result = process_batch(database_path, consent_batch)

    assert (result.input_rows, result.accepted_rows, result.rejected_rows) == (2, 2, 0)
    assert (
        _scalar(
            database_path,
            """
            SELECT latest_email_consent
            FROM mart_fan_profile
            WHERE fan_id = 'fan_0001'
            """,
        )
        == "revoked"
    )
