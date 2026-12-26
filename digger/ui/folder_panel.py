from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, simpledialog, ttk

from ..core.media import sanitize_filename
from . import theme

PARTIAL_SUFFIXES = (".part", ".ytdl", ".tmp")


def is_listable(path: Path) -> bool:
    name = path.name
    return not (name.startswith(".") or name.endswith(PARTIAL_SUFFIXES) or ".part-Frag" in name)


def list_dir(path: Path) -> tuple[list[Path], list[Path]]:
    """Retorna (subpastas, arquivos) visíveis, em ordem alfabética."""
    try:
        entries = sorted((p for p in path.iterdir() if is_listable(p)), key=lambda p: p.name.lower())
    except OSError:
        return [], []
    folders = [p for p in entries if p.is_dir() and not p.is_symlink()]
    return folders, [p for p in entries if p.is_file()]


class FolderPanel(ttk.Frame):
    def __init__(self, parent: tk.Misc, root_dir: Path, on_base_change: Callable[[], None],
                 on_open: Callable[[Path], None]) -> None:
        super().__init__(parent, style="Panel.TFrame", padding=10)
        self.root_dir = root_dir.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.on_base_change = on_base_change
        self.on_open = on_open
        self.paths: dict[str, Path] = {}
        self.closed: set[Path] = set()  # pastas que o usuário recolheu

        ttk.Label(self, text="Pastas e arquivos", style="Title.TLabel").pack(anchor="w", pady=(0, 6))
        buttons = ttk.Frame(self, style="Panel.TFrame")
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Nova pasta", command=self.add_folder).pack(fill="x")
        ttk.Button(buttons, text="Trocar pasta base…", command=self.pick_base).pack(fill="x", pady=(6, 0))
        self.target_label = ttk.Label(self, style="PanelMuted.TLabel", width=1, anchor="w")
        self.target_label.pack(side="bottom", fill="x", pady=(6, 0))
        box = ttk.Frame(self, style="Panel.TFrame")
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, show="tree", selectmode="browse", height=4)
        self.tree.column("#0", width=150)
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("file", foreground=theme.MUTED)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_target())
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Return>", lambda _e: self._open_selected())
        self.reload()

    def reload(self, select: Path | None = None) -> None:
        target = select or self._selected_path() or self.root_dir
        self.closed = {path for node, path in self.paths.items()
                       if path.is_dir() and not self.tree.item(node, "open")}
        scroll_position = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        self.paths.clear()

        def insert(parent: str, path: Path, text: str, **options: object) -> str:
            node = self.tree.insert(parent, "end", text=text, **options)
            self.paths[node] = path
            if path == target:
                self.tree.selection_set(node)
            return node

        def add(parent: str, path: Path) -> None:
            node = insert(parent, path, f"📁 {path.name or path}", open=path not in self.closed)
            folders, files = list_dir(path)
            for child in folders:
                add(node, child)
            for file in files:
                insert(node, file, file.name, tags=("file",))

        add("", self.root_dir)
        if not self.tree.selection():
            self.tree.selection_set(self.tree.get_children()[0])
        self.tree.update_idletasks()
        self.tree.yview_moveto(scroll_position)
        if select:
            self.tree.see(self.tree.selection()[0])
        self._show_target()

    def _selected_path(self) -> Path | None:
        sel = self.tree.selection()
        return self.paths.get(sel[0]) if sel else None

    def _show_target(self) -> None:
        folder = self.selected()
        name = self.root_dir.name if folder == self.root_dir else folder.name
        self.target_label.configure(text=f"Destino: {name}")

    def _on_double_click(self, event: tk.Event) -> str | None:
        path = self.paths.get(self.tree.identify_row(event.y))
        if path and path.is_file():
            self.on_open(path)
            return "break"
        return None

    def _open_selected(self) -> None:
        path = self._selected_path()
        if path and path.exists():
            self.on_open(path)

    def selected(self) -> Path:
        """Pasta de destino atual."""
        path = self._selected_path()
        if path is None:
            return self.root_dir
        return path if path.is_dir() else path.parent

    def label(self, path: Path) -> str:
        if path == self.root_dir:
            return "(pasta base)"
        try:
            return str(path.relative_to(self.root_dir))
        except ValueError:
            return str(path)

    def add_folder(self) -> None:
        parent = self.selected()
        name = simpledialog.askstring("Nova pasta", f"Nome da pasta dentro de “{parent.name}”:", parent=self)
        safe = sanitize_filename(name or "", fallback="")
        if safe:
            (parent / safe).mkdir(parents=True, exist_ok=True)
            self.reload(select=parent / safe)

    def pick_base(self) -> None:
        chosen = filedialog.askdirectory(initialdir=str(self.root_dir), parent=self)
        if chosen:
            self.root_dir = Path(chosen).resolve()
            self.reload(select=self.root_dir)
            self.on_base_change()