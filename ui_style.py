import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

BG = "#0A0E1A"
PANEL = "#12182B"
INSET = "#0B1020"
EDGE = "#253252"
TEXT = "#F1F5F9"
MUTED = "#94A3B8"
ACCENT = "#38BDF8"
ACCENT_ALT = "#818CF8"
SUCCESS = "#34D399"
WARN = "#FBBF24"
DANGER = "#FB7185"
CHROME = BG
CHROME_TEXT = TEXT
FOCUS = "#7DD3FC"
HERO = "#0F1629"
ASSETS = Path(__file__).resolve().parent / "assets"


def _toggle_style(root, style):
    if "Toggle.indicator" not in style.element_names():
        images = []
        for track, knob, checked in (
            ("#26334D", "#94A3B8", False),
            (ACCENT, "#082032", True),
            ("#1D263B", "#64748B", False),
        ):
            image = Image.new("RGBA", (76, 44))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((0, 2, 75, 41), radius=20, fill=track)
            left = 42 if checked else 6
            draw.ellipse((left, 8, left + 28, 36), fill=knob)
            images.append(ImageTk.PhotoImage(image.resize((38, 22), Image.Resampling.LANCZOS), master=root))
        root._secondbuild_toggle_images = images
        off, on, disabled = images
        style.element_create("Toggle.indicator", "image", off, ("disabled", disabled), ("selected", on))
    style.layout("Toggle.TCheckbutton", [
        ("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Checkbutton.focus", {"sticky": "nswe", "children": [
                ("Toggle.indicator", {"side": "right", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "w"}),
            ]}),
        ]}),
    ])
    style.configure("Toggle.TCheckbutton", background=PANEL, foreground=TEXT,
                    focuscolor=FOCUS, padding=(2, 7))
    style.map("Toggle.TCheckbutton", background=[("active", "#1A233A")],
              foreground=[("disabled", MUTED)])


