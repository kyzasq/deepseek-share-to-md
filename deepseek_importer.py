#!/usr/bin/env python3
"""
DeepSeek Chat Importer
======================
Конвертирует историю чатов DeepSeek в Markdown.

Поддерживает:
  • Официальный экспорт (Settings → Data Controls → Export Data)
    — ZIP (deepseek_data-*.zip) и JSON
  • JSON от браузерных расширений (DeepSeek Exporter и др.)
  • Одиночные файлы сессий

Использование:
  python deepseek_importer.py input.zip -o ./chats
  python deepseek_importer.py conversations.json -o ./chats --thinking
  python deepseek_importer.py session.json --single
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


# ─────────────────────────── Утилиты ───────────────────────────

def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Безопасное имя файла."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip()
    name = name.strip(".")
    if not name:
        name = "untitled"
    return name[:max_len]


def parse_timestamp(value: Any) -> str | None:
    """Приводит timestamp к читаемому виду."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        # unix seconds or ms
        if value > 1e12:
            value /= 1000
        try:
            return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M")
        except (OSError, ValueError):
            return str(value)
    if isinstance(value, str):
        # ISO
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return value
    return str(value)


def extract_text_from_content(content: Any) -> str:
    """Достаёт текст из разных форматов content."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                # OpenAI-style / fragments
                if "text" in item:
                    parts.append(str(item["text"]))
                elif "content" in item:
                    parts.append(str(item["content"]))
                elif item.get("type") in ("text", "REQUEST", "RESPONSE", "THINK"):
                    parts.append(str(item.get("content") or item.get("text") or ""))
        return "\n".join(p for p in parts if p)
    if isinstance(content, dict):
        return str(content.get("text") or content.get("content") or "")
    return str(content)


# ─────────────────────────── Парсеры форматов ───────────────────────────

def load_json_file(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def iter_from_zip(zip_path: Path) -> Iterator[dict]:
    """Читает официальный ZIP DeepSeek (chat-demo format v3 и похожие)."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()

        # Формат chat-demo: chat_sessions/{id}.json
        session_files = [n for n in names if n.startswith("chat_sessions/") and n.endswith(".json") and "_files/" not in n]
        if session_files:
            for name in sorted(session_files):
                try:
                    data = json.loads(zf.read(name))
                    data["_source_file"] = name
                    yield data
                except Exception as e:
                    print(f"[warn] не удалось прочитать {name}: {e}", file=sys.stderr)
            return

        # Иногда внутри ZIP лежит один большой conversations.json / data.json
        for candidate in ("conversations.json", "data.json", "chat_history.json", "export.json"):
            if candidate in names:
                data = json.loads(zf.read(candidate))
                yield from normalize_top_level(data)
                return

        # Любые .json в корне
        root_jsons = [n for n in names if n.endswith(".json") and "/" not in n.rstrip("/")]
        for name in root_jsons:
            try:
                data = json.loads(zf.read(name))
                yield from normalize_top_level(data)
            except Exception:
                pass


def normalize_top_level(data: Any) -> Iterator[dict]:
    """Приводит верхний уровень JSON к списку сессий."""
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                yield item
        return

    if isinstance(data, dict):
        # {"conversations": [...]}
        for key in ("conversations", "chats", "sessions", "data", "items"):
            if key in data and isinstance(data[key], list):
                for item in data[key]:
                    if isinstance(item, dict):
                        yield item
                return
        # Одна сессия
        yield data


def extract_messages_from_session(session: dict) -> list[dict]:
    """
    Универсальный извлекало сообщений.
    Возвращает список {"role": "user"|"assistant"|"system", "content": str, "thinking": str|None, "timestamp": ...}
    """
    messages: list[dict] = []

    # ── Вариант 1: простой массив messages ──
    if "messages" in session and isinstance(session["messages"], list):
        for msg in session["messages"]:
            if not isinstance(msg, dict):
                continue
            role = (msg.get("role") or msg.get("author") or "unknown").lower()
            if role in ("human", "user"):
                role = "user"
            elif role in ("assistant", "ai", "bot", "model", "deepseek"):
                role = "assistant"
            content = extract_text_from_content(msg.get("content") or msg.get("text") or msg.get("message"))
            thinking = None
            # reasoning / thinking blocks
            for tkey in ("reasoning_content", "thinking", "thought", "reasoning"):
                if msg.get(tkey):
                    thinking = extract_text_from_content(msg[tkey])
                    break
            # fragments style
            if not content and "fragments" in msg:
                content, thinking = _parse_fragments(msg["fragments"])
            messages.append({
                "role": role,
                "content": content.strip(),
                "thinking": thinking.strip() if thinking else None,
                "timestamp": msg.get("timestamp") or msg.get("created_at") or msg.get("inserted_at"),
            })
        return messages

    # ── Вариант 2: mapping (дерево, как в ChatGPT/DeepSeek exports) ──
    mapping = session.get("mapping") or session.get("message_map")
    if isinstance(mapping, dict):
        return _walk_mapping(mapping)

    # ── Вариант 3: data.biz_data / history style ──
    data = session.get("data") or session.get("biz_data") or {}
    if isinstance(data, dict) and "messages" in data:
        return extract_messages_from_session(data)

    # ── Вариант 4: chat_sessions style (официальный) ──
    # Иногда сообщение лежит в "message_list" или "chat_messages"
    for key in ("message_list", "chat_messages", "history"):
        if key in session and isinstance(session[key], list):
            return extract_messages_from_session({"messages": session[key]})

    return messages


