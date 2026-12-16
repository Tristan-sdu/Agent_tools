#!/usr/bin/env python3
"""Safely update mcp_config.json to configure chrome-devtools-mcp cleanly.

Supports:
  - browserUrl mode (recommended): --browserUrl=http://127.0.0.1:<port>
  - userDataDir mode (alternative): --userDataDir=<profile_dir>
Preserves all other MCP servers, server fields, and unrelated chrome-devtools flags.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from common import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    configure_utf8_stdio,
    current_os_key,
    default_mcp_config_path,
    default_profile_dir,
    emit_output,
    normalize_path,
    validate_host,
    validate_port,
)

BOOLEAN_CONNECTION_FLAGS = frozenset({"--autoconnect", "--auto-connect"})
VALUE_CONNECTION_FLAGS = frozenset({"--browserurl", "--browser-url", "--userdatadir", "--user-data-dir"})


def default_npx_command(target_os: str | None = None) -> str:
    """Return platform-default npx executable name."""
    os_key = (target_os or current_os_key()).lower()
    return "npx.cmd" if os_key == "windows" else "npx"


def load_mcp_config(config_path: Path) -> tuple[dict[str, Any], bool]:
    """Load existing JSON config if present, otherwise return empty dict."""
    if not config_path.exists():
        return {}, False

    raw = config_path.read_text(encoding="utf-8-sig")
    if not raw.strip():
        return {}, True

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {config_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"Top-level JSON in {config_path} must be an object, got {type(data).__name__}.")
    return data, True


def clean_existing_args(existing_args: list[Any]) -> list[str]:
    """Strip conflicting connection/profile args while preserving all other flags."""
    cleaned: list[str] = []
    i = 0
    total = len(existing_args)
    while i < total:
        token = str(existing_args[i])
        lower = token.lower()
        flag_name = lower.split("=", 1)[0]

        if flag_name in BOOLEAN_CONNECTION_FLAGS:
            i += 1
            continue

        if flag_name in VALUE_CONNECTION_FLAGS:
            if "=" not in token and i + 1 < total and not str(existing_args[i + 1]).startswith("-"):
                i += 2
            else:
                i += 1
            continue

        cleaned.append(token)
        i += 1
    return cleaned


def build_target_args(
    existing_args: list[Any] | None,
    mode: str,
    host: str,
    port: int,
    profile_dir: Path,
) -> list[str]:
    """Construct updated chrome-devtools-mcp argument list."""
    kept = clean_existing_args(existing_args or [])
    has_package = any("chrome-devtools-mcp" in item for item in kept)
    if not has_package:
        kept = ["-y", "chrome-devtools-mcp@latest", *kept]

    if mode == "browserUrl":
        target_flag = f"--browserUrl=http://{host}:{port}"
    elif mode == "userDataDir":
        target_flag = f"--userDataDir={profile_dir}"
    else:
        raise ValueError(f"Unsupported mode: {mode!r}")

    return [*kept, target_flag]


def compute_updated_config(
    original_config: dict[str, Any],
    *,
    server_name: str,
    mode: str,
    host: str,
    port: int,
    profile_dir: Path,
    command_override: str | None = None,
) -> tuple[dict[str, Any], list[Any] | None, list[str]]:
    """Return (updated_config, previous_args, new_args) without mutating input."""
    updated = copy.deepcopy(original_config)

    mcp_servers = updated.get("mcpServers")
    if mcp_servers is None:
        mcp_servers = {}
        updated["mcpServers"] = mcp_servers
    elif not isinstance(mcp_servers, dict):
        raise ValueError(f"'mcpServers' must be a JSON object, got {type(mcp_servers).__name__}.")

    existing_server = mcp_servers.get(server_name)
    if existing_server is None:
        server_obj: dict[str, Any] = {}
        previous_args: list[Any] | None = None
    elif isinstance(existing_server, dict):
        server_obj = copy.deepcopy(existing_server)
        raw_args = server_obj.get("args")
        if raw_args is not None and not isinstance(raw_args, list):
            raise ValueError(
                f"'mcpServers.{server_name}.args' must be a JSON array, got {type(raw_args).__name__}."
            )
        previous_args = copy.deepcopy(raw_args) if raw_args is not None else None
    else:
        raise ValueError(
            f"'mcpServers.{server_name}' must be a JSON object, got {type(existing_server).__name__}."
        )

    if command_override:
        server_obj["command"] = command_override
    elif not server_obj.get("command"):
        server_obj["command"] = default_npx_command()

    new_args = build_target_args(previous_args, mode=mode, host=host, port=port, profile_dir=profile_dir)
    server_obj["args"] = new_args
    mcp_servers[server_name] = server_obj
    return updated, previous_args, new_args


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Write formatted JSON atomically using UTF-8 without BOM."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(rendered)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Safely update chrome-devtools args in mcp_config.json while preserving other servers.",
    )
    parser.add_argument(
        "--config",
        default=str(default_mcp_config_path()),
        help="Path to mcp_config.json (default: ~/.gemini/config/mcp_config.json)",
    )
    parser.add_argument(
        "--mode",
        choices=("browserUrl", "userDataDir"),
        default="browserUrl",
        help="Connection mode: browserUrl (recommended shared persistent) or userDataDir (managed)",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="CDP host for browserUrl mode (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="CDP port for browserUrl mode (default: 9222)")
    parser.add_argument(
        "--profile-dir",
        default=str(default_profile_dir()),
        help="Chrome profile directory for userDataDir mode (default: ~/.chrome-mcp-profile)",
    )
    parser.add_argument(
        "--server-name",
        default="chrome-devtools",
        help="MCP server key under mcpServers (default: chrome-devtools)",
    )
    parser.add_argument(
        "--command",
        default=None,
        help="Override command (default: preserve existing, or npx.cmd on Windows / npx on POSIX)",
    )
    parser.add_argument("--backup", action="store_true", help="Create <config>.bak before modifying existing file")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing any files")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)

    try:
        host = validate_host(args.host)
        port = validate_port(args.port)
        config_path = normalize_path(args.config)
        profile_dir = normalize_path(args.profile_dir)
        original_config, existed = load_mcp_config(config_path)
        updated_config, previous_args, new_args = compute_updated_config(
            original_config,
            server_name=args.server_name,
            mode=args.mode,
            host=host,
            port=port,
            profile_dir=profile_dir,
            command_override=args.command,
        )
    except ValueError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    changed = (not existed) or (updated_config != original_config)
    backup_path: str | None = None

    if not args.dry_run and changed:
        if args.backup and existed:
            bak = config_path.with_name(config_path.name + ".bak")
            bak.write_text(config_path.read_text(encoding="utf-8-sig"), encoding="utf-8", newline="\n")
            backup_path = str(bak)
        atomic_write_json(config_path, updated_config)

    payload: dict[str, Any] = {
        "ok": True,
        "dry_run": args.dry_run,
        "changed": changed,
        "existed": existed,
        "config_path": str(config_path),
        "backup_path": backup_path,
        "server_name": args.server_name,
        "mode": args.mode,
        "previous_args": previous_args,
        "new_args": new_args,
        "config": updated_config,
    }

    action = "Would write" if args.dry_run else ("Updated" if changed else "Already up to date")
    lines = [
        f"[{action}] {config_path}",
        f"Server:        {args.server_name}",
        f"Mode:          {args.mode}",
        f"Changed:       {changed}",
        f"Previous args: {json.dumps(previous_args, ensure_ascii=False)}",
        f"New args:      {json.dumps(new_args, ensure_ascii=False)}",
    ]
    if backup_path:
        lines.append(f"Backup:        {backup_path}")
    lines.append("")
    lines.append("Resulting JSON:")
    lines.append(json.dumps(updated_config, ensure_ascii=False, indent=2))
    if changed:
        lines.append("")
        lines.append("Reminder: Reconnect/restart the chrome-devtools MCP server in your client for changes to take effect.")

    emit_output(payload, lines, as_json=args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
