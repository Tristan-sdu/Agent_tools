"""Dispatch non-interactive tasks to the local OpenAI Codex CLI.

Wraps `codex exec` (`run`, `review`, `resume`) so Antigravity agents can pass
UTF-8 prompts reliably on Windows PowerShell 5.1 without quoting or encoding
issues, and read back structured JSON results.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


MAX_LAST_MESSAGE_CHARS = 6000
MAX_STDERR_TAIL_CHARS = 1500


def configure_utf8_stdio() -> None:
    """Ensure stdout/stderr emit UTF-8 on Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def find_codex_binary() -> str | None:
    """Locate the Codex CLI executable on Windows or POSIX."""
    for candidate in ("codex.cmd", "codex.exe", "codex"):
        resolved = shutil.which(candidate)
        if resolved:
            return resolved

    appdata = os.environ.get("APPDATA")
    if appdata:
        for name in ("codex.cmd", "codex.exe", "codex"):
            npm_candidate = Path(appdata) / "npm" / name
            if npm_candidate.is_file():
                return str(npm_candidate)
    return None


def load_prompt(prompt: str | None, prompt_file: str | None) -> str | None:
    """Load prompt text from inline string or UTF-8 file."""
    if prompt_file:
        return Path(prompt_file).read_text(encoding="utf-8")
    return prompt