def _parse_fragments(fragments: list) -> tuple[str, str | None]:
    content_parts = []
    thinking_parts = []
    for frag in fragments or []:
        if not isinstance(frag, dict):
            continue
        ftype = (frag.get("type") or "").upper()
        text = extract_text_from_content(frag.get("content") or frag.get("text"))
        if ftype in ("THINK", "REASONING", "THOUGHT"):
            thinking_parts.append(text)
        elif ftype in ("RESPONSE", "REQUEST", "TEXT", ""):
            content_parts.append(text)
        else:
            content_parts.append(text)
    content = "\n".join(p for p in content_parts if p)
    thinking = "\n".join(p for p in thinking_parts if p) or None
    return content, thinking


def _walk_mapping(mapping: dict) -> list[dict]:
    """Обходит дерево mapping и собирает активную ветку (по последним children)."""
    # Находим корень
    root_id = None
    for mid, node in mapping.items():
        parent = node.get("parent")
        if parent is None or parent == "root" or parent == "":
            root_id = mid
            break
    if root_id is None:
        # fallback — все узлы по порядку id
        nodes = sorted(mapping.values(), key=lambda n: str(n.get("id", "")))
        return _nodes_to_messages(nodes)

    # Идём по самой «свежей» ветке
    path = []
    current = root_id
    visited = set()
    while current and current not in visited:
        visited.add(current)
        node = mapping.get(current)
        if not node:
            break
        path.append(node)
        children = node.get("children") or []
        if not children:
            break
        # берём последнего ребёнка (обычно текущая ветка)
        current = children[-1]

    return _nodes_to_messages(path)


def _nodes_to_messages(nodes: list) -> list[dict]:
    messages = []
    for node in nodes:
        msg = node.get("message") or node
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or msg.get("author", {}).get("role") if isinstance(msg.get("author"), dict) else None or "unknown")
        if isinstance(role, str):
            role = role.lower()
        else:
            role = "unknown"
        if role in ("human", "user"):
            role = "user"
        elif role in ("assistant", "ai", "bot"):
            role = "assistant"

        content = ""
        thinking = None
        if "fragments" in msg:
            content, thinking = _parse_fragments(msg["fragments"])
        else:
            content = extract_text_from_content(msg.get("content") or msg.get("parts") or msg.get("text"))
            for tkey in ("reasoning_content", "thinking", "thought"):
                if msg.get(tkey):
                    thinking = extract_text_from_content(msg[tkey])
                    break

        if not content and not thinking:
            continue

        messages.append({
            "role": role,
            "content": content.strip() if content else "",
            "thinking": thinking.strip() if thinking else None,
            "timestamp": msg.get("create_time") or msg.get("inserted_at") or msg.get("timestamp"),
        })
    return messages


def get_session_meta(session: dict) -> dict:
    title = (
        session.get("title")
        or session.get("name")
        or session.get("conversation_name")
        or "Без названия"
    )
    sid = session.get("id") or session.get("session_id") or session.get("conversation_id") or ""
    created = (
        session.get("created_at")
        or session.get("inserted_at")
        or session.get("create_time")
        or session.get("ctime")
    )
    updated = (
        session.get("updated_at")
        or session.get("update_time")
        or session.get("mtime")
    )
    model = session.get("model") or session.get("model_name")
    return {
        "title": str(title),
        "id": str(sid),
        "created": parse_timestamp(created),
        "updated": parse_timestamp(updated),
        "model": model,
    }


# ─────────────────────────── Markdown ───────────────────────────

