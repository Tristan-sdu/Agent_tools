#!/usr/bin/env python3
"""Shared helpers for chrome-persistent-mcp scripts (Python 3 stdlib only)."""

from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9222
DEFAULT_LAUNCHER_NAME = "Chrome (AI)"
DEFAULT_PROFILE_DIRNAME = ".chrome-mcp-profile"

INVALID_WIN_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
KNOWN_LAUNCHER_SUFFIXES = (".lnk", ".app", ".desktop", ".command", ".sh", ".ps1")


def configure_utf8_stdio() -> None:
    """Ensure stdout/stderr emit UTF-8 cleanly on Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def current_os_key() -> str:
    """Return normalized OS key: 'windows', 'darwin', or 'linux'."""
    name = platform.system().lower()
    if name.startswith("win"):
        return "windows"
    if name == "darwin":
        return "darwin"
    return "linux"


def default_profile_dir() -> Path:
    """Return the default non-default Chrome persistent profile directory."""
    return Path.home() / DEFAULT_PROFILE_DIRNAME


def default_mcp_config_path() -> Path:
    """Return the default Antigravity / Gemini MCP config file path."""
    return Path.home() / ".gemini" / "config" / "mcp_config.json"


def normalize_path(raw: str | Path) -> Path:
    """Expand env vars and user home, returning a resolved Path without trailing slash."""
    expanded = os.path.expandvars(str(raw).strip())
    return Path(expanded).expanduser().resolve(strict=False)


def validate_port(port: int) -> int:
    """Validate TCP port is in [1, 65535]."""
    if not isinstance(port, int) or isinstance(port, bool) or not (1 <= port <= 65535):
        raise ValueError(f"Invalid port: {port!r}. Expected an integer between 1 and 65535.")
    return port


def validate_host(host: str) -> str:
    """Validate host string contains no scheme, path, or whitespace."""
    cleaned = (host or "").strip()
    if not cleaned:
        raise ValueError("Host must not be empty.")
    if "://" in cleaned or "/" in cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError(f"Invalid host: {host!r}. Pass a hostname or IP such as 127.0.0.1.")
    return cleaned


def sanitize_launcher_name(name: str) -> str:
    """Validate and normalize a launcher display name without file extension."""
    cleaned = (name or "").strip()
    lower = cleaned.lower()
    for suffix in KNOWN_LAUNCHER_SUFFIXES:
        if lower.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            break
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Launcher name must not be empty.")
    if INVALID_WIN_NAME_RE.search(cleaned):
        raise ValueError(
            f"Invalid launcher name {name!r}: cannot contain path separators, quotes, or <>:|?*"
        )
    return cleaned


def slugify_name(name: str) -> str:
    """Convert a display name such as 'Chrome (AI)' into a safe ASCII filename slug."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.lower()).strip("-")
    return slug or "chrome-ai"


def detect_chrome_binary(explicit_path: str | None = None, target_os: str | None = None) -> Path | None:
    """Locate Chrome binary from explicit path or standard OS install locations."""
    if explicit_path:
        return normalize_path(explicit_path)

    os_key = (target_os or current_os_key()).lower()
    candidates: list[Path] = []

    if os_key == "windows":
        for env_var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_var)
            if base:
                candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
        for cmd in ("chrome.exe", "chrome"):
            found = shutil.which(cmd)
            if found:
                candidates.append(Path(found))
    elif os_key == "darwin":
        candidates.extend([
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path.home() / "Applications" / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome",
        ])
        found = shutil.which("google-chrome")
        if found:
            candidates.append(Path(found))
    else:
        for cmd in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
            found = shutil.which(cmd)
            if found:
                candidates.append(Path(found))
        candidates.extend([
            Path("/usr/bin/google-chrome"),
            Path("/usr/bin/google-chrome-stable"),
            Path("/usr/bin/chromium"),
            Path("/usr/bin/chromium-browser"),
        ])

    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            return candidate
    return None


def build_chrome_launch_args(port: int, profile_dir: Path) -> list[str]:
    """Build Chrome CLI flags for persistent profile + remote debugging port."""
    validate_port(port)
    return [
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
    ]


def format_cli_command(chrome_path: str | Path, port: int, profile_dir: Path, target_os: str | None = None) -> str:
    """Format a copy-pasteable shell command for launching Chrome."""
    os_key = (target_os or current_os_key()).lower()
    args = build_chrome_launch_args(port, profile_dir)
    if os_key == "windows":
        return f'& "{chrome_path}" {args[0]} "--user-data-dir={profile_dir}"'
    parts = [shlex.quote(str(chrome_path)), *[shlex.quote(a) for a in args]]
    return " ".join(parts)


def emit_output(payload: dict[str, Any], text_lines: list[str], as_json: bool) -> None:
    """Write either JSON payload or human-readable lines to stdout."""
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("\n".join(text_lines))
