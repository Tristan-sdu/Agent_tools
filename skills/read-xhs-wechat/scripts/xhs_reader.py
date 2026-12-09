#!/usr/bin/env python3
"""Self-contained Xiaohongshu (小红书) note metadata & text reader.

Uses only the Python 3 standard library to safely resolve share links, fetch the
public note page, parse `window.__INITIAL_STATE__`, and return structured JSON
(optionally archiving `manifest.json` and `note.md`).
"""

from __future__ import annotations

import argparse
import gzip
import html.parser
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any


ALLOWED_HOSTS = frozenset({
    "xhslink.cn",
    "xhslink.com",
    "www.xiaohongshu.com",
    "xiaohongshu.com",
})
NOTE_PATH_RE = re.compile(r"^/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?$")
URL_EXTRACT_RE = re.compile(r'https?://[^\s"\'<>]+')
WIN_ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
JS_UNDEFINED_RE = re.compile(r'"(?:\\.|[^"\\])*"|\bundefined\b')

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0"
)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent urllib from following HTTP redirects automatically."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


class _ScriptCollector(html.parser.HTMLParser):
    """Collect text contents of <script> tags from HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._in_script = False
        self._buf: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self._in_script = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_script:
            self.scripts.append("".join(self._buf))
            self._in_script = False
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._buf.append(data)


def configure_utf8_stdio() -> None:
    """Ensure stdout/stderr emit UTF-8 on Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def extract_xhs_url(raw_input: str) -> str:
    """Extract a Xiaohongshu URL from raw URL or share text."""
    text = (raw_input or "").strip()
    match = URL_EXTRACT_RE.search(text)
    if not match:
        raise ValueError("未在输入中检测到有效的 http/https 链接")
    return match.group(0).rstrip(".,!?;:)]}>，。！？、；：'\"）】》」』")


def sanitize_filename(name: str, limit: int = 80) -> str:
    """Sanitize string for safe cross-platform directory/file names."""
    cleaned = WIN_ILLEGAL_RE.sub("_", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip(" .")
    return cleaned or "untitled"


def _decode_http_body(raw_bytes: bytes, content_encoding: str) -> str:
    enc = (content_encoding or "").lower()
    if "gzip" in enc:
        raw_bytes = gzip.decompress(raw_bytes)
    elif "deflate" in enc:
        try:
            raw_bytes = zlib.decompress(raw_bytes)
        except zlib.error:
            raw_bytes = zlib.decompress(raw_bytes, -zlib.MAX_WBITS)
    return raw_bytes.decode("utf-8", errors="replace")


def _validate_xhs_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or host not in ALLOWED_HOSTS
    ):
        raise ValueError("小红书跳转目标不是受支持的 HTTPS 官方域名")
    return parsed


def _build_headers(cookie: str | None = None, referer: str | None = None) -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    }
    if referer:
        headers["Referer"] = referer
    if cookie:
        headers["Cookie"] = cookie
    return headers


