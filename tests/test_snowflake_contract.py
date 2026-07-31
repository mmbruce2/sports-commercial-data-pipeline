from __future__ import annotations

import hashlib
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNOWFLAKE_SQL = PROJECT_ROOT / "sql" / "snowflake"


def _batch_id(sql: str) -> str:
    match = re.search(r"SET BATCH_ID = '([^']+)';", sql)
    assert match is not None
    return match.group(1)


def test_smoke_seed_and_merge_share_batch_identity_and_manifest() -> None:
    seed_path = SNOWFLAKE_SQL / "15_smoke_seed.sql"
    seed_sql = seed_path.read_text(encoding="utf-8")
    merge_sql = (SNOWFLAKE_SQL / "20_merge.sql").read_text(encoding="utf-8")
    seed_sha256 = hashlib.sha256(seed_path.read_bytes()).hexdigest()

    assert _batch_id(seed_sql) == _batch_id(merge_sql)
    assert f"'{seed_sha256}'" in merge_sql


def test_snowflake_merge_retains_hardened_batch_guards() -> None:
    merge_sql = (SNOWFLAKE_SQL / "20_merge.sql").read_text(encoding="utf-8")

    required_controls = (
        "BATCH_ID_COLLISION EXCEPTION",
        "MANIFEST_SHA256 IS DISTINCT FROM $MANIFEST_SHA256",
        "RAW_ROW_ID_CONTRACT EXCEPTION",
        "SUM(ROWS_SEEN) = 0",
        "SUM(IFF(ROWS_SEEN <> ROW_IDS, 1, 0)) > 0",
        "SET PROCESS_BATCH =",
        "COALESCE(COUNT_IF(",
        "same batch contains equal-time event payloads with different hashes",
        "same immutable consent_event_id carries different payloads in one batch",
        "COUNT(DISTINCT ENTITY, SOURCE_ROW_ID)",
        "IFF($PROCESS_BATCH, 'processed', 'skipped') AS RUN_OUTCOME",
    )

    for control in required_controls:
        assert control in merge_sql

    assert merge_sql.count("AND REJECTED.ENTITY =") == 6


def test_snowflake_quality_rejects_an_empty_smoke_source() -> None:
    quality_sql = (SNOWFLAKE_SQL / "50_quality.sql").read_text(encoding="utf-8")

    assert "IFF(SUM(ROWS_SEEN) = 0, 1, 0) + SUM(INVALID_ROWS)" in quality_sql
    assert quality_sql.count("COUNT(*), COUNT(*) - COUNT(DISTINCT RAW_ROW_ID)") == 5


def test_snowflake_and_local_marts_share_consent_tiebreak() -> None:
    snowflake_sql = (SNOWFLAKE_SQL / "30_marts.sql").read_text(encoding="utf-8")
    local_sql = (PROJECT_ROOT / "src" / "sports_pipeline" / "pipeline.py").read_text(
        encoding="utf-8"
    )
    normalized_snowflake = re.sub(r"\s+", " ", snowflake_sql).lower()
    normalized_local = re.sub(r"\s+", " ", local_sql).lower()

    assert (
        "effective_at desc, source_updated_at desc, consent_event_id desc" in normalized_snowflake
    )
    assert (
        "consent.effective_at desc, consent.source_updated_at desc, consent.consent_event_id desc"
    ) in normalized_local
