import tkinter as tk
from tkinter import ttk
from pathlib import Path

BG = "#101525"
PANEL = "#1A2237"
INSET = "#151D31"
EDGE = "#344057"
TEXT = "#F1F4FA"
MUTED = "#A8B6CF"
ACCENT = "#D5FC56"
ASSETS = Path(__file__).resolve().parent / "assets"


def theme(root):
    root.configure(background=BG)
    try:
        root.iconbitmap(default=str(ASSETS / "secondbuild.ico"))
    except tk.TclError:
        pass
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    style.configure("Muted.Panel.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Quiet.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Status.TLabel", foreground=ACCENT, font=("Segoe UI", 10, "bold"))
    style.configure("Title.TLabel", font=("Segoe UI", 21, "bold"))
    style.configure("Section.Panel.TLabel", background=PANEL, font=("Segoe UI", 14, "bold"))
    style.configure("TButton", background=PANEL, bordercolor=EDGE, foreground=TEXT,
                    lightcolor=PANEL, darkcolor=PANEL, padding=(10, 7))
    style.map("TButton", background=[("active", EDGE)], foreground=[("disabled", "#818DA6")])
    style.configure("Primary.TButton", background=ACCENT, foreground=BG, bordercolor=ACCENT,
                    lightcolor=ACCENT, darkcolor=ACCENT, font=("Segoe UI", 10, "bold"))
    style.map("Primary.TButton", background=[("disabled", EDGE), ("active", "#E4FF89")],
              foreground=[("disabled", MUTED), ("!disabled", BG)])
    style.configure("Panel.TCheckbutton", background=PANEL, foreground=MUTED,
                    indicatorbackground=INSET, indicatorforeground=BG, indicatorcolor=ACCENT)
    style.map("Panel.TCheckbutton", background=[("active", PANEL)],
              indicatorcolor=[("selected", ACCENT), ("!selected", INSET)])
    style.configure("TEntry", fieldbackground=INSET, foreground=TEXT, bordercolor=EDGE,
                    lightcolor=EDGE, darkcolor=EDGE, insertcolor=ACCENT, padding=5)
    style.map("TEntry", fieldbackground=[("disabled", PANEL)])
    style.configure("TCombobox", fieldbackground=INSET, foreground=TEXT,
                    background=PANEL, bordercolor=EDGE, arrowcolor=TEXT, padding=3)
    style.map("TCombobox", fieldbackground=[("readonly", INSET), ("disabled", PANEL)],
              foreground=[("disabled", MUTED), ("readonly", TEXT)],
              selectbackground=[("readonly", INSET)], selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", INSET)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", EDGE)
    style.configure("TNotebook", borderwidth=0, bordercolor=EDGE, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, bordercolor=EDGE,
                    lightcolor=EDGE, darkcolor=EDGE, padding=(15, 8))
    style.map("TNotebook.Tab", background=[("selected", EDGE)], foreground=[("selected", TEXT)])
    style.configure("TProgressbar", background=ACCENT, troughcolor=EDGE, bordercolor=BG,
                    darkcolor=ACCENT, lightcolor=ACCENT, thickness=5)
