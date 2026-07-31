"""Deterministic synthetic source generation for the acceptance pipeline."""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sports_pipeline.contracts import CONTRACTS, ENTITY_ORDER

SCHEMA_VERSION = "1.0"
DEFAULT_SEED = 20260730
BASE_TIME = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def _email_hash(index: int) -> str:
    synthetic_address = f"fan{index:04d}@example.invalid"
    return hashlib.sha256(synthetic_address.encode("utf-8")).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_batch(
    batch_dir: Path,
    batch_id: str,
    rows_by_entity: Mapping[str, Iterable[Mapping[str, object]]],
    *,
    created_at: datetime,
) -> Path:
    batch_dir.mkdir(parents=True, exist_ok=True)
    file_entries: list[dict[str, object]] = []

    for entity in ENTITY_ORDER:
        if entity not in rows_by_entity:
            continue
        rows = list(rows_by_entity[entity])
        output_path = batch_dir / f"{entity}.csv"
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CONTRACTS[entity].fields)
            writer.writeheader()
            writer.writerows(rows)
        file_entries.append(
            {
                "entity": entity,
                "file": output_path.name,
                "row_count": len(rows),
                "sha256": _sha256(output_path),
            }
        )

    manifest = {
        "batch_id": batch_id,
        "schema_version": SCHEMA_VERSION,
        "created_at": _iso(created_at),
        "files": file_entries,
    }
    manifest_path = batch_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest_path


def _full_rows(rng: random.Random) -> dict[str, list[dict[str, object]]]:
    events: list[dict[str, object]] = []
    for index in range(1, 13):
        events.append(
            {
                "event_id": f"event_{index:03d}",
                "event_name": f"Indianapolis Home Event {index:02d}",
                "event_date": (BASE_TIME.date() + timedelta(days=7 * index)).isoformat(),
                "venue_name": "Central Indiana Stadium",
                "market": "Indianapolis",
                "capacity": 6200 + (index % 3) * 400,
                "source_updated_at": _iso(BASE_TIME),
            }
        )

    fans: list[dict[str, object]] = []
    markets = ("Indianapolis", "Central Indiana", "Northern Indiana", "Southern Indiana")
    for index in range(1, 251):
        fans.append(
            {
                "fan_id": f"fan_{index:04d}",
                "fan_token": f"token_{index:04d}",
                "email_hash": _email_hash(index),
                "home_market": markets[index % len(markets)],
                "created_at": _iso(BASE_TIME - timedelta(days=index % 180)),
                "source_updated_at": _iso(BASE_TIME),
            }
        )

    channels = ("email", "sms", "push", "social")
    campaigns: list[dict[str, object]] = []
    for index in range(1, 7):
        start = BASE_TIME + timedelta(days=(index - 1) * 14)
        campaigns.append(
            {
                "campaign_id": f"campaign_{index:03d}",
                "campaign_name": f"Home Event Campaign {index:02d}",
                "channel": channels[(index - 1) % len(channels)],
                "starts_at": _iso(start),
                "ends_at": _iso(start + timedelta(days=10)),
                "source_updated_at": _iso(BASE_TIME),
            }
        )

    consents: list[dict[str, object]] = []
    for index in range(1, 251):
        consents.append(
            {
                "consent_event_id": f"consent_{index:05d}",
                "fan_id": f"fan_{index:04d}",
                "channel": "email",
                "consent_status": "granted",
                "effective_at": _iso(BASE_TIME - timedelta(days=index % 90)),
                "source_updated_at": _iso(BASE_TIME),
            }
        )
    for index in range(1, 51):
        consents.append(
            {
                "consent_event_id": f"consent_{250 + index:05d}",
                "fan_id": f"fan_{index * 5:04d}",
                "channel": "sms",
                "consent_status": "granted",
                "effective_at": _iso(BASE_TIME - timedelta(days=index % 60)),
                "source_updated_at": _iso(BASE_TIME),
            }
        )

    ticket_orders: list[dict[str, object]] = []
    statuses = ("completed",) * 18 + ("refunded", "cancelled")
    for index in range(1, 701):
        campaign_index = rng.randint(1, 6)
        event_index = rng.randint(campaign_index * 2, 12)
        campaign_start = BASE_TIME + timedelta(days=(campaign_index - 1) * 14)
        ordered_at = campaign_start + timedelta(minutes=rng.randint(0, 9 * 24 * 60))
        ticket_orders.append(
            {
                "order_id": f"order_{index:05d}",
                "fan_id": f"fan_{rng.randint(1, 250):04d}",
                "event_id": f"event_{event_index:03d}",
                "campaign_id": f"campaign_{campaign_index:03d}",
                "ordered_at": _iso(ordered_at),
                "quantity": rng.choice((1, 1, 2, 2, 3, 4)),
                "unit_price_cents": rng.choice((4500, 5500, 6500, 8000, 9500)),
                "order_status": rng.choice(statuses),
                "source_updated_at": _iso(ordered_at),
            }
        )

    engagements: list[dict[str, object]] = []
    event_types = ("delivered",) * 5 + ("open",) * 3 + ("click", "unsubscribe")
    for index in range(1, 1201):
        campaign_index = rng.randint(1, 6)
        campaign_start = BASE_TIME + timedelta(days=(campaign_index - 1) * 14)
        occurred_at = campaign_start + timedelta(minutes=rng.randint(0, 9 * 24 * 60))
        engagements.append(
            {
                "engagement_id": f"engagement_{index:05d}",
                "fan_id": f"fan_{rng.randint(1, 250):04d}",
                "campaign_id": f"campaign_{campaign_index:03d}",
                "event_type": rng.choice(event_types),
                "occurred_at": _iso(occurred_at),
                "source_updated_at": _iso(occurred_at),
            }
        )

    return {
        "events": events,
        "fans": fans,
        "campaigns": campaigns,
        "consents": consents,
        "ticket_orders": ticket_orders,
        "engagements": engagements,
    }


