#!/usr/bin/env python3
"""
DeepSeek Share → Markdown
=========================
Берёт публичную ссылку вида:
  https://chat.deepseek.com/share/wfvbjsqvw6x32pmci6
и сохраняет диалог в .md файл.

Использование:
  python share_to_md.py https://chat.deepseek.com/share/XXXX
  python share_to_md.py https://chat.deepseek.com/share/XXXX -o chat.md
  python share_to_md.py XXXX   # можно только id
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path


API = "https://chat.deepseek.com/api/v0/share/content"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def extract_share_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]+", s) and "://" not in s:
        return s
    parsed = urllib.parse.urlparse(s)
    if "deepseek.com" not in (parsed.netloc or ""):
        raise ValueError(f"Это не ссылка DeepSeek: {url_or_id}")
    m = re.search(r"/share/([a-zA-Z0-9_-]+)", parsed.path)
    if not m:
        raise ValueError(f"Не найден share_id в ссылке: {url_or_id}")
    return m.group(1)


def fetch_share(share_id: str) -> dict:
    params = urllib.parse.urlencode({"share_id": share_id})
    url = f"{API}?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": UA,
            "Referer": f"https://chat.deepseek.com/share/{share_id}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: не удалось скачать share") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Сеть: {e.reason}") from e

    if payload.get("code") != 0:
        raise RuntimeError(f"API error: {payload.get('msg') or payload}")

    data = (payload.get("data") or {}).get("biz_data") or {}
    if not data.get("messages"):
        raise RuntimeError("В ответе нет сообщений (пустой или недоступный share)")
    return data


def fragment_text(fragments: list) -> tuple[str, str | None]:
    """Возвращает (response_text, thinking_text)."""
    response_parts: list[str] = []
    thinking_parts: list[str] = []
    for frag in fragments or []:
        if not isinstance(frag, dict):
            continue
        ftype = (frag.get("type") or "").upper()
        content = frag.get("content")
        if content is None:
            continue
        text = str(content).strip()
        if not text:
            continue
        if ftype in ("THINK", "REASONING", "THOUGHT"):
            thinking_parts.append(text)
        elif ftype in ("RESPONSE", "REQUEST", "TEXT", ""):
            response_parts.append(text)
        else:
            # SEARCH / TOOL и т.п. — можно добавить отдельно при желании
            response_parts.append(text)
    resp = "\n\n".join(response_parts)
    think = "\n\n".join(thinking_parts) if thinking_parts else None
    return resp, think


def to_markdown(data: dict, share_id: str, include_thinking: bool = True) -> str:
    title = (data.get("title") or "Shared Conversation").strip() or "Shared Conversation"
    messages = data.get("messages") or []

    lines = [
        f"# {title}",
        "",
        f"**Источник:** https://chat.deepseek.com/share/{share_id}  ",
        f"**Экспорт:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "---",
        "",
    ]

    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "unknown").upper()
        if role in ("USER", "HUMAN"):
            header = "### 👤 User"
        elif role in ("ASSISTANT", "AI", "BOT"):
            header = "### 🤖 Assistant"
        elif role == "SYSTEM":
            header = "### ⚙️ System"
        else:
            header = f"### {role}"

        content, thinking = fragment_text(msg.get("fragments") or [])

        # fallback на content/text
        if not content and not thinking:
            content = str(msg.get("content") or msg.get("text") or "").strip()

        if not content and not thinking:
            continue

        lines.append(header)
        lines.append("")

        if include_thinking and thinking:
            lines.append("<details>")
            lines.append("<summary>💭 Thinking</summary>")
            lines.append("")
            lines.append(thinking)
            lines.append("")
            lines.append("</details>")
            lines.append("")

        if content:
            lines.append(content)
            lines.append("")

        lines.append("---")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def sanitize_filename(name: str, max_len: int = 60) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip().strip(".")
    return (name or "deepseek_share")[:max_len]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Скачать диалог DeepSeek по share-ссылке и сохранить в Markdown",
    )
    parser.add_argument("url", help="Ссылка https://chat.deepseek.com/share/... или только id")
    parser.add_argument("-o", "--output", type=Path, help="Куда сохранить .md (по умолчанию — автоимя)")
    parser.add_argument("--no-thinking", action="store_true", help="Не включать блоки thinking")
    parser.add_argument("--stdout", action="store_true", help="Вывести в консоль, не писать файл")
    args = parser.parse_args()

    try:
        share_id = extract_share_id(args.url)
    except ValueError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1

    print(f"Загружаю share: {share_id} ...", file=sys.stderr)
    try:
        data = fetch_share(share_id)
    except RuntimeError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1

    md = to_markdown(data, share_id, include_thinking=not args.no_thinking)
    n_msg = len(data.get("messages") or [])
    print(f"Сообщений: {n_msg}", file=sys.stderr)

    if args.stdout:
        print(md)
        return 0

    if args.output:
        out = args.output
    else:
        title = sanitize_filename(data.get("title") or share_id)
        out = Path(f"{title}_{share_id[:8]}.md")

    out.write_text(md, encoding="utf-8")
    print(f"Сохранено: {out.resolve()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
