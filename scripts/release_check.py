#!/usr/bin/env python3
"""Fail closed on public-release hazards, then run the canonical verification gate."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MAX_TRACKED_FILE_BYTES = 10 * 1024 * 1024

CREDENTIAL_FILENAMES = {
    ".env",
    "config.toml",
    "connections.toml",
    "credentials.json",
    "id_ed25519",
    "id_rsa",
    "secrets.json",
}
CREDENTIAL_SUFFIXES = {".jks", ".key", ".keystore", ".p12", ".pem", ".pfx"}

# Split recognizable prefixes so this checker does not flag its own source.
SECRET_PATTERNS = (
    (
        "OpenAI credential",
        re.compile(r"sk-" + r"(?:proj|svcacct)-[A-Za-z0-9_-]{20,}"),
    ),
    (
        "AWS access key",
        re.compile(r"(?:AKIA|ASIA)" + r"[0-9A-Z]{16}"),
    ),
    (
        "GitHub token",
        re.compile(r"(?:gh[pousr]_" + r"[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    ),
    (
        "Slack token",
        re.compile(r"xox[baprs]-" + r"[A-Za-z0-9-]{10,}"),
    ),
    (
        "private key block",
        re.compile(r"-----BEGIN " + r"(?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ),
    (
        "credential-bearing URL",
        re.compile(r"https?://" + r"[^/\s:@]+:[^/\s@]+@"),
    ),
    (
        "non-empty credential assignment",
        re.compile(
            r"(?im)^\s*(?:OPENAI_API_KEY|SNOWFLAKE_PASSWORD|AWS_SECRET_ACCESS_KEY|"
            r"AZURE_STORAGE_CONNECTION_STRING|DATABASE_URL|GITHUB_TOKEN)\s*=\s*"
            r"(?!(?:<.*>|\$\{.*\})\s*$)\S{8,}\s*$"
        ),
    ),
)
PRIVATE_PATH_PATTERNS = (
    re.compile(r"/" + r"(?:Users|home)/[A-Za-z0-9._-]+/"),
    re.compile(r"[A-Za-z]:" + r"\\Users\\[^\\\r\n]+\\"),
    re.compile(r"file://" + r"/(?:Users|home)/[A-Za-z0-9._-]+/"),
)


def git_release_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )
    return sorted({item.decode("utf-8") for item in result.stdout.split(b"\0") if item})


def credential_filename(relative_path: str) -> bool:
    path = Path(relative_path)
    name = path.name.lower()
    if name == ".env.example":
        return False
    if name in CREDENTIAL_FILENAMES or name.startswith(".env."):
        return True
    return path.suffix.lower() in CREDENTIAL_SUFFIXES


def inspect_tracked_files(
    repo_root: Path,
    tracked_files: list[str],
    *,
    max_file_bytes: int = MAX_TRACKED_FILE_BYTES,
) -> list[str]:
    issues: list[str] = []
    for relative_path in tracked_files:
        if credential_filename(relative_path):
            issues.append(f"credential-like filename is tracked: {relative_path}")

        path = repo_root / relative_path
        if not path.exists() and not path.is_symlink():
            issues.append(f"tracked path is missing from the worktree: {relative_path}")
            continue

        if path.is_symlink():
            content = os.readlink(path)
            size = len(content.encode("utf-8"))
        else:
            size = path.stat().st_size
            if size > max_file_bytes:
                issues.append(
                    f"tracked file exceeds {max_file_bytes} bytes: {relative_path} ({size} bytes)"
                )
                continue
            content = path.read_bytes().decode("utf-8", errors="ignore")

        if size > max_file_bytes:
            issues.append(
                f"tracked file exceeds {max_file_bytes} bytes: {relative_path} ({size} bytes)"
            )
            continue

        for label, pattern in SECRET_PATTERNS:
            if pattern.search(content):
                issues.append(f"{label} detected in tracked file: {relative_path}")
        for pattern in PRIVATE_PATH_PATTERNS:
            if pattern.search(content):
                issues.append(f"private local path detected in tracked file: {relative_path}")
                break
    return issues


def run(command: list[str], *, cwd: Path) -> None:
    print(f"+ {shlex.join(command)}", flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def verify_repository(repo_root: Path) -> None:
    run(["uv", "sync", "--locked", "--extra", "dev"], cwd=repo_root)
    run(["uv", "run", "--locked", "ruff", "check", "."], cwd=repo_root)
    run(["uv", "run", "--locked", "ruff", "format", "--check", "."], cwd=repo_root)
    run(["uv", "run", "--locked", "pytest"], cwd=repo_root)
    run(
        [
            "uv",
            "run",
            "--locked",
            "sqlfluff",
            "lint",
            "--dialect",
            "snowflake",
            "--ignore",
            "linting",
            "sql/snowflake",
        ],
        cwd=repo_root,
    )
    run(
        [
            "uv",
            "run",
            "--locked",
            "sqlfluff",
            "lint",
            "--dialect",
            "tsql",
            "--ignore",
            "linting",
            "sql/azure_sql",
        ],
        cwd=repo_root,
    )
    with tempfile.TemporaryDirectory(prefix="sports-pipeline-release-") as temporary:
        run(
            [
                "uv",
                "run",
                "--locked",
                "sports-pipeline",
                "acceptance",
                "--work-dir",
                str(Path(temporary) / "acceptance"),
            ],
            cwd=repo_root,
        )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Check tracked public-release hazards and run canonical repository verification."
        )
    )
    parser.add_argument(
        "--static-only",
        action="store_true",
        help="Run tracked-file release checks without dependency installation or test commands.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    release_files = git_release_files(REPO_ROOT)
    issues = inspect_tracked_files(REPO_ROOT, release_files)
    if issues:
        print("Public-release checks failed:", file=sys.stderr)
        for issue in issues:
            print(f"- {issue}", file=sys.stderr)
        return 1

    print(
        f"Public-release static checks passed for {len(release_files)} release-candidate files "
        f"(maximum file size {MAX_TRACKED_FILE_BYTES} bytes)."
    )
    if not args.static_only:
        verify_repository(REPO_ROOT)
        print("Full public-release verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