def _incremental_rows(rng: random.Random) -> dict[str, list[dict[str, object]]]:
    update_time = BASE_TIME + timedelta(days=35)
    events = [
        {
            "event_id": "event_001",
            "event_name": "Indianapolis Home Event 01",
            "event_date": (BASE_TIME.date() + timedelta(days=7)).isoformat(),
            "venue_name": "Central Indiana Stadium",
            "market": "Indianapolis",
            "capacity": 7000,
            "source_updated_at": _iso(update_time),
        },
        *[
            {
                "event_id": f"event_{index:03d}",
                "event_name": f"Indianapolis Home Event {index:02d}",
                "event_date": (BASE_TIME.date() + timedelta(days=7 * index)).isoformat(),
                "venue_name": "Central Indiana Stadium",
                "market": "Indianapolis",
                "capacity": 6800,
                "source_updated_at": _iso(update_time),
            }
            for index in range(13, 15)
        ],
    ]

    fans = [
        {
            "fan_id": "fan_0001",
            "fan_token": "token_0001",
            "email_hash": _email_hash(1),
            "home_market": "Indianapolis Metro",
            "created_at": _iso(BASE_TIME - timedelta(days=1)),
            "source_updated_at": _iso(update_time),
        },
        *[
            {
                "fan_id": f"fan_{index:04d}",
                "fan_token": f"token_{index:04d}",
                "email_hash": _email_hash(index),
                "home_market": "Central Indiana",
                "created_at": _iso(update_time - timedelta(days=index % 14)),
                "source_updated_at": _iso(update_time),
            }
            for index in range(251, 271)
        ],
    ]

    campaigns = [
        {
            "campaign_id": "campaign_001",
            "campaign_name": "Home Event Campaign 01 - Optimized",
            "channel": "email",
            "starts_at": _iso(BASE_TIME),
            "ends_at": _iso(BASE_TIME + timedelta(days=12)),
            "source_updated_at": _iso(update_time),
        },
        {
            "campaign_id": "campaign_007",
            "campaign_name": "Late Season Retention",
            "channel": "push",
            "starts_at": _iso(update_time),
            "ends_at": _iso(update_time + timedelta(days=14)),
            "source_updated_at": _iso(update_time),
        },
    ]

    consents: list[dict[str, object]] = []
    for offset, fan_index in enumerate(range(251, 271), start=1):
        consents.append(
            {
                "consent_event_id": f"consent_{300 + offset:05d}",
                "fan_id": f"fan_{fan_index:04d}",
                "channel": "email",
                "consent_status": "granted",
                "effective_at": _iso(update_time),
                "source_updated_at": _iso(update_time),
            }
        )
    for offset, fan_index in enumerate(range(1, 11), start=21):
        consents.append(
            {
                "consent_event_id": f"consent_{300 + offset:05d}",
                "fan_id": f"fan_{fan_index:04d}",
                "channel": "email",
                "consent_status": "revoked",
                "effective_at": _iso(update_time + timedelta(minutes=offset)),
                "source_updated_at": _iso(update_time + timedelta(minutes=offset)),
            }
        )

    ticket_orders: list[dict[str, object]] = []
    for index in range(701, 821):
        ordered_at = update_time + timedelta(minutes=index - 700)
        ticket_orders.append(
            {
                "order_id": f"order_{index:05d}",
                "fan_id": f"fan_{rng.randint(1, 270):04d}",
                "event_id": f"event_{rng.randint(7, 14):03d}",
                "campaign_id": "campaign_007",
                "ordered_at": _iso(ordered_at),
                "quantity": rng.choice((1, 2, 2, 3)),
                "unit_price_cents": rng.choice((5000, 6500, 8000, 10000)),
                "order_status": "completed",
                "source_updated_at": _iso(ordered_at),
            }
        )

    engagements: list[dict[str, object]] = []
    for index in range(1201, 1401):
        occurred_at = update_time + timedelta(minutes=(index - 1200) * 3)
        engagements.append(
            {
                "engagement_id": f"engagement_{index:05d}",
                "fan_id": f"fan_{rng.randint(1, 270):04d}",
                "campaign_id": "campaign_007",
                "event_type": rng.choice(("delivered", "open", "click")),
                "occurred_at": _iso(occurred_at),
                "source_updated_at": _iso(occurred_at),
            }
        )

    return {
        "events": events,
        "fans": fans,
        "campaigns": campaigns,
        "consents": consents,
        "ticket_orders": ticket_orders,
        "engagements": engagements,
    }


