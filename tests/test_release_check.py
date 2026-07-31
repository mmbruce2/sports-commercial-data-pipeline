from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "release_check.py"
SPEC = importlib.util.spec_from_file_location("sports_pipeline_release_check", SCRIPT_PATH)
assert SPEC and SPEC.loader
RELEASE_CHECK = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = RELEASE_CHECK
SPEC.loader.exec_module(RELEASE_CHECK)


def test_public_release_inspection_accepts_safe_files(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("Synthetic data only.\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")

    issues = RELEASE_CHECK.inspect_tracked_files(
        tmp_path,
        ["README.md", ".env.example"],
        max_file_bytes=1_024,
    )

    assert issues == []


def test_public_release_inspection_rejects_known_hazards(tmp_path: Path) -> None:
    secret = "sk-" + "proj-" + ("A" * 24)
    private_path = "/" + "Users/example/private/output.json"
    (tmp_path / "unsafe.txt").write_text(f"{secret}\n{private_path}\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("", encoding="utf-8")
    (tmp_path / "large.bin").write_bytes(b"x" * 1_025)

    issues = RELEASE_CHECK.inspect_tracked_files(
        tmp_path,
        ["unsafe.txt", ".env.local", "large.bin"],
        max_file_bytes=1_024,
    )

    assert any("OpenAI credential" in issue for issue in issues)
    assert any("private local path" in issue for issue in issues)
    assert any("credential-like filename" in issue for issue in issues)
    assert any("exceeds 1024 bytes" in issue for issue in issues)
