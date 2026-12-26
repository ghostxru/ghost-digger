from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from ..core.store import DONE, FAILED, QUEUED, RUNNING, Capture
from . import theme

COLUMNS = [  # id, título, largura, mínima, alinhamento
    ("seq", "#", 48, 40, "center"),
    ("kind", "Tipo", 78, 60, "center"),
    ("title", "Nome", 280, 140, "w"),
    ("folder", "Pasta", 130, 80, "w"),
    ("status", "Status", 120, 100, "w"),
]
EDITABLE = {"seq", "title"}


class CaptureTable(ttk.Frame):
    def __init__(self, parent: tk.Misc, on_edit: Callable[[str, str, str], None]) -> None:
        super().__init__(parent, style="Panel.TFrame")
        self.on_edit = on_edit
        self.editor: ttk.Entry | None = None
        self.tree = ttk.Treeview(self, columns=[c[0] for c in COLUMNS], show="headings",
                                 selectmode="extended", height=6)
        for col, text, width, minimum, anchor in COLUMNS:
            self.tree.heading(col, text=text, anchor=anchor)
            self.tree.column(col, width=width, minwidth=minimum, anchor=anchor, stretch=col == "title")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self._yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        for tag, color in ((DONE, theme.OK), (FAILED, theme.ERROR), (RUNNING, theme.WARN), (QUEUED, theme.WARN)):
            self.tree.tag_configure(tag, foreground=color)

        self.empty = tk.Label(self.tree, bg=theme.FIELD, fg=theme.MUTED, justify="center")
        self.tree.bind("<Double-1>", self._on_double_click)
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<Configure>"):
            self.tree.bind(event, lambda _e: self.close_editor(save=True), add="+")

    def _yview(self, *args: str) -> None:
        self.close_editor(save=True)
        self.tree.yview(*args)

    def render(self, items: list[Capture], folder_label: Callable, empty_text: str) -> None:
        wanted = [c.iid for c in items]
        for iid in self.tree.get_children():
            if iid not in wanted:
                self.tree.delete(iid)
        for pos, c in enumerate(items):
            status = f"{c.status} {c.detail}" if c.status == RUNNING and c.detail else c.status
            values = (f"{c.seq:02d}", c.kind, c.title, folder_label(c.out_dir), status)
            if self.tree.exists(c.iid):
                self.tree.item(c.iid, values=values, tags=(c.status,))
                if self.tree.index(c.iid) != pos:
                    self.tree.move(c.iid, "", pos)
            else:
                self.tree.insert("", pos, iid=c.iid, values=values, tags=(c.status,))
        if items:
            self.empty.place_forget()
        else:
            self.empty.configure(text=empty_text)
            self.empty.place(relx=0.5, rely=0.5, anchor="center")

    def selected(self) -> list[str]:
        return list(self.tree.selection())

    def select(self, iids: list[str]) -> None:
        self.tree.selection_set(iids)
        if iids:
            self.tree.focus(iids[0])
            self.tree.see(iids[0])

    def _on_double_click(self, event: tk.Event) -> None:
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        column = COLUMNS[int(self.tree.identify_column(event.x)[1:]) - 1][0]
        if column in EDITABLE:
            self.edit(self.tree.identify_row(event.y), column)

    def edit(self, iid: str, column: str) -> None:
        self.close_editor(save=True)
        self.tree.see(iid)
        self.tree.update_idletasks()
        box = self.tree.bbox(iid, column)
        if not box:
            return
        x, y, width, height = box
        entry = ttk.Entry(self.tree)
        entry.insert(0, self.tree.set(iid, column))
        entry.select_range(0, "end")
        entry.place(x=x, y=y, width=width, height=height)
        entry.focus_set()
        entry.target = (iid, column)  # type: ignore[attr-defined]
        entry.bind("<Return>", lambda _e: self._finish(True))
        entry.bind("<FocusOut>", lambda _e: self._finish(True, refocus=False))
        entry.bind("<Escape>", lambda _e: self._finish(False))
        self.editor = entry

    def close_editor(self, save: bool) -> None:
        self._finish(save, refocus=False)

    def _finish(self, save: bool, refocus: bool = True) -> str:
        entry, self.editor = self.editor, None
        if entry is None:
            return "break"
        iid, column = entry.target  # type: ignore[attr-defined]
        value = entry.get().strip()
        entry.destroy()
        if refocus:
            self.tree.focus_set()
        if save and value:
            self.on_edit(iid, column, value)
        return "break"
