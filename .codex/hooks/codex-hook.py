#!/usr/bin/env python3
"""Codex hook adapter for Flopsy project policy."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path("/Users/rafael/Code/Flopsy")
BACKEND = ROOT / "backend"
API_FLAG_DIR = Path("/tmp/flopsy-api-sync")
API_TS_FILES = {
    "src/lib/apiRequest.ts",
    "src/lib/apiTypes.ts",
    "src/lib/generated/api-types.ts",
    "src/lib/generated/openapi.json",
}
API_TS_PREFIXES = ("src/lib/apiClients/",)
API_PY_FILES = {
    "backend/flopsy/api/schemas.py",
    "backend/flopsy/server.py",  # app/router assembly, not route implementation
    "scripts/export_openapi.py",
}
API_PY_PREFIXES = ("backend/flopsy/api/",)


def load_payload() -> dict:
    try:
        raw = sys.stdin.read()
        return json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return {}


def tool_command(payload: dict) -> str:
    tool_input = payload.get("tool_input") or {}
    return str(tool_input.get("command") or "")


def touched_files(payload: dict) -> list[str]:
    command = tool_command(payload)
    files: list[str] = []
    prefixes = (
        "*** Add File: ",
        "*** Update File: ",
        "*** Delete File: ",
        "*** Move to: ",
    )
    for line in command.splitlines():
        for prefix in prefixes:
            if line.startswith(prefix):
                files.append(line[len(prefix) :].strip())

    tool_input = payload.get("tool_input") or {}
    for key in ("path", "file", "file_path", "filename"):
        value = tool_input.get(key)
        if isinstance(value, str):
            files.append(value)

    seen: set[str] = set()
    unique: list[str] = []
    for file in files:
        clean = file.strip().strip('"').strip("'")
        if clean and clean not in seen:
            seen.add(clean)
            unique.append(clean)
    return unique


def as_abs(path_text: str) -> Path:
    path = Path(path_text)
    return path if path.is_absolute() else ROOT / path


def as_rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def touches_ts_api(rel: str) -> bool:
    return rel in API_TS_FILES or rel.startswith(API_TS_PREFIXES)


def touches_py_api(rel: str) -> bool:
    return rel in API_PY_FILES or (
        rel.startswith(API_PY_PREFIXES)
        and rel.endswith(".py")
        and not rel.endswith("/__init__.py")
    )


def run(cmd: list[str], *, cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def deny(reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


def pre_file_edit(payload: dict) -> None:
    blocked: list[str] = []
    for file in touched_files(payload):
        rel = as_rel(as_abs(file))
        name = Path(rel).name
        parts = set(Path(rel).parts)
        if name in {"package-lock.json", "Cargo.lock"}:
            blocked.append(rel)
        elif ".venv" in parts or "node_modules" in parts:
            blocked.append(rel)
        elif name == ".env" or name.startswith(".env."):
            blocked.append(rel)
        elif "credentials" in name or name.endswith((".pem", ".key")):
            blocked.append(rel)

    if blocked:
        deny(
            "Do not edit generated, vendor, secret, or credential files: "
            + ", ".join(blocked)
        )


def pre_bash(payload: dict) -> None:
    command = tool_command(payload)
    if not re.search(r"\bgit\s+(?:-[^\s]+\s+\S+\s+)*commit\b", command):
        return
    branch = run(
        ["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=ROOT,
        timeout=5,
    )
    if branch.stdout.strip() == "main":
        print(
            json.dumps(
                {
                    "systemMessage": (
                        "You are committing to main. Run the pre-commit-main skill first "
                        "unless it already ran in this session."
                    )
                }
            )
        )


def maybe_tail(text: str, lines: int = 20) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    return "\n".join(stripped.splitlines()[-lines:])


def post_file_edit(payload: dict) -> None:
    messages: list[str] = []
    files = [as_abs(file) for file in touched_files(payload)]
    ran_tsc = False

    for file in files:
        rel = as_rel(file)
        if file.suffix == ".py" and file.exists():
            ruff_check = run(
                [".venv/bin/ruff", "check", "--fix", str(file)], cwd=BACKEND, timeout=30
            )
            ruff_format = run(
                [".venv/bin/ruff", "format", str(file)], cwd=BACKEND, timeout=30
            )
            for label, result in (
                ("ruff check", ruff_check),
                ("ruff format", ruff_format),
            ):
                if result.returncode != 0:
                    messages.append(
                        f"{label} failed for {rel}:\n{maybe_tail(result.stderr or result.stdout)}"
                    )

        if file.suffix in {".ts", ".tsx"} and not ran_tsc:
            ran_tsc = True
            tsc = run(["npx", "tsc", "--noEmit"], cwd=ROOT, timeout=15)
            if tsc.returncode != 0:
                messages.append(
                    "TypeScript check failed:\n"
                    + maybe_tail(tsc.stdout + tsc.stderr, lines=5)
                )

        if "/backend/flopsy/" in file.as_posix() and file.suffix == ".py":
            imported = run(
                [".venv/bin/python", "-c", "from flopsy.server import app"],
                cwd=BACKEND,
                timeout=10,
            )
            if imported.returncode != 0:
                messages.append(
                    "Backend import check failed:\n"
                    + maybe_tail(imported.stdout + imported.stderr)
                )

        related = run(
            [str(ROOT / ".codex/hooks/run-related-tests.sh"), str(file)],
            cwd=ROOT,
            timeout=60,
        )
        related_output = related.stdout + related.stderr
        if related.returncode != 0 or re.search(
            r"\b(FAILED|ERROR|FAIL)\b", related_output
        ):
            messages.append(
                f"Related tests need attention for {rel}:\n{maybe_tail(related_output)}"
            )

        API_FLAG_DIR.mkdir(parents=True, exist_ok=True)
        if touches_ts_api(rel):
            (API_FLAG_DIR / "ts-touched").touch()
        if touches_py_api(rel):
            (API_FLAG_DIR / "py-touched").touch()

    if (API_FLAG_DIR / "ts-touched").exists() and (
        API_FLAG_DIR / "py-touched"
    ).exists():
        (API_FLAG_DIR / "ts-touched").unlink(missing_ok=True)
        (API_FLAG_DIR / "py-touched").unlink(missing_ok=True)
        messages.append(
            "API contract touched on both sides. Check the backend route/schema layer "
            "(`backend/flopsy/api/*_routes.py`, `backend/flopsy/api/schemas.py`, "
            "`backend/flopsy/server.py` for router assembly) against the frontend API layer "
            "(`src/lib/apiTypes.ts`, `src/lib/apiClients/*`, generated OpenAPI files). "
            "Run `npm run check:api` and use the api-contract-checker subagent before continuing."
        )

    if messages:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": "\n\n".join(messages),
                    }
                }
            )
        )


def main() -> None:
    payload = load_payload()
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "pre-file-edit":
        pre_file_edit(payload)
    elif action == "pre-bash":
        pre_bash(payload)
    elif action == "post-file-edit":
        post_file_edit(payload)


if __name__ == "__main__":
    main()
