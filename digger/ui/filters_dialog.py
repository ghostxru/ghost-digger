from __future__ import annotations

import re
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk
from typing import Any
from urllib.parse import urlparse

from . import theme

# (chave, rótulo, ajuda)
ENTRIES = {
    "Geral": [
        ("start_url", "Página inicial", "Aberta pelo botão “Página inicial” e ao abrir o programa."),
        ("referer", "Referer (opcional)", "Vazio: usa a página onde o item foi capturado."),
        ("origin", "Origin (opcional)", "Ex.: https://app.exemplo.com"),
        ("auth_localstorage_key", "Chave do token no localStorage (opcional)", "Usada ao baixar PDFs."),
    ],
}
LISTS = {
    "Nomes": [("title_selectors", "Seletores html e css do nome", "Um por linha, em ordem de prioridade.", 8)],
    "Filtros de URL": [
        ("url_include", "Incluir", "Regex ou texto, um por linha.", 5),
        ("url_exclude", "Excluir", "Regex ou texto, um por linha.", 8),
    ],
    "Sites": [
        ("allow_hosts", "Permitidos", "Um por linha. Vazio: todos.", 5),
        ("block_hosts", "Bloqueados", "Um por linha.", 8),
    ],
}
FLAGS = [
    ("only_master_hls", "Capturar somente /master.m3u8"),
    ("capture_pdfs", "Capturar PDFs"),
    ("capture_embeds", "Capturar vídeos incorporados (Vimeo e YouTube)"),
]


class FilterEditorDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, name: str, cfg: dict[str, Any],
                 on_save: Callable[[dict[str, Any]], None]) -> None:
        super().__init__(parent)
        self.title(f"Site: {name}")
        self.configure(bg=theme.BG)
        self.transient(parent)
        self.on_save = on_save
        self.entries: dict[str, ttk.Entry] = {}
        self.texts: dict[str, tk.Text] = {}
        self.flags: dict[str, tk.BooleanVar] = {}

        footer = ttk.Frame(self, padding=(16, 8, 16, 14))
        footer.pack(side="bottom", fill="x")
        self.save_button = ttk.Button(footer, text="Salvar", style="Accent.TButton", command=self.save)
        self.save_button.pack(side="right")
        ttk.Button(footer, text="Cancelar", command=self.cancel).pack(side="right", padx=8)
        self.error = ttk.Label(footer, style="Error.TLabel", wraplength=340)
        self.error.pack(side="left", fill="x")

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(14, 0))

        general = self._tab("Geral")
        for key, label, hint in ENTRIES["Geral"]:
            ttk.Label(general, text=label).pack(anchor="w", pady=(8, 2))
            entry = ttk.Entry(general)
            entry.insert(0, cfg.get(key, ""))
            entry.pack(fill="x")
            ttk.Label(general, text=hint, style="Muted.TLabel").pack(anchor="w")
            self.entries[key] = entry
        for key, label in FLAGS:
            self.flags[key] = tk.BooleanVar(value=bool(cfg.get(key, True)))
            ttk.Checkbutton(general, text=label, variable=self.flags[key]).pack(anchor="w", pady=(10, 0))

        for tab_name, fields in LISTS.items():
            tab = self._tab(tab_name)
            for key, label, hint, height in fields:
                ttk.Label(tab, text=label).pack(anchor="w", pady=(8, 0))
                ttk.Label(tab, text=hint, style="Muted.TLabel").pack(anchor="w", pady=(0, 3))
                box = theme.text_box(tab, height)
                box.insert("1.0", "\n".join(cfg.get(key) or []))
                box.edit_reset()
                box.pack(fill="both", expand=True)
                self.texts[key] = box

        self.initial = self.values()
        self.bind("<Escape>", lambda _e: self.cancel())
        self.bind("<Control-s>", lambda _e: self.save())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.update_idletasks()
        width, height = max(560, self.winfo_reqwidth()), self.winfo_reqheight()
        height = min(height, self.winfo_screenheight() - 80)
        self.geometry(f"{width}x{height}")
        self.minsize(480, 420)
        self.entries["start_url"].focus_set()
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass

    def _tab(self, title: str) -> ttk.Frame:
        frame = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(frame, text=title)
        return frame

    def values(self) -> dict[str, Any]:
        data: dict[str, Any] = {k: e.get().strip() for k, e in self.entries.items()}
        for key, box in self.texts.items():
            data[key] = [ln.strip() for ln in box.get("1.0", "end").splitlines() if ln.strip()]
        data.update({k: v.get() for k, v in self.flags.items()})
        return data

    @staticmethod
    def validate(data: dict[str, Any]) -> str:
        for key, label in (("start_url", "Página inicial"), ("referer", "Referer"), ("origin", "Origin")):
            value = data[key]
            if value and (urlparse(value).scheme not in ("http", "https") or not urlparse(value).netloc):
                return f"{label}: use um endereço completo, começando com https://"
        for key, label in (("url_include", "Incluir"), ("url_exclude", "Excluir")):
            for pattern in data[key]:
                try:
                    re.compile(pattern)
                except re.error as exc:
                    return f"{label}: regex inválida “{pattern}” ({exc.msg})"
        return ""

    def save(self) -> None:
        data = self.values()
        problem = self.validate(data)
        if problem:
            self.error.configure(text=problem)
            return
        self.on_save(data)
        self.destroy()

    def cancel(self) -> None:
        if self.values() != self.initial and not messagebox.askyesno(
            "Descartar alterações", "Descartar as alterações deste perfil?", parent=self
        ):
            return
        self.destroy()
