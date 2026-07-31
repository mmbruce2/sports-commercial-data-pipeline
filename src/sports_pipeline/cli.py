"""Command-line entrypoint and end-to-end acceptance drill."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sports_pipeline.generator import DEFAULT_SEED, generate_demo
from sports_pipeline.pipeline import (
    BatchProcessingError,
    process_batch,
    warehouse_counts,
)
from sports_pipeline.quality import quality_passed, run_quality_checks, write_quality_report


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def _acceptance_report_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Sports Commercial Data Pipeline Acceptance",
        "",
        f"Status: **{report['status'].upper()}**",
        "",
        "This report covers deterministic synthetic data only. It is portfolio evidence, "
        "not professional production tenure or a real sports-organization deployment.",
        "",
        "## Batch behavior",
        "",
        "| Step | Batch | Status | Input | Accepted | Rejected |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for step in report["steps"]:
        lines.append(
            "| {step} | {batch_id} | {status} | {input_rows} | {accepted_rows} | "
            "{rejected_rows} |".format(**step)
        )
    lines.extend(
        [
            "",
            "## Warehouse counts",
            "",
            "| Object | Rows |",
            "| --- | ---: |",
        ]
    )
    for name, count in sorted(report["warehouse_counts"].items()):
        lines.append(f"| `{name}` | {count} |")
    lines.extend(
        [
            "",
            "## Exact evidence",
            "",
            f"- Completed revenue: {report['exact_evidence']['completed_revenue_cents']:,} cents.",
            f"- Quarantine reason codes: `{report['exact_evidence']['reject_codes']}`.",
            f"- Recovered `event_002` capacity: "
            f"{report['exact_evidence']['recovery_event_capacity']:,}.",
            "",
            "## Quality checks",
            "",
            "| Check | Result | Observed | Expected |",
            "| --- | --- | --- | --- |",
        ]
    )
    for check in report["quality_checks"]:
        lines.append(
            f"| `{check['name']}` | {'PASS' if check['passed'] else 'FAIL'} | "
            f"{check['observed']} | {check['expected']} |"
        )
    lines.extend(
        [
            "",
            "## Demonstrated controls",
            "",
            "- Manifest hashes and declared row counts are verified before commit.",
            "- Identical successful batches are skipped idempotently.",
            "- Invalid rows are quarantined with reason codes and payload evidence.",
            "- Schema drift fails the entire batch before any target mutation.",
            "- A corrected recovery batch succeeds after the failed drift attempt.",
            "- Referential, privacy, reconciliation, domain, and capacity checks pass.",
            "",
        ]
    )
    return "\n".join(lines)


def run_acceptance(work_dir: Path, *, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Execute full, replay, incremental, quarantine, failure, and recovery paths."""

    work_dir.mkdir(parents=True, exist_ok=True)
    batches = generate_demo(work_dir / "fixtures", seed=seed)
    database_path = work_dir / "warehouse.db"
    steps: list[dict[str, Any]] = []

    full = process_batch(database_path, batches["full"])
    steps.append({"step": "full_load", **full.to_dict()})

    replay = process_batch(database_path, batches["full"])
    steps.append({"step": "idempotent_replay", **replay.to_dict()})

    incremental = process_batch(database_path, batches["incremental"])
    steps.append({"step": "incremental_load", **incremental.to_dict()})

    quarantine = process_batch(database_path, batches["quarantine"])
    steps.append({"step": "row_quarantine", **quarantine.to_dict()})

    try:
        process_batch(database_path, batches["schema_drift"])
    except BatchProcessingError as exc:
        steps.append(
            {
                "step": "schema_drift",
                "batch_id": "batch_004_schema_drift",
                "status": "failed_as_expected",
                "manifest_sha256": "",
                "input_rows": 0,
                "accepted_rows": 0,
                "rejected_rows": 0,
                "message": str(exc),
            }
        )
    else:
        steps.append(
            {
                "step": "schema_drift",
                "batch_id": "batch_004_schema_drift",
                "status": "unexpected_success",
                "manifest_sha256": "",
                "input_rows": 0,
                "accepted_rows": 0,
                "rejected_rows": 0,
                "message": "schema drift should have failed",
            }
        )

    recovery = process_batch(database_path, batches["recovery"])
    steps.append({"step": "recovery_load", **recovery.to_dict()})

    checks = run_quality_checks(database_path)
    check_payload = [check.to_dict() for check in checks]
    counts = warehouse_counts(database_path)
    expected_counts = {
        "dim_campaign": 7,
        "dim_event": 14,
        "dim_fan": 270,
        "etl_batch": 5,
        "etl_reject": 2,
        "fact_consent_event": 330,
        "fact_engagement": 1400,
        "fact_ticket_order": 821,
    }
    connection = sqlite3.connect(database_path)
    completed_revenue_cents = connection.execute(
        """
        SELECT COALESCE(SUM(quantity * unit_price_cents), 0)
        FROM fact_ticket_order
        WHERE order_status = 'completed'
        """
    ).fetchone()[0]
    reject_codes = {
        row[0]: row[1]
        for row in connection.execute(
            "SELECT error_code, COUNT(*) FROM etl_reject GROUP BY error_code"
        ).fetchall()
    }
    recovery_capacity = connection.execute(
        "SELECT capacity FROM dim_event WHERE event_id = 'event_002'"
    ).fetchone()[0]
    connection.close()
    exact_evidence = {
        "expected_counts": expected_counts,
        "counts_match": counts == expected_counts,
        "completed_revenue_cents": completed_revenue_cents,
        "expected_completed_revenue_cents": 11_455_000,
        "revenue_matches": completed_revenue_cents == 11_455_000,
        "reject_codes": reject_codes,
        "expected_reject_codes": {"FOREIGN_KEY": 1, "ROW_VALIDATION": 1},
        "reject_codes_match": reject_codes == {"FOREIGN_KEY": 1, "ROW_VALIDATION": 1},
        "recovery_event_capacity": recovery_capacity,
        "expected_recovery_event_capacity": 7200,
        "recovery_value_matches": recovery_capacity == 7200,
    }
    exact_evidence_passed = all(
        (
            exact_evidence["counts_match"],
            exact_evidence["revenue_matches"],
            exact_evidence["reject_codes_match"],
            exact_evidence["recovery_value_matches"],
        )
    )
    expected_step_statuses = {
        "full_load": "succeeded",
        "idempotent_replay": "skipped",
        "incremental_load": "succeeded",
        "row_quarantine": "succeeded",
        "schema_drift": "failed_as_expected",
        "recovery_load": "succeeded",
    }
    behavior_passed = all(step["status"] == expected_step_statuses[step["step"]] for step in steps)
    status = (
        "passed"
        if behavior_passed and quality_passed(checks) and exact_evidence_passed
        else "failed"
    )
    report = {
        "status": status,
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "seed": seed,
        "database_path": str(database_path),
        "steps": steps,
        "warehouse_counts": counts,
        "exact_evidence": exact_evidence,
        "quality_checks": check_payload,
    }

    artifact_dir = work_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    report_path = artifact_dir / "acceptance-report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (artifact_dir / "acceptance-report.md").write_text(
        _acceptance_report_markdown(report),
        encoding="utf-8",
    )
    write_quality_report(checks, artifact_dir / "quality-report.json")
    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sports-pipeline",
        description="Reproducible sports commercial data pipeline.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate_parser = subparsers.add_parser("generate", help="Generate synthetic batches.")
    generate_parser.add_argument("--output", type=Path, required=True)
    generate_parser.add_argument("--seed", type=int, default=DEFAULT_SEED)

    run_parser = subparsers.add_parser("run", help="Process one manifest-controlled batch.")
    run_parser.add_argument("--database", type=Path, required=True)
    run_parser.add_argument("--batch", type=Path, required=True)

    verify_parser = subparsers.add_parser("verify", help="Run warehouse quality checks.")
    verify_parser.add_argument("--database", type=Path, required=True)

    acceptance_parser = subparsers.add_parser(
        "acceptance",
        help="Run the complete local acceptance drill.",
    )
    acceptance_parser.add_argument("--work-dir", type=Path, required=True)
    acceptance_parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "generate":
        paths = generate_demo(args.output, seed=args.seed)
        _print_json({name: str(path) for name, path in paths.items()})
        return 0
    if args.command == "run":
        result = process_batch(args.database, args.batch)
        _print_json(result.to_dict())
        return 0
    if args.command == "verify":
        checks = run_quality_checks(args.database)
        _print_json([check.to_dict() for check in checks])
        return 0 if quality_passed(checks) else 1
    if args.command == "acceptance":
        report = run_acceptance(args.work_dir, seed=args.seed)
        _print_json(report)
        return 0 if report["status"] == "passed" else 1
    raise sqlite3.OperationalError(f"unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
