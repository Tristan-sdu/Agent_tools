#!/usr/bin/env python3
"""Check whether a local Chrome CDP remote debugging endpoint is reachable."""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from typing import Any

from common import DEFAULT_HOST, DEFAULT_PORT, configure_utf8_stdio, emit_output, validate_host, validate_port


def fetch_json(url: str, timeout: float) -> Any:
    """Fetch JSON over HTTP while explicitly bypassing system/env proxies for localhost."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with opener.open(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    return json.loads(body)


def probe_cdp(host: str, port: int, timeout: float, list_targets: bool = False) -> dict[str, Any]:
    """Probe /json/version (and optionally /json/list) on the CDP endpoint."""
    base_url = f"http://{host}:{port}"
    version_url = f"{base_url}/json/version"

    try:
        version_data = fetch_json(version_url, timeout=timeout)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "endpoint": base_url,
            "version_url": version_url,
            "error": str(exc),
            "hints": [
                "Verify Chrome was launched via the dedicated launcher with --remote-debugging-port and a non-default --user-data-dir.",
                "If another Chrome window using the same profile directory was already open without remote debugging, close all windows of that profile first and relaunch via the launcher.",
                "On Chrome 136+, --remote-debugging-port is ignored for the default User Data directory even if --profile-directory is set.",
                "On Windows, pinning a running Chrome taskbar icon drops CLI flags; pin the Start Menu shortcut instead.",
            ],
        }

    if not isinstance(version_data, dict):
        return {
            "ok": False,
            "endpoint": base_url,
            "version_url": version_url,
            "error": f"Unexpected JSON type from /json/version: {type(version_data).__name__}",
        }

    result: dict[str, Any] = {
        "ok": True,
        "endpoint": base_url,
        "version_url": version_url,
        "browser": version_data.get("Browser"),
        "protocol_version": version_data.get("Protocol-Version"),
        "user_agent": version_data.get("User-Agent"),
        "web_socket_debugger_url": version_data.get("webSocketDebuggerUrl"),
    }

    if list_targets:
        list_url = f"{base_url}/json/list"
        try:
            targets_raw = fetch_json(list_url, timeout=timeout)
            if isinstance(targets_raw, list):
                pages = [
                    {
                        "id": item.get("id"),
                        "title": item.get("title"),
                        "url": item.get("url"),
                    }
                    for item in targets_raw
                    if isinstance(item, dict) and item.get("type") == "page"
                ]
                result["page_count"] = len(pages)
                result["pages"] = pages
        except Exception as exc:
            result["list_targets_error"] = str(exc)

    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe Chrome CDP /json/version endpoint.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="CDP host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="CDP port (default: 9222)")
    parser.add_argument("--timeout", type=float, default=3.0, help="Request timeout in seconds (default: 3.0)")
    parser.add_argument("--list-targets", action="store_true", help="Also query /json/list for open page tabs")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)

    try:
        host = validate_host(args.host)
        port = validate_port(args.port)
        if args.timeout <= 0:
            raise ValueError(f"Timeout must be positive, got {args.timeout!r}.")
    except ValueError as exc:
        emit_output({"ok": False, "error": str(exc)}, [f"Error: {exc}"], as_json=args.json)
        return 1

    payload = probe_cdp(host=host, port=port, timeout=args.timeout, list_targets=args.list_targets)
    if payload["ok"]:
        lines = [
            f"[OK] CDP endpoint reachable at {payload['endpoint']}",
            f"Browser:          {payload.get('browser')}",
            f"Protocol-Version: {payload.get('protocol_version')}",
            f"WebSocket URL:    {payload.get('web_socket_debugger_url')}",
        ]
        if args.list_targets and "pages" in payload:
            lines.append(f"Open pages:       {payload['page_count']}")
            for idx, page in enumerate(payload["pages"][:10], start=1):
                lines.append(f"  {idx}. {page.get('title') or '(untitled)'} -> {page.get('url')}")
        emit_output(payload, lines, as_json=args.json)
        return 0

    lines = [
        f"[FAIL] Cannot reach CDP endpoint at {payload['version_url']}",
        f"Error: {payload['error']}",
    ]
    hints = payload.get("hints") or []
    if hints:
        lines.append("Troubleshooting:")
        for hint in hints:
            lines.append(f"  - {hint}")
    emit_output(payload, lines, as_json=args.json)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
