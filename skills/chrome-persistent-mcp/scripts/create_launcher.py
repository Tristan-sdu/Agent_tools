#!/usr/bin/env python3
"""Create a persistent Chrome CDP launcher across Windows, macOS, and Linux."""

from __future__ import annotations

import argparse
import html
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from common import (
    DEFAULT_LAUNCHER_NAME,
    DEFAULT_PORT,
    configure_utf8_stdio,
    current_os_key,
    default_profile_dir,
    detect_chrome_binary,
    emit_output,
    format_cli_command,
    normalize_path,
    sanitize_launcher_name,
    slugify_name,
    validate_port,
)

OS_FORMATS = {
    "windows": ("lnk", "ps1"),
    "darwin": ("app", "command"),
    "linux": ("desktop", "sh"),
}


def default_output_dir(target_os: str, fmt: str) -> Path:
    """Return standard launcher destination directory for the target OS and format."""
    if target_os == "windows":
        if fmt == "lnk":
            appdata = os.environ.get("APPDATA")
            base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
            return base / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return Path.home() / ".chrome-mcp-launchers"
    if target_os == "darwin":
        return Path.home() / "Applications"
    if fmt == "desktop":
        xdg_data = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")
        return base / "applications"
    return Path.home() / ".local" / "bin"


def resolve_powershell_bin() -> str | None:
    """Find a PowerShell binary on Windows."""
    for candidate in ("powershell.exe", "powershell", "pwsh.exe", "pwsh"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def desktop_escape_arg(value: str) -> str:
    """Escape an argument for Desktop Entry Exec= double-quoted strings."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
    return f'"{escaped}"'


def render_posix_script(chrome_path: str, port: int, profile_dir: Path) -> str:
    """Render bash launcher script for macOS .app/.command or Linux .sh."""
    cmd = format_cli_command(chrome_path, port, profile_dir, target_os="linux")
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"mkdir -p {shlex.quote(str(profile_dir))}\n"
        f'exec {cmd} "$@"\n'
    )


def render_macos_plist(name: str, slug: str) -> str:
    """Render Info.plist XML for macOS .app launcher bundle."""
    safe_name = html.escape(name)
    safe_exec = html.escape(slug)
    bundle_id = html.escape(f"local.agent-tools.{slug}")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "  <key>CFBundleDevelopmentRegion</key>\n"
        "  <string>en</string>\n"
        "  <key>CFBundleExecutable</key>\n"
        f"  <string>{safe_exec}</string>\n"
        "  <key>CFBundleIdentifier</key>\n"
        f"  <string>{bundle_id}</string>\n"
        "  <key>CFBundleName</key>\n"
        f"  <string>{safe_name}</string>\n"
        "  <key>CFBundlePackageType</key>\n"
        "  <string>APPL</string>\n"
        "  <key>CFBundleShortVersionString</key>\n"
        "  <string>1.0</string>\n"
        "</dict>\n"
        "</plist>\n"
    )


def render_linux_desktop(name: str, chrome_path: str, port: int, profile_dir: Path) -> str:
    """Render XDG .desktop entry."""
    exec_parts = [
        desktop_escape_arg(chrome_path),
        f"--remote-debugging-port={port}",
        desktop_escape_arg(f"--user-data-dir={profile_dir}"),
        "%U",
    ]
    return (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        f"Name={name}\n"
        f"Comment=Launch Chrome with persistent profile and CDP debugging on port {port}\n"
        f"Exec={' '.join(exec_parts)}\n"
        "Icon=google-chrome\n"
        "Terminal=false\n"
        "Categories=Network;WebBrowser;\n"
    )


def render_windows_ps1_script(chrome_path: str, port: int, profile_dir: Path) -> str:
    """Render standalone PowerShell 5.1 launcher script."""
    escaped_chrome = chrome_path.replace("'", "''")
    escaped_profile = str(profile_dir).replace("'", "''")
    return (
        "$ErrorActionPreference = 'Stop'\n"
        f"$ProfileDir = '{escaped_profile}'\n"
        "if (-not (Test-Path -LiteralPath $ProfileDir)) {\n"
        "    New-Item -ItemType Directory -Path $ProfileDir -Force | Out-Null\n"
        "}\n"
        f"Start-Process -FilePath '{escaped_chrome}' -ArgumentList @(\n"
        f"    '--remote-debugging-port={port}',\n"
        "    \"--user-data-dir=`\"$ProfileDir`\"\"\n"
        ") -Wait\n"
    )


def run_windows_lnk_delegate(
    *,
    name: str,
    port: int,
    profile_dir: Path,
    chrome_path: str,
    output_dir: Path,
    dry_run: bool,
) -> dict[str, Any]:
    """Invoke sibling create_launcher.ps1 to create or preview a Windows .lnk shortcut."""
    ps1_script = Path(__file__).resolve().with_name("create_launcher.ps1")
    if not ps1_script.is_file():
        raise RuntimeError(f"Missing sibling PowerShell script: {ps1_script}")

    ps_bin = resolve_powershell_bin()
    if not ps_bin:
        raise RuntimeError("No powershell.exe / pwsh binary found on PATH.")

    cmd = [
        ps_bin,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(ps1_script),
        "-Name",
        name,
        "-Port",
        str(port),
        "-ProfileDir",
        str(profile_dir),
        "-ChromePath",
        chrome_path,
        "-OutputDir",
        str(output_dir),
        "-Json",
    ]
    if dry_run:
        cmd.append("-DryRun")

    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"create_launcher.ps1 exited {proc.returncode}: {stderr or stdout or exc}"
        ) from exc

    if proc.returncode != 0 or not data.get("ok"):
        raise RuntimeError(data.get("error") or stderr or f"create_launcher.ps1 failed with exit {proc.returncode}")
    return data


def create_non_lnk_launcher(
    *,
    target_os: str,
    fmt: str,
    name: str,
    port: int,
    profile_dir: Path,
    chrome_path: str,
    output_dir: Path,
    dry_run: bool,
) -> dict[str, Any]:
    """Create or preview macOS (.app / .command), Linux (.desktop / .sh), or Windows (.ps1) launcher."""
    slug = slugify_name(name)
    files_to_write: list[tuple[Path, str, bool]] = []

    if fmt == "app":
        bundle_dir = output_dir / f"{name}.app"
        launcher_path = bundle_dir
        plist_path = bundle_dir / "Contents" / "Info.plist"
        exec_path = bundle_dir / "Contents" / "MacOS" / slug
        files_to_write.append((plist_path, render_macos_plist(name, slug), False))
        files_to_write.append((exec_path, render_posix_script(chrome_path, port, profile_dir), True))
    elif fmt == "command":
        launcher_path = output_dir / f"{name}.command"
        files_to_write.append((launcher_path, render_posix_script(chrome_path, port, profile_dir), True))
    elif fmt == "desktop":
        launcher_path = output_dir / f"{slug}.desktop"
        files_to_write.append((launcher_path, render_linux_desktop(name, chrome_path, port, profile_dir), True))
    elif fmt == "sh":
        launcher_path = output_dir / f"{slug}.sh"
        files_to_write.append((launcher_path, render_posix_script(chrome_path, port, profile_dir), True))
    elif fmt == "ps1":
        launcher_path = output_dir / f"{slug}.ps1"
        files_to_write.append((launcher_path, render_windows_ps1_script(chrome_path, port, profile_dir), False))
    else:
        raise ValueError(f"Unsupported launcher format: {fmt!r}")

    existed = launcher_path.exists()
    if not dry_run:
        profile_dir.mkdir(parents=True, exist_ok=True)
        for file_path, content, executable in files_to_write:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding="utf-8", newline="\n")
            if executable and current_os_key() != "windows":
                os.chmod(file_path, 0o755)

    action = "dry-run" if dry_run else ("updated" if existed else "created")
    note = (
        "On macOS, launch via Spotlight or Dock; avoid pinning a non-bundle process directly."
        if target_os == "darwin"
        else (
            "If your desktop environment requires explicit trust, run chmod +x or allow launching the .desktop file."
            if target_os == "linux"
            else "Standalone PowerShell launcher uses Start-Process -Wait so the process tree stays alive while open."
        )
    )
    return {
        "ok": True,
        "dry_run": dry_run,
        "action": action,
        "target_os": target_os,
        "name": name,
        "format": fmt,
        "launcher_path": str(launcher_path),
        "chrome_path": chrome_path,
        "profile_dir": str(profile_dir),
        "port": port,
        "files": [
            {"path": str(p), "executable": exe, "preview": content if dry_run else None}
            for p, content, exe in files_to_write
        ],
        "note": note,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create an OS-appropriate launcher for Chrome with persistent profile & CDP debugging.",
    )
    parser.add_argument("--name", default=DEFAULT_LAUNCHER_NAME, help="Launcher name (default: 'Chrome (AI)')")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="CDP remote debugging port (default: 9222)")
    parser.add_argument(
        "--profile-dir",
        default=str(default_profile_dir()),
        help="Non-default Chrome user data dir (default: ~/.chrome-mcp-profile)",
    )
    parser.add_argument("--chrome-path", default=None, help="Explicit path to Chrome executable (auto-detected if omitted)")
    parser.add_argument("--output-dir", default=None, help="Override launcher output directory")
    parser.add_argument(
        "--format",
        choices=("auto", "lnk", "ps1", "app", "command", "desktop", "sh"),
        default="auto",
        help="Launcher format (default: auto -> lnk on Windows, app on macOS, desktop on Linux)",
    )
    parser.add_argument(
        "--os",
        choices=("auto", "windows", "darwin", "linux"),
        default="auto",
        help="Target OS (default: auto-detect current OS)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview launcher paths and content without writing files")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)

    host_os = current_os_key()
    target_os = host_os if args.os == "auto" else args.os

    try:
        name = sanitize_launcher_name(args.name)
        port = validate_port(args.port)
        profile_dir = normalize_path(args.profile_dir)
        fmt = OS_FORMATS[target_os][0] if args.format == "auto" else args.format
        if fmt not in OS_FORMATS[target_os]:
            allowed = ", ".join(OS_FORMATS[target_os])
            raise ValueError(f"Format {fmt!r} is not supported for target OS {target_os!r}. Choose one of: {allowed}.")
        if fmt == "lnk" and host_os != "windows":
            raise ValueError("Creating a Windows .lnk shortcut requires running on Windows; use --format ps1 instead.")

        detected = detect_chrome_binary(explicit_path=args.chrome_path, target_os=target_os)
        if detected is None:
            raise ValueError("Google Chrome executable not found. Pass --chrome-path explicitly.")
        if not args.dry_run and target_os == host_os and not detected.is_file():
            raise ValueError(f"Chrome executable not found at: {detected}")

        out_dir = normalize_path(args.output_dir) if args.output_dir else default_output_dir(target_os, fmt)
    except ValueError as exc:
        emit_output({"ok": False, "error": str(exc)}, [f"Error: {exc}"], as_json=args.json)
        return 1

    try:
        if fmt == "lnk":
            payload = run_windows_lnk_delegate(
                name=name,
                port=port,
                profile_dir=profile_dir,
                chrome_path=str(detected),
                output_dir=out_dir,
                dry_run=args.dry_run,
            )
            payload["target_os"] = target_os
        else:
            payload = create_non_lnk_launcher(
                target_os=target_os,
                fmt=fmt,
                name=name,
                port=port,
                profile_dir=profile_dir,
                chrome_path=str(detected),
                output_dir=out_dir,
                dry_run=args.dry_run,
            )
    except RuntimeError as exc:
        emit_output({"ok": False, "error": str(exc)}, [f"Error: {exc}"], as_json=args.json)
        return 1

    cli_cmd = format_cli_command(detected, port, profile_dir, target_os=target_os)
    payload["cli_command"] = cli_cmd

    lines = [
        f"[{payload['action']}] {payload['launcher_path']}",
        f"OS / Format: {target_os} / {fmt}",
        f"Chrome:      {detected}",
        f"Profile dir: {profile_dir}",
        f"Port:        {port}",
        f"CLI cmd:     {cli_cmd}",
    ]
    note = payload.get("taskbar_note") or payload.get("note")
    if note:
        lines.append(f"Note:        {note}")

    emit_output(payload, lines, as_json=args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