def theme(root):
    root.configure(background=BG)
    try:
        root.iconbitmap(default=str(ASSETS / "secondbuild.ico"))
    except tk.TclError:
        pass

    style = ttk.Style(root)
    style.theme_use("clam")
    regular = ("Segoe UI", 10)
    bold = ("Segoe UI", 10, "bold")
    style.configure(".", font=regular, background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Border.TFrame", background=EDGE)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Chrome.TFrame", background=CHROME)
    style.configure("Hero.TFrame", background=HERO)
    style.configure("Chrome.TLabel", background=CHROME, foreground=CHROME_TEXT)
    style.configure("Title.Chrome.TLabel", font=("Segoe UI Semibold", 20))
    style.configure("Tagline.Chrome.TLabel", background=CHROME, foreground=ACCENT,
                    font=("Segoe UI Semibold", 9))
    style.configure("Hero.TLabel", background=HERO, foreground=TEXT)
    style.configure("HeroTitle.Hero.TLabel", font=("Segoe UI Semibold", 29))
    style.configure("HeroMuted.Hero.TLabel", foreground=MUTED)
    style.configure("HeroPill.Hero.TLabel", background="#16233E", foreground=ACCENT,
                    font=("Segoe UI Semibold", 9), padding=(10, 4))
    style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    style.configure("Value.Panel.TLabel", font=bold)
    style.configure("Muted.Panel.TLabel", foreground=MUTED)
    style.configure("Quiet.TLabel", foreground=MUTED)
    style.configure("Status.TLabel", foreground=MUTED)
    style.configure("Workspace.TLabel", font=("Segoe UI", 19, "bold"))
    style.configure("Section.Panel.TLabel", font=("Segoe UI", 14, "bold"))
    style.configure("Review.Panel.TLabel", font=("Segoe UI", 17, "bold"))

    style.configure("TButton", padding=(12, 9), relief="flat", borderwidth=1, focusthickness=0)
    button_colors = (
        ("TButton", "#1A243C", TEXT, EDGE, "#243252", "#2D3D63", "#12192B", "#64748B", FOCUS),
        ("Primary.TButton", ACCENT, "#061523", ACCENT, "#7DD3FC", "#0EA5E9", "#1B263B", MUTED, "#BAE6FD"),
        ("Chrome.TButton", "#162036", CHROME_TEXT, EDGE, "#21304F", "#2B3D63", CHROME, MUTED, FOCUS),
        ("Drop.TButton", ACCENT, "#061523", ACCENT, "#7DD3FC", "#0EA5E9", INSET, MUTED, "#BAE6FD"),
        ("Row.TButton", PANEL, ACCENT, PANEL, "#1D2842", "#253354", PANEL, MUTED, FOCUS),
    )
    for name, background, text, border, hover, pressed, disabled, muted, focus in button_colors:
        style.configure(name, background=background, foreground=text, bordercolor=border,
                        lightcolor=border, darkcolor=border, focuscolor=focus)
        style.map(name, background=[("disabled", disabled), ("pressed", pressed), ("active", hover)],
                  foreground=[("disabled", muted)],
                  bordercolor=[("focus", "!disabled", focus), ("disabled", EDGE)],
                  lightcolor=[("focus", "!disabled", focus), ("disabled", EDGE)],
                  darkcolor=[("focus", "!disabled", focus), ("disabled", EDGE)])
    style.configure("Primary.TButton", font=bold)
    style.configure("Row.TButton", padding=(9, 7))
    style.configure("Drop.TButton", font=bold, padding=(20, 14), anchor="center")
    style.configure("Panel.TCheckbutton", foreground=TEXT, background=PANEL, padding=(1, 6),
                    indicatorbackground=PANEL, indicatorforeground="#061523", focuscolor=FOCUS)
    style.map("Panel.TCheckbutton", background=[("active", PANEL)],
              indicatorbackground=[("selected", ACCENT), ("!selected", PANEL)],
              indicatorcolor=[("selected", ACCENT), ("!selected", PANEL)],
              foreground=[("disabled", MUTED)])
    _toggle_style(root, style)
    style.configure("TEntry", fieldbackground=INSET, foreground=TEXT, bordercolor=EDGE,
                    lightcolor=EDGE, darkcolor=EDGE, insertcolor=ACCENT, padding=(8, 7))
    style.map("TEntry", fieldbackground=[("disabled", INSET)],
              bordercolor=[("focus", FOCUS)], lightcolor=[("focus", FOCUS)], darkcolor=[("focus", FOCUS)])
    style.configure("TCombobox", fieldbackground=PANEL, foreground=TEXT,
                    background=PANEL, bordercolor=EDGE, arrowcolor=TEXT, padding=(6, 5))
    style.map("TCombobox", fieldbackground=[("disabled", INSET), ("readonly", PANEL)],
              foreground=[("disabled", MUTED)], bordercolor=[("focus", FOCUS)],
              selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", "#1E3A5F")
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    style.configure("TNotebook", borderwidth=1, bordercolor=EDGE, background=BG,
                    lightcolor=EDGE, darkcolor=EDGE, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background="#151E34", foreground=MUTED, bordercolor=EDGE,
                    lightcolor=EDGE, darkcolor=EDGE, focuscolor=FOCUS, padding=(16, 9))
    style.map("TNotebook.Tab", background=[("selected", PANEL), ("active", "#1D2A46")],
              foreground=[("selected", ACCENT)], bordercolor=[("focus", FOCUS)])
    style.configure("Vertical.TScrollbar", background=EDGE, troughcolor=INSET,
                    bordercolor=INSET, lightcolor=EDGE, darkcolor=EDGE, arrowcolor=MUTED)
    style.map("Vertical.TScrollbar", background=[("active", "#3D517D")])
    style.configure("TSeparator", background=EDGE)
    style.configure("TProgressbar", background=ACCENT, troughcolor=EDGE, bordercolor=BG,
                    darkcolor=ACCENT, lightcolor=ACCENT, thickness=5)
