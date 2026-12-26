"""Cores, fontes e estilos ttk em um só lugar."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG, PANEL, FIELD, BORDER = "#0f1512", "#16201b", "#1d2a23", "#2f4238"
FG, MUTED = "#e5efe9", "#9db4a9"
ACCENT, ACCENT_HOVER, SELECT = "#2e8b57", "#37a267", "#2d5c44"
OK, WARN, ERROR = "#7fd4a1", "#e8c36a", "#ff9c94"


def apply(root: tk.Tk) -> None:
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(size=10)
    base = tkfont.nametofont("TkDefaultFont")
    bold = base.copy()
    bold.configure(weight="bold")
    root._bold_font = bold  # type: ignore[attr-defined]  # evita coleta de lixo
    row = base.metrics("linespace") + 12  # acompanha a escala de tela

    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECT)

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD, bordercolor=BORDER,
                lightcolor=BORDER, darkcolor=BORDER, focuscolor=OK, troughcolor=BG, insertcolor=FG)
    s.configure("Panel.TFrame", background=PANEL)
    s.configure("Panel.TLabel", background=PANEL)
    s.configure("Title.TLabel", background=PANEL, font=bold)
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
    s.configure("Error.TLabel", foreground=ERROR)
    s.configure("TButton", background=FIELD, padding=(10, 5), width=0)
    s.map("TButton", background=[("disabled", PANEL), ("active", BORDER)],
          foreground=[("disabled", "#5f746a")])
    s.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", font=bold)
    s.map("Accent.TButton", background=[("disabled", PANEL), ("active", ACCENT_HOVER)],
          foreground=[("disabled", "#5f746a")])
    s.configure("TMenubutton", background=FIELD, padding=(10, 5), arrowcolor=FG, width=0)
    s.map("TMenubutton", background=[("active", BORDER)])
    s.configure("TCheckbutton", indicatorbackground=FIELD, indicatorforeground=OK)
    s.map("TCheckbutton", background=[("active", BG)], indicatorbackground=[("selected", FIELD)])
    for name in ("TEntry", "TCombobox"):
        s.configure(name, fieldbackground=FIELD, foreground=FG, padding=5, arrowcolor=FG)
        s.map(name, fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)],
              bordercolor=[("focus", OK)])
    s.configure("Treeview", background=FIELD, fieldbackground=FIELD, rowheight=row, borderwidth=0)
    s.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", "#ffffff")])
    s.configure("Treeview.Heading", background=PANEL, foreground=MUTED, relief="flat", padding=(6, 5))
    s.map("Treeview.Heading", background=[("active", BORDER)])
    s.configure("TNotebook", background=BG, borderwidth=0)
    s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(14, 6))
    s.map("TNotebook.Tab", background=[("selected", FIELD)], foreground=[("selected", FG)])
    s.configure("TScrollbar", background=BORDER, arrowcolor=MUTED, troughcolor=PANEL, gripcount=0)
    s.map("TScrollbar", background=[("disabled", PANEL), ("active", SELECT)],
          arrowcolor=[("disabled", PANEL)])


def menu(parent: tk.Misc) -> tk.Menu:
    return tk.Menu(parent, tearoff=False, bg=FIELD, fg=FG, activebackground=SELECT,
                   activeforeground="#ffffff", disabledforeground="#5f746a", relief="flat")


def text_box(parent: tk.Misc, height: int) -> tk.Text:
    return tk.Text(parent, height=height, width=40, bg=FIELD, fg=FG, insertbackground=FG, relief="flat",
                   highlightthickness=1, highlightbackground=BORDER, highlightcolor=OK,
                   font="TkTextFont", undo=True, padx=6, pady=4, wrap="none")
