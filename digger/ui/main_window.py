from __future__ import annotations

import copy
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from typing import Any

from ..config import DEFAULT_PROFILE, DOWNLOAD_DIR, Profile, save_profiles
from ..core.downloader import Job
from ..core.media import is_useful_title, sanitize_filename
from ..core.store import CAPTURED, DONE, FAILED, QUEUED, Capture, CaptureStore
from . import theme
from .capture_table import CaptureTable
from .filters_dialog import FilterEditorDialog
from .folder_panel import FolderPanel

EMPTY = ("Nenhuma captura ainda\n\n1. Faça login no site na janela do navegador\n"
         "2. Abra a aula ou o material\n3. Os vídeos e PDFs aparecem aqui")


def open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class MainWindow:
    def __init__(
        self, profiles: dict[str, Profile], active: str, config_queue: queue.Queue,
        events: queue.Queue, video_jobs: queue.Queue, pdf_jobs: queue.Queue, stop: threading.Event,
    ) -> None:
        self.profiles = profiles
        self.active = active
        self.config_queue = config_queue
        self.events = events
        self.video_jobs = video_jobs
        self.pdf_jobs = pdf_jobs
        self.stop = stop
        self.store = CaptureStore()
        self.browser_alive = True

        self.root = tk.Tk()
        self.root.title("ghost-digger")
        theme.apply(self.root)

        self.profile_var = tk.StringVar(value=active)
        self.search_var = tk.StringVar()
        self.page_var = tk.StringVar(value="Abrindo o navegador…")
        self.message_var = tk.StringVar(value="Pronto.")
        self.count_var = tk.StringVar()
        self.topmost_var = tk.BooleanVar(value=False)

        self._build()
        self._bind_shortcuts()
        width = min(1120, self.root.winfo_screenwidth() - 40)
        height = min(640, self.root.winfo_screenheight() - 80)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(820, 480)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<FocusIn>", lambda e: e.widget is self.root and self.folders.reload(), add="+")
        self.refresh()
        self.push_config()
        self.root.after(200, self.poll_events)

    # ---------- construção ----------
    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Perfil").pack(side="left")
        self.profile_combo = ttk.Combobox(top, textvariable=self.profile_var, values=list(self.profiles),
                                          width=18, state="readonly")
        self.profile_combo.pack(side="left", padx=(6, 6))
        self.profile_combo.bind("<<ComboboxSelected>>", self.on_profile_changed)
        ttk.Button(top, text="Configurar…", command=self.open_filters).pack(side="left")
        ttk.Button(top, text="Nova Plataforma…", command=self.new_profile).pack(side="left", padx=6)
        ttk.Button(top, text="Abrir pasta", command=self.open_folder).pack(side="right")
        ttk.Checkbutton(top, text="Sobrepor Janela", variable=self.topmost_var,
                        command=lambda: self.root.attributes("-topmost", self.topmost_var.get())
                        ).pack(side="right", padx=12)

        nav = ttk.Frame(self.root, padding=(12, 2, 12, 8))
        nav.pack(fill="x")
        ttk.Label(nav, text="Navegador").pack(side="left")
        self.home_button = ttk.Button(nav, text="Página inicial", command=lambda: self.push_config(True))
        self.home_button.pack(side="right")
        ttk.Entry(nav, textvariable=self.page_var, state="readonly").pack(side="left", fill="x", expand=True, padx=6)

        # rodapé antes do corpo: continua visível quando a janela encolhe
        footer = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        footer.pack(side="bottom", fill="x")
        ttk.Label(footer, textvariable=self.count_var, style="Muted.TLabel").pack(side="right")
        ttk.Label(footer, textvariable=self.message_var).pack(side="left")

        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.folders = FolderPanel(body, DOWNLOAD_DIR, self.on_base_change, self.open_file)
        right = ttk.Frame(body, style="Panel.TFrame", padding=10)
        body.add(self.folders, weight=0)
        body.add(right, weight=1)

        # janela larga: mais espaço para os nomes dos arquivos. Só muda ao cruzar o limite,
        # para respeitar a largura que o usuário ajustar arrastando a divisória.
        wide: list[bool | None] = [None]

        def fit_panel(event: tk.Event) -> None:
            is_wide = event.width >= 970
            if is_wide != wide[0]:
                wide[0] = is_wide
                body.after_idle(lambda: body.sashpos(0, 300 if is_wide else 205))

        body.bind("<Configure>", fit_panel)

        head = ttk.Frame(right, style="Panel.TFrame")
        head.pack(fill="x", pady=(0, 6))
        ttk.Label(head, text="Capturas", style="Title.TLabel").pack(side="left")
        self.search = ttk.Entry(head, textvariable=self.search_var, width=22)
        self.search.pack(side="right")
        ttk.Label(head, text="Filtrar", style="PanelMuted.TLabel").pack(side="right", padx=6)
        ttk.Label(head, text="Duplo clique edita",
                  style="PanelMuted.TLabel").pack(side="left", padx=10)
        self.search_var.trace_add("write", lambda *_: self.refresh())

        actions = ttk.Frame(right, style="Panel.TFrame")
        actions.pack(side="bottom", fill="x", pady=(8, 0))
        more = ttk.Menubutton(actions, text="Mais")
        more.pack(side="right")
        self.more_menu = theme.menu(more)
        more["menu"] = self.more_menu

        self.download_button = ttk.Button(actions, style="Accent.TButton", command=self.download)
        self.download_button.pack(side="left")
        self.move_button = ttk.Button(actions, text="Mover para pasta", command=self.move)
        self.move_button.pack(side="left", padx=6)
        self.rename_button = ttk.Button(actions, text="Renomear", command=lambda: self.edit_selected("title"))
        self.rename_button.pack(side="left")
        self.remove_button = ttk.Button(actions, text="Remover", command=self.remove)
        self.remove_button.pack(side="left", padx=6)
        # detalhe do item: endereço, arquivo salvo ou motivo da falha
        self.detail = ttk.Label(right, style="PanelMuted.TLabel", anchor="w", width=1)
        self.detail.pack(side="bottom", fill="x", pady=(6, 0))

        self.table = CaptureTable(right, self.on_edit)
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<<TreeviewSelect>>", lambda _e: self.update_actions())
        self.table.tree.bind("<Button-3>", self.context_menu)
        if sys.platform == "darwin":
            self.table.tree.bind("<Button-2>", self.context_menu)

        self.context = theme.menu(self.root)
        for target in (self.more_menu, self.context):
            target.add_command(label="Copiar URL", accelerator="Ctrl+C", command=self.copy_url)
            target.add_command(label="Editar número", command=lambda: self.edit_selected("seq"))
            target.add_command(label="Renumerar tudo", command=self.reindex)
            target.add_command(label="Selecionar tudo", accelerator="Ctrl+A", command=self.select_all)
            target.add_command(label="Desfazer remoção", accelerator="Ctrl+Z", command=self.undo)
        self.context.insert_command(0, label="Baixar", accelerator="Enter", command=self.download)
        self.context.insert_command(1, label="Renomear", accelerator="F2",
                                    command=lambda: self.edit_selected("title"))
        self.context.insert_command(2, label="Remover", accelerator="Del", command=self.remove)
        self.context.insert_separator(3)

    def _bind_shortcuts(self) -> None:
        tree = self.table.tree
        for sequence, action in (
            ("<Delete>", self.remove), ("<F2>", lambda: self.edit_selected("title")),
            ("<Return>", self.download), ("<Control-a>", self.select_all),
            ("<Control-c>", self.copy_url), ("<Control-z>", self.undo),
        ):
            tree.bind(sequence, lambda _e, run=action: (run(), "break")[1])
        self.root.bind("<Control-f>", lambda _e: self.search.focus_set())
        self.search.bind("<Escape>", lambda _e: self.search_var.set(""))

    # ---------- estado da tela ----------
    def visible(self) -> list[Capture]:
        term = self.search_var.get().strip().lower()
        return [c for c in self.store.all()
                if not term or term in f"{c.title} {c.kind} {c.status} {self.folders.label(c.out_dir)}".lower()]

    def refresh(self) -> None:
        empty = "Nada corresponde ao filtro." if len(self.store) else EMPTY
        self.table.render(self.visible(), self.folders.label, empty)
        self.update_actions()

    def chosen(self) -> list[Capture]:
        return [self.store.items[i] for i in self.table.selected() if i in self.store.items]

    def update_actions(self) -> None:
        chosen = self.chosen()
        ready = [c for c in chosen if not c.busy]
        self.download_button.configure(text=f"Baixar ({len(ready)})" if ready else "Baixar")
        for button, enabled in ((self.download_button, ready), (self.move_button, ready),
                                (self.remove_button, ready), (self.rename_button, len(chosen) == 1 and ready)):
            button.state(["!disabled"] if enabled else ["disabled"])

        items = self.store.all()
        done = sum(c.status == DONE for c in items)
        failed = sum(c.status == FAILED for c in items)
        active = sum(c.busy for c in items)
        self.count_var.set(f"{len(items)} capturas   {active} na fila   {done} concluídas   {failed} falhas")

        text = ""
        if len(chosen) == 1:
            c = chosen[0]
            if c.status == FAILED:
                text = f"Falhou: {c.detail}"
            elif c.status == DONE:
                text = f"Salvo em {c.detail}"
            else:
                text = c.url
        elif chosen:
            text = f"{len(chosen)} itens selecionados"
        limit = max(30, self.detail.winfo_width() // 8)
        self.detail.configure(text=text if len(text) <= limit else text[: limit - 1] + "…",
                              style="Error.TLabel" if text.startswith("Falhou") else "PanelMuted.TLabel")

    def say(self, text: str) -> None:
        self.message_var.set(text if len(text) <= 110 else text[:109] + "…")

    # ---------- perfis ----------
    def push_config(self, navigate: bool = False) -> None:
        self.config_queue.put({"cfg": dict(self.profiles[self.active]), "navigate": navigate})

    def on_profile_changed(self, _event: Any = None) -> None:
        self.active = self.profile_var.get()
        self.push_config()
        self.say(f"Perfil ativo: {self.active}. Use “Página inicial” para abrir o site do perfil.")

    def open_filters(self, name: str | None = None) -> None:
        name = name or self.active
        base = self.profiles.get(name) or self.profiles.get(DEFAULT_PROFILE) or self.profiles[self.active]

        def save(updated: dict[str, Any]) -> None:
            self.profiles[name] = {**copy.deepcopy(base), **updated}
            try:
                save_profiles(self.profiles)
            except OSError as exc:
                messagebox.showerror("Perfil não salvo", str(exc), parent=self.root)
                return
            self.active = name
            self.profile_var.set(name)
            self.profile_combo["values"] = list(self.profiles)
            self.push_config()
            self.say(f"Perfil “{name}” salvo.")

        FilterEditorDialog(self.root, name, base, save)

    def new_profile(self) -> None:
        raw = simpledialog.askstring("Novo Site", "Nome da plataforma (ex.: curso-x):", parent=self.root)
        slug = sanitize_filename(raw or "", fallback="").lower().replace(" ", "-")
        if slug:
            self.open_filters(slug)

    # ---------- ações ----------
    def open_folder(self) -> None:
        try:
            open_path(self.folders.selected())
        except OSError as exc:
            self.say(f"Não foi possível abrir a pasta: {exc}")

    def open_file(self, path: Path) -> None:
        try:
            open_path(path)
        except OSError as exc:
            self.say(f"Não foi possível abrir o arquivo: {exc}")

    def on_base_change(self) -> None:
        moved = 0
        for c in self.store.all():
            if c.status == CAPTURED:
                c.out_dir = self.folders.root_dir
                moved += 1
        self.say(f"Pasta base alterada. {moved} capturas pendentes apontam para ela.")
        self.refresh()

    def on_edit(self, iid: str, column: str, value: str) -> None:
        if iid not in self.store.items:
            return
        if column == "title":
            self.store.rename(iid, value)
        elif digits := re.sub(r"\D+", "", value):
            self.store.set_seq(iid, int(digits))
        self.refresh()

    def edit_selected(self, column: str) -> None:
        chosen = [c for c in self.chosen() if not c.busy]
        if chosen:
            self.table.edit(chosen[0].iid, column)

    def move(self) -> None:
        chosen = [c for c in self.chosen() if not c.busy]
        if not chosen:
            return
        folder = self.folders.selected()
        for c in chosen:
            c.out_dir = folder
        self.say(f"{len(chosen)} item(ns) movidos para {self.folders.label(folder)}.")
        self.refresh()

    def remove(self) -> None:
        count = self.store.remove(self.table.selected())
        if count:
            self.say(f"{count} item(ns) removidos. Ctrl+Z desfaz.")
            self.refresh()

    def undo(self) -> None:
        restored = self.store.undo_remove()
        if restored:
            self.search_var.set("")
            self.refresh()
            self.table.select(restored)
            self.say(f"{len(restored)} item(ns) restaurados.")

    def reindex(self) -> None:
        if any(c.busy for c in self.store.all()):
            self.say("Aguarde os downloads terminarem para renumerar.")
            return
        self.store.reindex()
        self.refresh()
        self.say("Itens renumerados.")

    def select_all(self) -> None:
        self.table.select([c.iid for c in self.visible()])

    def copy_url(self) -> None:
        urls = [c.url for c in self.chosen()]
        if urls:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(urls))
            self.say(f"{len(urls)} URL(s) copiadas.")

    def context_menu(self, event: tk.Event) -> None:
        row = self.table.tree.identify_row(event.y)
        if not row:
            return
        if row not in self.table.selected():
            self.table.select([row])
        self.table.tree.focus_set()
        self.context.tk_popup(event.x_root, event.y_root)

    def download(self) -> None:
        chosen = sorted((c for c in self.chosen() if not c.busy), key=lambda c: c.seq)
        if not chosen:
            return
        if any(c.status == DONE for c in chosen) and not messagebox.askyesno(
            "Baixar novamente", "Há itens já concluídos na seleção. Baixar de novo?", parent=self.root
        ):
            chosen = [c for c in chosen if c.status != DONE]
        cfg = self.profiles[self.active]
        queued = 0
        for c in chosen:
            if c.is_pdf and not self.browser_alive:
                c.status, c.detail = FAILED, "O navegador está fechado. Reabra o programa para baixar PDFs."
                continue
            referer = cfg.get("referer") or c.page_url
            job = Job(iid=c.iid, seq=c.seq, url=c.url, title=c.title, out_dir=c.out_dir,
                      referer=referer if referer.startswith("http") else "",
                      origin=cfg.get("origin") or "", token_key=cfg.get("auth_localstorage_key") or "")
            c.status, c.detail = QUEUED, ""
            (self.pdf_jobs if c.is_pdf else self.video_jobs).put(job)
            queued += 1
        if queued:
            self.say(f"{queued} item(ns) na fila.")
        self.refresh()

    # ---------- eventos das threads ----------
    def handle(self, ev: dict[str, Any]) -> bool:
        """Aplica um evento. Retorna True se a tela precisa ser redesenhada."""
        kind = ev.get("type")
        if kind == "media":
            item, _new = self.store.add_event(ev, self.folders.selected())
            return item is not None
        if kind == "page_url":
            self.page_var.set(ev["url"])
            title = (ev.get("title") or "").strip()
            if is_useful_title(title):
                return self.store.title_latest_placeholder(title, bool(ev.get("from_iframe"))) is not None
        elif kind == "item_status":
            item = self.store.items.get(ev["iid"])
            if item:
                item.status, item.detail = ev["status"], ev.get("detail", "")
                if item.status == DONE:
                    self.folders.reload()  # o arquivo novo aparece na árvore
                    self.say(f"Concluído: {Path(item.detail).name}")
                elif item.status == FAILED:
                    self.folders.reload()
                    self.say(f"Falha em “{item.title}”. Selecione o item para ver o motivo.")
                return True
        elif kind == "status":
            self.say(ev["text"])
        elif kind == "browser_closed":
            self.browser_alive = False
            self.home_button.state(["disabled"])
            self.page_var.set("Navegador desconectado. Feche e abra o programa para continuar.")
            self.say(ev.get("detail") or "Navegador desconectado.")
            for c in self.store.all():
                if c.is_pdf and c.busy:
                    c.status, c.detail = FAILED, "O navegador foi fechado."
            return True
        return False

    def poll_events(self) -> None:
        dirty = False
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                break
            dirty = self.handle(ev) or dirty
        if dirty and self.table.editor is None:
            self.refresh()
        elif dirty:
            self.root.after(500, self.refresh)  # não redesenha no meio de uma edição
        if not self.stop.is_set():
            self.root.after(200, self.poll_events)

    def on_close(self) -> None:
        pending = sum(c.busy for c in self.store.all())
        if pending and not messagebox.askyesno(
            "Sair", f"Há {pending} download(s) em andamento. Sair e interromper?", parent=self.root
        ):
            return
        self.stop.set()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()