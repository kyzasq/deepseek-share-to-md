#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DeepSeek Share -> Markdown. Modern custom GUI."""

from __future__ import annotations

import json
import re
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
import urllib.error
import urllib.parse
import urllib.request

API = "https://chat.deepseek.com/api/v0/share/content"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# ── palette ──
BG      = "#0d1117"
SURFACE = "#161b22"
CARD    = "#1c2128"
INPUT   = "#0d1117"
BORDER  = "#30363d"
FG      = "#e6edf3"
MUTED   = "#8b949e"
DIM     = "#6e7681"
ACCENT  = "#2f81f7"
GREEN   = "#3fb950"
GREEN_H = "#56d364"
RED     = "#f85149"
ORANGE  = "#d29922"


def extract_share_id(url_or_id: str) -> str:
    s = (url_or_id or "").strip()
    if not s:
        raise ValueError("Вставь ссылку или id")
    m = re.search(r"https?://chat\.deepseek\.com/share/([a-zA-Z0-9_-]+)", s)
    if m:
        return m.group(1)
    m = re.search(r"/share/([a-zA-Z0-9_-]+)", s)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]+", s):
        return s
    raise ValueError("Не нашёл share-ссылку DeepSeek")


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
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: не удалось скачать") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Сеть: {e.reason}") from e
    if payload.get("code") != 0:
        raise RuntimeError(f"API: {payload.get('msg') or 'ошибка'}")
    data = (payload.get("data") or {}).get("biz_data") or {}
    if not data.get("messages"):
        raise RuntimeError("Нет сообщений (пустой или недоступный share)")
    return data


def fragment_text(fragments: list) -> tuple[str, str | None]:
    response_parts, thinking_parts = [], []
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
        else:
            response_parts.append(text)
    resp = "\n\n".join(response_parts)
    think = "\n\n".join(thinking_parts) if thinking_parts else None
    return resp, think


def to_markdown(data: dict, share_id: str, include_thinking: bool = True) -> str:
    title = (data.get("title") or "Shared Conversation").strip() or "Shared Conversation"
    messages = data.get("messages") or []
    lines = [
        f"# {title}", "",
        f"**Источник:** https://chat.deepseek.com/share/{share_id}  ",
        f"**Экспорт:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "", "---", "",
    ]
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = (msg.get("role") or "unknown").upper()
        if role in ("USER", "HUMAN"):
            header = "### User"
        elif role in ("ASSISTANT", "AI", "BOT"):
            header = "### Assistant"
        elif role == "SYSTEM":
            header = "### System"
        else:
            header = f"### {role}"
        content, thinking = fragment_text(msg.get("fragments") or [])
        if not content and not thinking:
            content = str(msg.get("content") or msg.get("text") or "").strip()
        if not content and not thinking:
            continue
        lines += [header, ""]
        if include_thinking and thinking:
            lines += ["<details>", "<summary>Thinking</summary>", "", thinking, "", "</details>", ""]
        if content:
            lines += [content, ""]
        lines += ["---", ""]
    return "\n".join(lines).rstrip() + "\n"


def sanitize_filename(name: str, max_len: int = 50) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip().strip(".")
    return (name or "deepseek_share")[:max_len]