def resolve_xhs_url(raw_input: str, timeout: int = 30) -> tuple[str, str]:
    """Safely resolve short links (xhslink) to a canonical Xiaohongshu note URL.

    Returns (resolved_url, note_id). Preserves query parameters such as
    xsec_token / xsec_source needed by public pages.
    """
    current = extract_xhs_url(raw_input)
    opener = urllib.request.build_opener(_NoRedirectHandler())

    for _ in range(6):
        parsed = _validate_xhs_url(current)
        host = (parsed.hostname or "").lower()
        if host in {"www.xiaohongshu.com", "xiaohongshu.com"}:
            match = NOTE_PATH_RE.fullmatch(parsed.path)
            if not match:
                raise RuntimeError("小红书返回登录、验证或非作品页面；已停止")
            note_id = match.group(1)
            normalized = parsed._replace(netloc="www.xiaohongshu.com").geturl()
            return normalized, note_id

        req = urllib.request.Request(
            current,
            method="GET",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = resp.status
                location = resp.headers.get("Location")
        except urllib.error.HTTPError as exc:
            status = exc.code
            location = exc.headers.get("Location") if exc.headers else None

        if status not in {301, 302, 303, 307, 308}:
            raise RuntimeError(f"小红书短链未返回作品跳转（HTTP {status}）；已停止")
        if not location:
            raise RuntimeError("小红书短链跳转缺少 Location")
        current = urllib.parse.urljoin(current, location)

    raise RuntimeError("小红书短链跳转次数超过限制")


def fetch_html(url: str, timeout: int = 30, cookie: str | None = None) -> str:
    """Fetch HTML body of a resolved Xiaohongshu note page safely without leaking cookies on redirects."""
    opener = urllib.request.build_opener(_NoRedirectHandler())
    current = url

    for _ in range(6):
        _validate_xhs_url(current)
        req = urllib.request.Request(
            current,
            method="GET",
            headers=_build_headers(cookie=cookie, referer="https://www.xiaohongshu.com/explore"),
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                return _decode_http_body(resp.read(), resp.headers.get("Content-Encoding", ""))
        except urllib.error.HTTPError as exc:
            if exc.code in {301, 302, 303, 307, 308}:
                location = exc.headers.get("Location") if exc.headers else None
                if not location:
                    raise RuntimeError("小红书页面跳转缺少 Location") from exc
                current = urllib.parse.urljoin(current, location)
                parsed = _validate_xhs_url(current)
                if (parsed.hostname or "").lower() in {"www.xiaohongshu.com", "xiaohongshu.com"} and not NOTE_PATH_RE.fullmatch(parsed.path):
                    raise RuntimeError("小红书返回登录、验证或非作品页面；已停止") from exc
                continue
            body_preview = ""
            try:
                body_preview = _decode_http_body(exc.read(), exc.headers.get("Content-Encoding", "") if exc.headers else "")[:200]
            except Exception:
                pass
            raise RuntimeError(f"请求小红书页面失败（HTTP {exc.code}）{': ' + body_preview if body_preview else ''}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"请求小红书页面网络异常: {exc.reason}") from exc

    raise RuntimeError("小红书页面跳转次数超过限制")


def _replace_js_undefined(raw_js: str) -> str:
    return JS_UNDEFINED_RE.sub(
        lambda m: "null" if m.group(0) == "undefined" else m.group(0),
        raw_js,
    )


def parse_initial_state(html_text: str, note_id: str | None = None) -> dict[str, Any]:
    """Extract and parse the note object from window.__INITIAL_STATE__."""
    if not html_text:
        raise RuntimeError("小红书页面返回为空")

    collector = _ScriptCollector()
    collector.feed(html_text)
    collector.close()

    target_script = ""
    for script in reversed(collector.scripts):
        stripped = script.lstrip()
        if stripped.startswith("window.__INITIAL_STATE__="):
            target_script = stripped
            break

    if not target_script:
        raise RuntimeError("页面中未找到 window.__INITIAL_STATE__（可能需要登录或触发了验证）")

    payload_text = target_script[len("window.__INITIAL_STATE__="):].strip()
    if payload_text.endswith(";"):
        payload_text = payload_text[:-1].rstrip()
    payload_text = CONTROL_CHAR_RE.sub("", payload_text)
    payload_text = _replace_js_undefined(payload_text)

    try:
        state = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"解析 window.__INITIAL_STATE__ JSON 失败: {exc}") from exc

    if not isinstance(state, dict):
        raise RuntimeError("window.__INITIAL_STATE__ 结构异常")

    # Mobile structure
    mobile_note = (
        state.get("noteData", {})
        .get("data", {})
        .get("noteData")
    )
    if isinstance(mobile_note, dict) and mobile_note.get("noteId"):
        if not note_id or mobile_note.get("noteId") == note_id:
            return mobile_note

    # PC structure
    detail_map = state.get("note", {}).get("noteDetailMap")
    if isinstance(detail_map, dict) and detail_map:
        if note_id and isinstance(detail_map.get(note_id), dict):
            note_obj = detail_map[note_id].get("note")
            if isinstance(note_obj, dict) and note_obj.get("noteId") == note_id:
                return note_obj

        for entry in reversed(list(detail_map.values())):
            if isinstance(entry, dict):
                note_obj = entry.get("note")
                if isinstance(note_obj, dict) and note_obj.get("noteId"):
                    if not note_id or note_obj.get("noteId") == note_id:
                        return note_obj

    raise RuntimeError("未提取到笔记详情（可能需要登录、触发风控或作品已失效）")


def _classify_note_type(note: dict[str, Any]) -> str:
    raw_type = note.get("type")
    images = note.get("imageList") or []
    if raw_type not in {"video", "normal"} or not images:
        return "未知"
    if raw_type == "video":
        return "视频" if len(images) == 1 else "图集"
    return "图文"


def _format_ms_time(ms_val: Any) -> str:
    if ms_val in (None, ""):
        return ""
    try:
        return datetime.fromtimestamp(float(ms_val) / 1000.0).strftime("%Y-%m-%d_%H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def normalize_note(note: dict[str, Any], raw_url: str) -> dict[str, Any]:
    """Normalize raw Xiaohongshu note JSON into unified manifest schema."""
    nid = str(note.get("noteId") or "")
    if not re.fullmatch(r"[a-fA-F0-9]{24}", nid):
        raise RuntimeError("提取到的作品 ID 格式无效")

    user = note.get("user") if isinstance(note.get("user"), dict) else {}
    author_name = str(user.get("nickname") or user.get("nickName") or "")
    author_id = str(user.get("userId") or "")

    interact = note.get("interactInfo") if isinstance(note.get("interactInfo"), dict) else {}
    raw_tags = note.get("tagList") if isinstance(note.get("tagList"), list) else []
    tags = [str(t.get("name")) for t in raw_tags if isinstance(t, dict) and t.get("name")]

    image_list = note.get("imageList") if isinstance(note.get("imageList"), list) else []
    note_type = _classify_note_type(note)
    is_video = note_type == "视频"
    expected_images = 0 if is_video else len(image_list)
    expected_videos = 1 if is_video else sum(
        1 for img in image_list if isinstance(img, dict) and img.get("livePhoto")
    )

    return {
        "url": raw_url,
        "platform": "xiaohongshu",
        "id": nid,
        "title": str(note.get("title") or ""),
        "description": str(note.get("desc") or ""),
        "tags": tags,
        "type": note_type,
        "author": {
            "name": author_name,
            "id": author_id,
            "url": f"https://www.xiaohongshu.com/user/profile/{author_id}" if author_id else "",
        },
        "publish_time": _format_ms_time(note.get("time")),
        "stats": {
            "likes": interact.get("likedCount"),
            "collects": interact.get("collectedCount"),
            "comments": interact.get("commentCount"),
            "shares": interact.get("shareCount"),
        },
        "source_url": f"https://www.xiaohongshu.com/explore/{nid}",
        "engine": "agent-tools/xhs-reader",
        "archived_at": datetime.now().isoformat(timespec="seconds"),
        "expected_media": {"images": expected_images, "videos": expected_videos},
    }


def write_archive(archive_root: Path, manifest: dict[str, Any]) -> tuple[Path, Path]:
    """Write manifest.json and human-readable note.md under <archive>/xiaohongshu/."""
    pub = (manifest.get("publish_time") or "")[:10] or datetime.now().strftime("%Y-%m-%d")
    author_name = sanitize_filename(manifest.get("author", {}).get("name") or "unknown", limit=40)
    nid = manifest["id"]
    item_dir = archive_root.resolve() / "xiaohongshu" / f"{pub}_{author_name}_{nid}"
    item_dir.mkdir(parents=True, exist_ok=True)

    manifest_out = dict(manifest)
    manifest_out["folder"] = str(item_dir)
    (item_dir / "manifest.json").write_text(
        json.dumps(manifest_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    a = manifest.get("author", {})
    st = manifest.get("stats", {})
    stat_bits = []
    for label, key in (("赞", "likes"), ("藏", "collects"), ("评", "comments"), ("享", "shares")):
        val = st.get(key)
        if val not in (None, "", "-1", -1):
            stat_bits.append(f"{label}{val}")

    lines = [
        f"# {manifest.get('title') or nid}",
        "",
        f"- 平台: {manifest.get('platform')}",
        f"- 作者: {a.get('name') or '?'}" + (f" ({a.get('url')})" if a.get("url") else ""),
        f"- 类型: {manifest.get('type')}",
        f"- 发布时间: {manifest.get('publish_time') or '未知'}",
        f"- 原链接: {manifest.get('source_url')}",
        f"- 标签: {' '.join(manifest.get('tags') or []) or '(无)'}",
        f"- 互动: {' '.join(stat_bits) or '(未知)'}",
        f"- 归档时间: {manifest.get('archived_at')}",
        f"- 读取引擎: {manifest.get('engine')}",
        "",
        "## 正文 / 描述",
        "",
        (manifest.get("description") or "(无正文)").strip(),
        "",
    ]
    note_md_path = item_dir / "note.md"
    note_md_path.write_text("\n".join(lines), encoding="utf-8")
    return item_dir, note_md_path


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read Xiaohongshu note text & metadata.")
    parser.add_argument("url", help="Xiaohongshu URL or share text containing the URL.")
    parser.add_argument("--archive", help="Optional archive root directory for manifest.json & note.md.")
    parser.add_argument("--cookie", help="Optional Xiaohongshu Cookie header.")
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout in seconds (default: 30).")
    return parser


def emit_json(payload: dict[str, Any], exit_code: int) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return exit_code


def main() -> int:
    configure_utf8_stdio()
    args = make_parser().parse_args()

    try:
        raw_url = extract_xhs_url(args.url)
        resolved_url, note_id = resolve_xhs_url(raw_url, timeout=args.timeout)
        html_text = fetch_html(resolved_url, timeout=args.timeout, cookie=args.cookie)
        note_obj = parse_initial_state(html_text, note_id=note_id)
        manifest = normalize_note(note_obj, raw_url=raw_url)

        folder_str: str | None = None
        note_md_str: str | None = None
        if args.archive:
            item_dir, note_md_path = write_archive(Path(args.archive), manifest)
            folder_str = str(item_dir)
            note_md_str = str(note_md_path)
            manifest["folder"] = folder_str

        return emit_json(
            {
                "ok": True,
                "url": raw_url,
                "resolved_url": resolved_url,
                "item": manifest,
                "folder": folder_str,
                "note_md": note_md_str,
            },
            0,
        )
    except Exception as exc:  # noqa: BLE001
        return emit_json(
            {
                "ok": False,
                "url": args.url,
                "error": f"{type(exc).__name__}: {exc}",
            },
            1,
        )


if __name__ == "__main__":
    raise SystemExit(main())