def _quarantine_rows() -> dict[str, list[dict[str, object]]]:
    moment = BASE_TIME + timedelta(days=40)
    common = {
        "fan_id": "fan_0001",
        "event_id": "event_013",
        "campaign_id": "campaign_007",
        "ordered_at": _iso(moment),
        "unit_price_cents": 7500,
        "order_status": "completed",
        "source_updated_at": _iso(moment),
    }
    return {
        "ticket_orders": [
            {"order_id": "order_q_001", "quantity": 2, **common},
            {"order_id": "order_q_002", "quantity": 0, **common},
            {
                "order_id": "order_q_003",
                "fan_id": "fan_9999",
                "quantity": 1,
                **{key: value for key, value in common.items() if key != "fan_id"},
            },
        ]
    }


def _recovery_rows() -> dict[str, list[dict[str, object]]]:
    update_time = BASE_TIME + timedelta(days=42)
    return {
        "events": [
            {
                "event_id": "event_002",
                "event_name": "Indianapolis Home Event 02",
                "event_date": (BASE_TIME.date() + timedelta(days=14)).isoformat(),
                "venue_name": "Central Indiana Stadium",
                "market": "Indianapolis",
                "capacity": 7200,
                "source_updated_at": _iso(update_time),
            }
        ]
    }


def _write_schema_drift_batch(batch_dir: Path) -> Path:
    batch_dir.mkdir(parents=True, exist_ok=True)
    output_path = batch_dir / "events.csv"
    wrong_fields = (
        "event_id",
        "event_name",
        "event_date",
        "venue_name",
        "market",
        "seat_count",
        "source_updated_at",
    )
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=wrong_fields)
        writer.writeheader()
        writer.writerow(
            {
                "event_id": "event_003",
                "event_name": "Schema Drift Attempt",
                "event_date": "2026-09-01",
                "venue_name": "Central Indiana Stadium",
                "market": "Indianapolis",
                "seat_count": 8000,
                "source_updated_at": _iso(BASE_TIME + timedelta(days=41)),
            }
        )
    manifest = {
        "batch_id": "batch_004_schema_drift",
        "schema_version": SCHEMA_VERSION,
        "created_at": _iso(BASE_TIME + timedelta(days=41)),
        "files": [
            {
                "entity": "events",
                "file": output_path.name,
                "row_count": 1,
                "sha256": _sha256(output_path),
            }
        ],
    }
    manifest_path = batch_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest_path


def generate_demo(root: Path, *, seed: int = DEFAULT_SEED) -> dict[str, Path]:
    """Create all deterministic acceptance batches beneath ``root``."""

    rng = random.Random(seed)
    batches_root = root / "batches"
    manifests = {
        "full": _write_batch(
            batches_root / "batch_001_full",
            "batch_001_full",
            _full_rows(rng),
            created_at=BASE_TIME,
        ),
        "incremental": _write_batch(
            batches_root / "batch_002_incremental",
            "batch_002_incremental",
            _incremental_rows(rng),
            created_at=BASE_TIME + timedelta(days=35),
        ),
        "quarantine": _write_batch(
            batches_root / "batch_003_quarantine",
            "batch_003_quarantine",
            _quarantine_rows(),
            created_at=BASE_TIME + timedelta(days=40),
        ),
        "schema_drift": _write_schema_drift_batch(batches_root / "batch_004_schema_drift"),
        "recovery": _write_batch(
            batches_root / "batch_005_recovery",
            "batch_005_recovery",
            _recovery_rows(),
            created_at=BASE_TIME + timedelta(days=42),
        ),
    }
    return {name: path.parent for name, path in manifests.items()}