# ═══════════════════ APP ═══════════════════

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.overrideredirect(True)  # без системной рамки — своя шапка
        self.geometry("720x560")
        self.configure(bg=BG)
        self._busy = False
        self._ph = True
        self._drag_x = 0
        self._drag_y = 0

        # шрифты (Windows-friendly)
        self.f_title = ("Segoe UI", 18, "bold")
        self.f_h2    = ("Segoe UI", 10, "bold")
        self.f_body  = ("Segoe UI", 11)
        self.f_small = ("Segoe UI", 9)
        self.f_mono  = ("Consolas", 11)
        self.f_btn   = ("Segoe UI", 12, "bold")

        self._build_chrome()
        self._build_body()
        self._center()
        self.bind_all("<Control-v>", self._paste)
        self.bind_all("<Control-V>", self._paste)
        self.bind_all("<Return>", lambda e: self._import())

    # ── window chrome ──
    def _build_chrome(self):
        bar = tk.Frame(self, bg=SURFACE, height=40)
        bar.pack(fill=tk.X)
        bar.pack_propagate(False)

        # drag
        bar.bind("<ButtonPress-1>", self._start_drag)
        bar.bind("<B1-Motion>", self._on_drag)

        title = tk.Label(
            bar, text="  DeepSeek  →  Markdown",
            bg=SURFACE, fg=FG, font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        title.pack(side=tk.LEFT, fill=tk.Y, padx=(8, 0))
        title.bind("<ButtonPress-1>", self._start_drag)
        title.bind("<B1-Motion>", self._on_drag)

        # window buttons
        btn_frame = tk.Frame(bar, bg=SURFACE)
        btn_frame.pack(side=tk.RIGHT)

        self._chrome_btn(btn_frame, "─", self._minimize, hover="#21262d")
        self._chrome_btn(btn_frame, "×", self.destroy, hover=RED, hover_fg="#fff")

        # thin accent line under title bar
        tk.Frame(self, bg=ACCENT, height=2).pack(fill=tk.X)

    def _chrome_btn(self, parent, text, cmd, hover="#30363d", hover_fg=None):
        fg = hover_fg or MUTED
        normal_fg = MUTED if hover_fg is None else MUTED
        b = tk.Label(
            parent, text=text, width=4,
            bg=SURFACE, fg=MUTED, font=("Segoe UI", 12),
            cursor="hand2",
        )
        b.pack(side=tk.LEFT, fill=tk.Y)

        def enter(_):
            b.configure(bg=hover, fg=hover_fg or FG)
        def leave(_):
            b.configure(bg=SURFACE, fg=MUTED)

        b.bind("<Enter>", enter)
        b.bind("<Leave>", leave)
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def _start_drag(self, e):
        self._drag_x = e.x_root - self.winfo_x()
        self._drag_y = e.y_root - self.winfo_y()

    def _on_drag(self, e):
        self.geometry(f"+{e.x_root - self._drag_x}+{e.y_root - self._drag_y}")

    def _minimize(self):
        # overrideredirect windows need a trick to minimize
        self.overrideredirect(False)
        self.iconify()
        self.bind("<Map>", self._on_restore)

    def _on_restore(self, _=None):
        self.overrideredirect(True)
        self.unbind("<Map>")

    def _center(self):
        self.update_idletasks()
        w, h = 720, 560
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2 - 40
        self.geometry(f"{w}x{h}+{x}+{y}")

    # ── body ──
    def _build_body(self):
        root = tk.Frame(self, bg=BG)
        root.pack(fill=tk.BOTH, expand=True, padx=28, pady=20)

        # heading
        tk.Label(
            root, text="Импорт чата DeepSeek",
            bg=BG, fg=FG, font=self.f_title, anchor="w",
        ).pack(fill=tk.X)

        tk.Label(
            root, text="Вставь share-ссылку  ·  Ctrl+V  ·  сохрани в Markdown",
            bg=BG, fg=MUTED, font=self.f_small, anchor="w",
        ).pack(fill=tk.X, pady=(4, 16))

        # ── input card ──
        card = tk.Frame(root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill=tk.X)

        pad = tk.Frame(card, bg=CARD)
        pad.pack(fill=tk.X, padx=16, pady=14)

        tk.Label(
            pad, text="ССЫЛКА",
            bg=CARD, fg=DIM, font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X)

        # entry box
        entry_box = tk.Frame(pad, bg=INPUT, highlightbackground=BORDER, highlightthickness=1)
        entry_box.pack(fill=tk.X, pady=(6, 12))

        self.entry = tk.Text(
            entry_box, height=2, bg=INPUT, fg=DIM,
            insertbackground=ACCENT, font=self.f_mono,
            relief="flat", padx=12, pady=10, wrap="word",
            borderwidth=0, highlightthickness=0,
        )
        self.entry.pack(fill=tk.X)
        self.entry.insert("1.0", "https://chat.deepseek.com/share/…")
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)
        self.entry.focus_set()

        # options row
        opt = tk.Frame(pad, bg=CARD)
        opt.pack(fill=tk.X)

        self.thinking = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt, text="Сохранять Thinking",
            variable=self.thinking,
            bg=CARD, fg=MUTED, activebackground=CARD,
            activeforeground=FG, selectcolor=SURFACE,
            font=self.f_body, highlightthickness=0, bd=0,
        ).pack(side=tk.LEFT)

        # paste small button
        paste_btn = tk.Label(
            opt, text="  Вставить из буфера  ",
            bg=SURFACE, fg=FG, font=self.f_small,
            cursor="hand2", padx=8, pady=4,
        )
        paste_btn.pack(side=tk.RIGHT)
        paste_btn.bind("<Button-1>", lambda e: self._paste())
        paste_btn.bind("<Enter>", lambda e: paste_btn.configure(bg=BORDER))
        paste_btn.bind("<Leave>", lambda e: paste_btn.configure(bg=SURFACE))

        # ── BIG IMPORT BUTTON ──
        btn_wrap = tk.Frame(root, bg=BG)
        btn_wrap.pack(fill=tk.X, pady=(16, 8))

        self.btn = tk.Label(
            btn_wrap,
            text="  Импорт  →  сохранить .md  ",
            bg=GREEN, fg="#ffffff",
            font=self.f_btn,
            cursor="hand2",
            padx=24, pady=14,
        )
        self.btn.pack(fill=tk.X)
        self.btn.bind("<Button-1>", lambda e: self._import())
        self.btn.bind("<Enter>", lambda e: self._btn_hover(True))
        self.btn.bind("<Leave>", lambda e: self._btn_hover(False))

        # progress line
        self.prog_bg = tk.Frame(root, bg=SURFACE, height=3)
        self.prog_bg.pack(fill=tk.X, pady=(4, 6))
        self.prog_bg.pack_propagate(False)
        self.prog = tk.Frame(self.prog_bg, bg=ACCENT, height=3)
        self.prog.place(x=0, y=0, relheight=1, relwidth=0)
        self._anim = None

        # status
        self.status = tk.Label(
            root, text="Готов", bg=BG, fg=GREEN,
            font=self.f_small, anchor="w",
        )
        self.status.pack(fill=tk.X)

        # ── log ──
        log_card = tk.Frame(root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        log_card.pack(fill=tk.BOTH, expand=True, pady=(12, 0))

        tk.Label(
            log_card, text="  ЖУРНАЛ",
            bg=CARD, fg=DIM, font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))

        self.log = tk.Text(
            log_card, bg=CARD, fg=MUTED, font=("Consolas", 9),
            relief="flat", padx=12, pady=6, wrap="word",
            state="disabled", borderwidth=0, highlightthickness=0,
            cursor="arrow",
        )
        self.log.pack(fill=tk.BOTH, expand=True)
        self.log.tag_configure("ok", foreground=GREEN)
        self.log.tag_configure("err", foreground=RED)
        self.log.tag_configure("info", foreground=ACCENT)
        self.log.tag_configure("dim", foreground=DIM)

        self._log("Вставь ссылку и нажми «Импорт».", "dim")

    # ── helpers ──
    def _btn_hover(self, on: bool):
        if self._busy:
            return
        self.btn.configure(bg=GREEN_H if on else GREEN)

    def _btn_set(self, text: str, enabled: bool):
        self.btn.configure(text=text)
        if enabled:
            self.btn.configure(bg=GREEN, fg="#ffffff", cursor="hand2")
        else:
            self.btn.configure(bg=SURFACE, fg=DIM, cursor="arrow")

    def _focus_in(self, _=None):
        if self._ph:
            self.entry.delete("1.0", "end")
            self.entry.configure(fg=FG)
            self._ph = False

    def _focus_out(self, _=None):
        if not self.entry.get("1.0", "end-1c").strip():
            self.entry.delete("1.0", "end")
            self.entry.insert("1.0", "https://chat.deepseek.com/share/…")
            self.entry.configure(fg=DIM)
            self._ph = True

    def _get_url(self) -> str:
        if self._ph:
            return ""
        return self.entry.get("1.0", "end-1c").strip()

    def _log(self, text: str, tag: str = "info"):
        self.log.configure(state="normal")
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.insert("end", f"[{ts}] ", "dim")
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_status(self, text: str, color: str = GREEN):
        self.status.configure(text=text, fg=color)

    def _prog_start(self):
        self._pos = 0.0
        self._dir = 1
        self._tick()

    def _tick(self):
        if not self._busy:
            self.prog.place_configure(relwidth=0)
            return
        self._pos += 0.035 * self._dir
        if self._pos >= 1:
            self._pos, self._dir = 1, -1
        elif self._pos <= 0:
            self._pos, self._dir = 0, 1
        w = 0.3
        start = max(0.0, self._pos - w)
        self.prog.place_configure(relx=start, relwidth=min(w, 1 - start))
        self._anim = self.after(28, self._tick)

    def _prog_stop(self):
        self._busy = False
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None
        self.prog.place_configure(relx=0, relwidth=0)

    # ── actions ──
    def _paste(self, event=None):
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return "break"
        if not text:
            return "break"
        m = re.search(r"https?://chat\.deepseek\.com/share/[a-zA-Z0-9_-]+", text)
        if m:
            text = m.group(0)
        self._ph = False
        self.entry.configure(fg=FG)
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", text)
        self._log(f"Вставлено: {text[:80]}{'…' if len(text) > 80 else ''}", "info")
        return "break"

    def _import(self):
        if self._busy:
            return
        url = self._get_url()
        if not url:
            messagebox.showwarning("Пусто", "Вставь ссылку на share (Ctrl+V)")
            return
        self._busy = True
        self._btn_set("  Загрузка…  ", False)
        self._set_status("Скачиваю с DeepSeek…", ACCENT)
        self._prog_start()
        self._log(f"Старт: {url[:100]}", "info")
        threading.Thread(target=self._worker, args=(url,), daemon=True).start()

    def _worker(self, url: str):
        try:
            share_id = extract_share_id(url)
            self.after(0, lambda: self._log(f"share_id = {share_id}", "dim"))
            data = fetch_share(share_id)
            n = len(data.get("messages") or [])
            title = data.get("title") or "Shared Conversation"
            self.after(0, lambda: self._log(f"Сообщений: {n}  ·  «{title}»", "ok"))
            md = to_markdown(data, share_id, include_thinking=self.thinking.get())
            self.after(0, lambda: self._save(md, title, share_id, n))
        except Exception as e:
            self.after(0, lambda: self._fail(str(e)))

    def _save(self, md: str, title: str, share_id: str, n: int):
        default = f"{sanitize_filename(title)}_{share_id[:8]}.md"
        path = filedialog.asksaveasfilename(
            title="Сохранить Markdown",
            defaultextension=".md",
            initialfile=default,
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if not path:
            self._done("Отменено", ORANGE)
            self._log("Сохранение отменено", "dim")
            return
        try:
            Path(path).write_text(md, encoding="utf-8")
            self._log(f"Сохранено → {path}", "ok")
            self._done(f"Готово · {n} сообщ. · {Path(path).name}", GREEN)
            messagebox.showinfo("Готово", f"Сохранено:\n{path}\n\nСообщений: {n}")
        except OSError as e:
            self._fail(f"Не удалось записать файл: {e}")

    def _fail(self, msg: str):
        self._log(f"Ошибка: {msg}", "err")
        self._done("Ошибка", RED)
        messagebox.showerror("Ошибка", msg)

    def _done(self, status: str, color: str = GREEN):
        self._prog_stop()
        self._btn_set("  Импорт  →  сохранить .md  ", True)
        self._set_status(status, color)


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        print("\n" + "=" * 50)
        print("STARTUP ERROR:")
        print("=" * 50)
        traceback.print_exc()
        print("=" * 50)
        print("\nPress Enter to close...")
        try:
            input()
        except Exception:
            pass
        sys.exit(1)
