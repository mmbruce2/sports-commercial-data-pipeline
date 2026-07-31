"""Warehouse-level quality and reconciliation checks."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    observed: Any
    expected: Any
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _scalar(connection: sqlite3.Connection, sql: str) -> Any:
    return connection.execute(sql).fetchone()[0]


def _zero_check(
    connection: sqlite3.Connection,
    *,
    name: str,
    sql: str,
    detail: str,
) -> CheckResult:
    observed = _scalar(connection, sql)
    return CheckResult(
        name=name,
        passed=observed == 0,
        observed=observed,
        expected=0,
        detail=detail,
    )


def run_quality_checks(database_path: Path) -> list[CheckResult]:
    """Run structural, referential, privacy, and business-rule checks."""

    connection = sqlite3.connect(database_path)
    results: list[CheckResult] = []

    succeeded_batches = _scalar(
        connection,
        "SELECT COUNT(*) FROM etl_batch WHERE status = 'succeeded'",
    )
    results.append(
        CheckResult(
            name="succeeded_batch_present",
            passed=succeeded_batches > 0,
            observed=succeeded_batches,
            expected=">= 1",
            detail="At least one manifest-controlled batch reached a committed state.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="batch_reconciliation",
            sql="""
                SELECT COUNT(*) FROM etl_batch
                WHERE status = 'succeeded'
                  AND input_rows != accepted_rows + rejected_rows
            """,
            detail="Every successful batch reconciles input to accepted plus rejected rows.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="failed_batch_isolation",
            sql="""
                SELECT COUNT(*)
                FROM etl_file AS file
                JOIN etl_batch AS batch ON batch.batch_id = file.batch_id
                WHERE batch.status = 'failed'
            """,
            detail="Failed schema-drift batches leave no committed file records.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="orphan_ticket_fans",
            sql="""
                SELECT COUNT(*)
                FROM fact_ticket_order AS orders
                LEFT JOIN dim_fan AS fan ON fan.fan_id = orders.fan_id
                WHERE fan.fan_id IS NULL
            """,
            detail="Every ticket order maps to a modeled fan.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="orphan_ticket_events",
            sql="""
                SELECT COUNT(*)
                FROM fact_ticket_order AS orders
                LEFT JOIN dim_event AS event ON event.event_id = orders.event_id
                WHERE event.event_id IS NULL
            """,
            detail="Every ticket order maps to a modeled event.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="orphan_campaign_attribution",
            sql="""
                SELECT COUNT(*)
                FROM fact_ticket_order AS orders
                LEFT JOIN dim_campaign AS campaign
                  ON campaign.campaign_id = orders.campaign_id
                WHERE campaign.campaign_id IS NULL
            """,
            detail="Every attributed order maps to a modeled campaign.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="orphan_engagements",
            sql="""
                SELECT COUNT(*)
                FROM fact_engagement AS engagement
                LEFT JOIN dim_fan AS fan ON fan.fan_id = engagement.fan_id
                LEFT JOIN dim_campaign AS campaign
                  ON campaign.campaign_id = engagement.campaign_id
                WHERE fan.fan_id IS NULL OR campaign.campaign_id IS NULL
            """,
            detail="Every engagement maps to a modeled fan and campaign.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="orphan_consents",
            sql="""
                SELECT COUNT(*)
                FROM fact_consent_event AS consent
                LEFT JOIN dim_fan AS fan ON fan.fan_id = consent.fan_id
                WHERE fan.fan_id IS NULL
            """,
            detail="Every consent event maps to a modeled fan.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="invalid_order_values",
            sql="""
                SELECT COUNT(*) FROM fact_ticket_order
                WHERE quantity <= 0
                   OR unit_price_cents < 0
                   OR order_status NOT IN ('completed', 'refunded', 'cancelled')
            """,
            detail="Modeled orders retain valid quantities, prices, and statuses.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="event_capacity_guardrail",
            sql="""
                SELECT COUNT(*)
                FROM mart_event_performance
                WHERE tickets_sold > capacity OR capacity_utilization > 1.0
            """,
            detail="Completed synthetic ticket volume never exceeds event capacity.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="orders_precede_events",
            sql="""
                SELECT COUNT(*)
                FROM fact_ticket_order AS orders
                JOIN dim_event AS event ON event.event_id = orders.event_id
                WHERE date(orders.ordered_at) > date(event.event_date)
            """,
            detail="Synthetic ticket orders occur on or before their referenced event date.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="engagements_within_campaign_window",
            sql="""
                SELECT COUNT(*)
                FROM fact_engagement AS engagement
                JOIN dim_campaign AS campaign
                  ON campaign.campaign_id = engagement.campaign_id
                WHERE datetime(engagement.occurred_at) < datetime(campaign.starts_at)
                   OR datetime(engagement.occurred_at) > datetime(campaign.ends_at)
            """,
            detail="Synthetic engagement events remain inside their campaign windows.",
        )
    )
    results.append(
        _zero_check(
            connection,
            name="consent_domain",
            sql="""
                SELECT COUNT(*) FROM fact_consent_event
                WHERE channel NOT IN ('email', 'sms', 'push')
                   OR consent_status NOT IN ('granted', 'revoked')
            """,
            detail="Consent history uses only declared channels and statuses.",
        )
    )

    email_hashes = [
        row[0] for row in connection.execute("SELECT email_hash FROM dim_fan").fetchall()
    ]
    invalid_hashes = sum(
        1
        for value in email_hashes
        if len(value) != 64 or any(character not in "0123456789abcdef" for character in value)
    )
    results.append(
        CheckResult(
            name="opaque_fan_identity",
            passed=invalid_hashes == 0,
            observed=invalid_hashes,
            expected=0,
            detail="Fan identity is represented only by opaque IDs and SHA-256 hashes.",
        )
    )
    source_hash_tables = (
        "dim_event",
        "dim_fan",
        "dim_campaign",
        "fact_consent_event",
        "fact_ticket_order",
        "fact_engagement",
    )
    invalid_source_hashes = sum(
        _scalar(
            connection,
            f"""
                SELECT COUNT(*) FROM {table}
                WHERE length(source_row_hash) != 64
                   OR source_row_hash GLOB '*[^0-9a-f]*'
            """,
        )
        for table in source_hash_tables
    )
    results.append(
        CheckResult(
            name="source_row_hash_integrity",
            passed=invalid_source_hashes == 0,
            observed=invalid_source_hashes,
            expected=0,
            detail="Every modeled row retains a lowercase SHA-256 source fingerprint.",
        )
    )

    fan_rows = _scalar(connection, "SELECT COUNT(*) FROM dim_fan")
    fan_mart_rows = _scalar(connection, "SELECT COUNT(*) FROM mart_fan_profile")
    results.append(
        CheckResult(
            name="fan_mart_coverage",
            passed=fan_rows == fan_mart_rows and fan_rows > 0,
            observed=fan_mart_rows,
            expected=fan_rows,
            detail="The fan-facing mart contains one row per modeled fan.",
        )
    )
    event_rows = _scalar(connection, "SELECT COUNT(*) FROM dim_event")
    event_mart_rows = _scalar(connection, "SELECT COUNT(*) FROM mart_event_performance")
    results.append(
        CheckResult(
            name="event_mart_coverage",
            passed=event_rows == event_mart_rows and event_rows > 0,
            observed=event_mart_rows,
            expected=event_rows,
            detail="The event-performance mart contains one row per modeled event.",
        )
    )

    connection.close()
    return results


def quality_passed(checks: list[CheckResult]) -> bool:
    return all(check.passed for check in checks)


def write_quality_report(checks: list[CheckResult], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(
            {
                "status": "passed" if quality_passed(checks) else "failed",
                "checks": [check.to_dict() for check in checks],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