def resolve_out_file(out_path: str | None) -> tuple[Path, bool]:
    """Return output file path and whether it was auto-created in temp dir."""
    if out_path:
        path = Path(out_path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path, False

    fd, temp_name = tempfile.mkstemp(prefix="codex_worker_", suffix=".txt")
    os.close(fd)
    return Path(temp_name), True


def parse_jsonl_events(stdout_text: str) -> tuple[str | None, str | None]:
    """Extract thread/session ID and fallback agent message from Codex JSONL."""
    thread_id: str | None = None
    fallback_message: str | None = None

    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue

        for key in ("thread_id", "session_id"):
            val = event.get(key)
            if isinstance(val, str) and val and not thread_id:
                thread_id = val

        # Capture text from item.completed / message-like events as a fallback.
        item = event.get("item")
        if isinstance(item, dict):
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                fallback_message = item["text"]
        if isinstance(event.get("last_message"), str) and event["last_message"]:
            fallback_message = event["last_message"]

    return thread_id, fallback_message


def build_command(args: argparse.Namespace, codex_bin: str, abs_cwd: str, out_file: Path, has_prompt: bool) -> list[str]:
    """Build the codex CLI argument list for run, review, or resume."""
    cmd: list[str] = [codex_bin, "exec"]

    if args.mode == "run":
        cmd.extend(["-C", abs_cwd, "-s", args.sandbox])
        if args.approve_for_me:
            cmd.append("--approve-for-me")
        if args.worktree:
            cmd.append("--worktree")
        if args.ephemeral:
            cmd.append("--ephemeral")
        if args.model:
            cmd.extend(["-m", args.model])
        if args.skip_git_repo_check:
            cmd.append("--skip-git-repo-check")
        cmd.extend(["--json", "-o", str(out_file), "-"])
        return cmd

    if args.mode == "review":
        cmd.append("review")
        if args.uncommitted:
            cmd.append("--uncommitted")
        if args.base:
            cmd.extend(["--base", args.base])
        if args.commit:
            cmd.extend(["--commit", args.commit])
        if args.ephemeral:
            cmd.append("--ephemeral")
        if args.model:
            cmd.extend(["-m", args.model])
        if args.skip_git_repo_check:
            cmd.append("--skip-git-repo-check")
        cmd.extend(["--json", "-o", str(out_file)])
        if has_prompt:
            cmd.append("-")
        return cmd

    # args.mode == "resume"
    cmd.append("resume")
    if args.session_id:
        cmd.append(args.session_id)
    else:
        cmd.append("--last")
    if args.model:
        cmd.extend(["-m", args.model])
    if args.skip_git_repo_check:
        cmd.append("--skip-git-repo-check")
    cmd.extend(["--json", "-o", str(out_file), "-"])
    return cmd


def truncate_text(text: str, limit: int) -> tuple[str, bool]:
    """Truncate text to at most `limit` characters."""
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def make_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(description="Dispatch tasks to local Codex CLI.")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    def add_common_options(sub: argparse.ArgumentParser, require_prompt: bool) -> None:
        sub.add_argument("--cwd", default=".", help="Working directory for Codex.")
        prompt_group = sub.add_mutually_exclusive_group(required=require_prompt)
        prompt_group.add_argument("--prompt", help="Inline prompt string.")
        prompt_group.add_argument("--prompt-file", help="Path to UTF-8 prompt file.")
        sub.add_argument("--model", help="Override Codex model (-m).")
        sub.add_argument("--skip-git-repo-check", action="store_true", help="Allow non-Git dirs.")
        sub.add_argument("--out", help="Path for Codex -o last message output.")
        sub.add_argument("--timeout", type=int, default=600, help="Subprocess timeout in seconds.")
        sub.add_argument("--dry-run", action="store_true", help="Print command without executing.")

    run_p = subparsers.add_parser("run", help="Run a non-interactive codex exec task.")
    add_common_options(run_p, require_prompt=True)
    run_p.add_argument(
        "--sandbox",
        choices=("read-only", "workspace-write", "danger-full-access"),
        default="workspace-write",
        help="Codex sandbox mode (-s).",
    )
    run_p.add_argument("--approve-for-me", action="store_true", help="Pass --approve-for-me.")
    run_p.add_argument("--worktree", action="store_true", help="Pass --worktree.")
    run_p.add_argument("--ephemeral", action="store_true", help="Pass --ephemeral.")

    rev_p = subparsers.add_parser("review", help="Run codex exec review.")
    add_common_options(rev_p, require_prompt=False)
    rev_p.add_argument("--uncommitted", action="store_true", help="Review uncommitted changes.")
    rev_p.add_argument("--base", help="Review against base branch.")
    rev_p.add_argument("--commit", help="Review a specific commit SHA.")
    rev_p.add_argument("--ephemeral", action="store_true", help="Pass --ephemeral.")

    res_p = subparsers.add_parser("resume", help="Resume a previous codex exec session.")
    add_common_options(res_p, require_prompt=True)
    res_p.add_argument("--session-id", help="Session/thread ID to resume; defaults to --last.")

    return parser


def emit_json(payload: dict[str, Any], exit_code: int) -> int:
    """Print single JSON object to stdout and return exit_code."""
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return exit_code


def main() -> int:
    configure_utf8_stdio()
    parser = make_parser()
    args = parser.parse_args()

    abs_cwd = str(Path(args.cwd).resolve())
    if not Path(abs_cwd).is_dir():
        return emit_json(
            {"ok": False, "exit_code": 2, "mode": args.mode, "cwd": abs_cwd, "error": f"cwd not found: {abs_cwd}"},
            2,
        )

    codex_bin = find_codex_binary()
    if not codex_bin:
        return emit_json(
            {"ok": False, "exit_code": 127, "mode": args.mode, "cwd": abs_cwd, "error": "codex CLI not found in PATH"},
            127,
        )

    prompt_text = load_prompt(args.prompt, args.prompt_file)
    has_prompt = prompt_text is not None and prompt_text != ""

    if args.dry_run:
        preview_out = Path(args.out).resolve() if args.out else Path(tempfile.gettempdir()) / "codex_worker_dry_run.txt"
        cmd = build_command(args, codex_bin, abs_cwd, preview_out, has_prompt)
        return emit_json(
            {
                "ok": True,
                "dry_run": True,
                "mode": args.mode,
                "codex_bin": codex_bin,
                "cwd": abs_cwd,
                "cmd": cmd,
                "prompt_chars": len(prompt_text) if prompt_text else 0,
            },
            0,
        )

    out_file, _ = resolve_out_file(args.out)
    if out_file.exists():
        out_file.write_text("", encoding="utf-8")
    cmd = build_command(args, codex_bin, abs_cwd, out_file, has_prompt)

    stdin_bytes = prompt_text.encode("utf-8") if has_prompt else None
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_bytes,
            cwd=abs_cwd,
            capture_output=True,
            timeout=args.timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stderr_text = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
        return emit_json(
            {
                "ok": False,
                "exit_code": 124,
                "mode": args.mode,
                "cwd": abs_cwd,
                "out_file": str(out_file),
                "error": "timeout",
                "stderr_tail": stderr_text[-MAX_STDERR_TAIL_CHARS:],
            },
            124,
        )

    stdout_text = proc.stdout.decode("utf-8", errors="replace")
    stderr_text = proc.stderr.decode("utf-8", errors="replace").strip()
    thread_id, fallback_msg = parse_jsonl_events(stdout_text)

    file_msg = ""
    if out_file.is_file():
        file_msg = out_file.read_text(encoding="utf-8", errors="replace").strip()

    raw_message = file_msg or (fallback_msg or "").strip()
    last_message, truncated = truncate_text(raw_message, MAX_LAST_MESSAGE_CHARS)

    payload: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "mode": args.mode,
        "cwd": abs_cwd,
        "thread_id": thread_id,
        "out_file": str(out_file),
        "last_message": last_message,
        "last_message_truncated": truncated,
        "stderr_tail": stderr_text[-MAX_STDERR_TAIL_CHARS:],
    }
    return emit_json(payload, proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
