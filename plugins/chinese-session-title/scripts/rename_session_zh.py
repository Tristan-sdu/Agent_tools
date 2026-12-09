"""Rename the current or specified Antigravity conversation to a Chinese title."""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WRAPPING_CHARS = "\"'“”‘’《》「」"
MAX_TITLE_LEN = 30


def emit(payload: dict) -> None:
    """Print JSON payload safely regardless of Windows console codepage."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        print(json.dumps(payload, ensure_ascii=False))
    except UnicodeEncodeError:
        print(json.dumps(payload, ensure_ascii=True))


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def sanitize_title(raw: str) -> str:
    cleaned = re.sub(r"[\r\n\t]+", " ", raw or "").strip()
    while len(cleaned) >= 2 and cleaned[0] in WRAPPING_CHARS and cleaned[-1] in WRAPPING_CHARS:
        cleaned = cleaned[1:-1].strip()
    cleaned = cleaned.strip(WRAPPING_CHARS).strip()
    if len(cleaned) > MAX_TITLE_LEN:
        cleaned = cleaned[:MAX_TITLE_LEN].rstrip()
    return cleaned


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate_loopback_address(address: str) -> str:
    parsed = urllib.parse.urlparse(f"http://{address}")
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost", "::1"} or parsed.username or parsed.password:
        emit({"status": "error", "reason": "non_loopback_address", "address": address})
        sys.exit(1)
    return parsed.netloc


def call_service(address: str, token: str, method: str, payload: dict) -> dict:
    netloc = _validate_loopback_address(address)
    url = f"http://{netloc}/product.v1.ConversationService/{method}"
    data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": token,
        },
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())
        with opener.open(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {}
    except json.JSONDecodeError as exc:
        emit({"status": "error", "reason": "invalid_json", "detail": str(exc)})
        sys.exit(1)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")
        except Exception:
            detail = str(exc)
        emit({"status": "error", "reason": "http_error", "code": exc.code, "detail": detail})
        sys.exit(1)
    except urllib.error.URLError as exc:
        emit({"status": "error", "reason": "url_error", "detail": str(exc.reason)})
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rename an Antigravity conversation to Chinese.")
    parser.add_argument("title", nargs="?", default="", help="Desired concise Chinese title.")
    parser.add_argument("--conversation-id", default="", help="Target conversation ID.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Update even if the title already contains Chinese or conversation has a parent.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Only inspect current conversation status without modifying it.",
    )
    args = parser.parse_args()

    address = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    conv_id = (args.conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")).strip()

    missing = []
    if not address:
        missing.append("ANTIGRAVITY_LS_ADDRESS")
    if not token:
        missing.append("ANTIGRAVITY_CSRF_TOKEN")
    if not conv_id:
        missing.append("ANTIGRAVITY_CONVERSATION_ID")
    if missing:
        emit({"status": "error", "reason": "missing_env", "missing": missing})
        sys.exit(1)

    conv = call_service(address, token, "GetConversation", {"conversationId": conv_id})
    parent_id = (conv.get("metadata") or {}).get("parentConversationId") or ""
    current_title = (conv.get("annotations") or {}).get("title") or ""

    if args.check_only:
        emit(
            {
                "status": "ok",
                "conversationId": conv_id,
                "parentConversationId": parent_id,
                "title": current_title,
                "hasChinese": has_cjk(current_title),
            }
        )
        return

    if parent_id and not args.force:
        emit({"status": "skipped", "reason": "child_conversation", "conversationId": conv_id})
        return

    if has_cjk(current_title) and not args.force:
        emit({"status": "skipped", "reason": "already_chinese", "title": current_title})
        return

    desired_title = sanitize_title(args.title)
    if not desired_title or not has_cjk(desired_title):
        emit({"status": "error", "reason": "title_must_contain_chinese"})
        sys.exit(2)

    updated = call_service(
        address,
        token,
        "UpdateConversation",
        {"conversationId": conv_id, "annotations": {"title": desired_title}},
    )
    updated_title = (updated.get("annotations") or {}).get("title") or ""
    emit(
        {
            "status": "updated",
            "conversationId": conv_id,
            "previousTitle": current_title,
            "title": updated_title,
        }
    )


if __name__ == "__main__":
    main()