def session_to_markdown(session: dict, include_thinking: bool = True) -> str:
    meta = get_session_meta(session)
    messages = extract_messages_from_session(session)

    lines = [
        f"# {meta['title']}",
        "",
    ]
    info = []
    if meta["created"]:
        info.append(f"**Создан:** {meta['created']}")
    if meta["updated"]:
        info.append(f"**Обновлён:** {meta['updated']}")
    if meta["model"]:
        info.append(f"**Модель:** {meta['model']}")
    if meta["id"]:
        info.append(f"**ID:** `{meta['id']}`")
    if info:
        lines.append(" | ".join(info))
        lines.append("")
    lines.append("---")
    lines.append("")

    if not messages:
        lines.append("_Сообщения не найдены (неизвестный формат)_")
        return "\n".join(lines)

    for msg in messages:
        role = msg["role"]
        if role == "user":
            header = "### 👤 User"
        elif role == "assistant":
            header = "### 🤖 Assistant"
        elif role == "system":
            header = "### ⚙️ System"
        else:
            header = f"### {role}"

        lines.append(header)
        if msg.get("timestamp"):
            ts = parse_timestamp(msg["timestamp"])
            if ts:
                lines.append(f"*{ts}*")
        lines.append("")

        if include_thinking and msg.get("thinking"):
            lines.append("<details>")
            lines.append("<summary>💭 Thinking</summary>")
            lines.append("")
            lines.append(msg["thinking"])
            lines.append("")
            lines.append("</details>")
            lines.append("")

        if msg["content"]:
            lines.append(msg["content"])
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


# ─────────────────────────── Основной поток ───────────────────────────

def collect_sessions(input_path: Path) -> list[dict]:
    sessions: list[dict] = []

    if input_path.is_dir():
        for p in sorted(input_path.rglob("*.json")):
            try:
                data = load_json_file(p)
                for s in normalize_top_level(data):
                    s["_source_file"] = str(p)
                    sessions.append(s)
            except Exception as e:
                print(f"[warn] {p}: {e}", file=sys.stderr)
        return sessions

    if input_path.suffix.lower() == ".zip":
        for s in iter_from_zip(input_path):
            sessions.append(s)
        return sessions

    # обычный json
    data = load_json_file(input_path)
    for s in normalize_top_level(data):
        s["_source_file"] = str(input_path)
        sessions.append(s)
    return sessions


def main() -> int:
    parser = argparse.ArgumentParser(
        description="DeepSeek Chat Importer — конвертация чатов в Markdown",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("input", type=Path, help="ZIP / JSON / папка с экспортом")
    parser.add_argument("-o", "--output", type=Path, default=Path("deepseek_chats"),
                        help="Папка для Markdown (по умолчанию: deepseek_chats)")
    parser.add_argument("--thinking", action="store_true", default=True,
                        help="Включать блоки thinking (по умолчанию: да)")
    parser.add_argument("--no-thinking", action="store_false", dest="thinking",
                        help="Не включать thinking")
    parser.add_argument("--single", action="store_true",
                        help="Вход — одна сессия, вывести в stdout")
    parser.add_argument("--index", action="store_true", default=True,
                        help="Создать INDEX.md (по умолчанию: да)")
    parser.add_argument("--no-index", action="store_false", dest="index")
    parser.add_argument("-q", "--quiet", action="store_true")

    args = parser.parse_args()

    if not args.input.exists():
        print(f"Файл/папка не найдена: {args.input}", file=sys.stderr)
        return 1

    sessions = collect_sessions(args.input)
    if not sessions:
        print("Не удалось найти ни одной сессии. Проверьте формат файла.", file=sys.stderr)
        return 1

    if not args.quiet:
        print(f"Найдено сессий: {len(sessions)}")

    if args.single and len(sessions) == 1:
        print(session_to_markdown(sessions[0], include_thinking=args.thinking))
        return 0

    out_dir = args.output
    out_dir.mkdir(parents=True, exist_ok=True)

    index_rows = []
    used_names: set[str] = set()

    for i, session in enumerate(sessions, 1):
        meta = get_session_meta(session)
        base = sanitize_filename(meta["title"])
        fname = f"{base}.md"
        # уникальность
        counter = 1
        while fname in used_names:
            counter += 1
            fname = f"{base}_{counter}.md"
        used_names.add(fname)

        md = session_to_markdown(session, include_thinking=args.thinking)
        (out_dir / fname).write_text(md, encoding="utf-8")

        index_rows.append({
            "title": meta["title"],
            "file": fname,
            "created": meta["created"] or "",
            "id": meta["id"][:12] if meta["id"] else "",
        })

        if not args.quiet:
            print(f"  [{i}/{len(sessions)}] {fname}")

    if args.index and index_rows:
        lines = [
            "# DeepSeek Chats — Index",
            "",
            f"Всего диалогов: **{len(index_rows)}**",
            "",
            "| # | Название | Создан | Файл |",
            "|---|----------|--------|------|",
        ]
        for i, row in enumerate(index_rows, 1):
            title = row["title"].replace("|", "\\|")
            lines.append(f"| {i} | {title} | {row['created']} | [{row['file']}]({row['file']}) |")
        lines.append("")
        (out_dir / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")
        if not args.quiet:
            print(f"\nИндекс: {out_dir / 'INDEX.md'}")

    if not args.quiet:
        print(f"\nГотово → {out_dir.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
