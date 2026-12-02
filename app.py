import json
import os
import queue
import subprocess
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from sysconfig import get_platform
from tkinter import filedialog, ttk

import apk_analysis
import progress
import public_app
import release
import workbench

from ui_motion import GradientRule, HeroMotionCanvas, ShimmerBar, StatusPulse
from ui_style import ACCENT, ASSETS, EDGE, INSET, MUTED, TEXT, theme

class App(ttk.Frame):
    def __init__(self, root):
        theme(root)
        super().__init__(root, padding=(18, 14, 18, 10))
        self.pack(fill="both", expand=True)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        self.source = tk.StringVar()
        self.output = tk.StringVar(value=str(Path.home() / "SecondBuild Workspaces"))
        self.companions = tk.StringVar()
        self.symbol = tk.StringVar()
        status = ("Drag and drop unavailable. Use the file picker."
                  if getattr(root, "drag_drop_unavailable", False) else "Ready")
        self.status = tk.StringVar(value=status)
        self.online = tk.BooleanVar(value=True)
        self.public_search_url = ""
        self.workspace = None
        self.artifact = None
        self.busy = False
        self.events = queue.Queue()
        self.inputs = []

        self.create_header()
        self.create_intake()
        self.create_workspace()

        status_bar = ttk.Frame(self, padding=(0, 10, 0, 0))
        status_bar.grid(row=2, columnspan=2, sticky="ew")
        self.status_pulse = StatusPulse(status_bar, size=14)
        self.status_pulse.pack(side="left", padx=(0, 8))
        self.activity = ttk.Progressbar(status_bar, mode="indeterminate", length=120)
        self.shimmer = ShimmerBar(status_bar, width=150, height=6)
        ttk.Label(status_bar, textvariable=self.status, style="Status.TLabel").pack(side="left")
        for field in (self.source, self.output):
            field.trace_add("write", lambda *_: self.refresh())
        self.refresh()
        self.after(60, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda _: self.choose_if_ready())
        root.bind("<Control-Shift-O>", lambda _: None if self.busy else self.reopen())
        self.drop.focus_set()

    def create_header(self):
        header_wrap = ttk.Frame(self, style="Chrome.TFrame")
        header_wrap.grid(row=0, columnspan=2, sticky="ew", pady=(0, 14))
        header = ttk.Frame(header_wrap, padding=(2, 0, 2, 10), style="Chrome.TFrame")
        header.pack(fill="x")
        try:
            self.logo = tk.PhotoImage(file=str(ASSETS / "secondbuild-56.png"))
        except tk.TclError:
            self.logo = None
        if self.logo:
            ttk.Label(header, image=self.logo, style="Chrome.TLabel").pack(side="left", padx=(0, 12))
        identity = ttk.Frame(header, style="Chrome.TFrame")
        identity.pack(side="left")
        ttk.Label(identity, text="SecondBuild", style="Title.Chrome.TLabel").pack(anchor="w")
        ttk.Label(identity, text="Reference to Working App · APK · Gradle · Web · .NET",
                  style="Tagline.Chrome.TLabel").pack(anchor="w")
        tools = ttk.Frame(header, style="Chrome.TFrame")
        tools.pack(side="right")
        self.reopen_button = ttk.Button(tools, text="Open workspace", command=self.reopen, style="Chrome.TButton")
        self.reopen_button.pack(side="left", padx=(0, 8))
        self.watch_button = ttk.Button(tools, text="Watch agent run", command=self.watch_run, style="Chrome.TButton")
        self.watch_button.pack(side="left")
        self.header_rule = GradientRule(header_wrap, height=2)
        self.header_rule.pack(fill="x")

    def create_intake(self):
        card = ttk.Frame(self, padding=1, style="Border.TFrame")
        card.grid(row=1, column=0, sticky="new", padx=(0, 16))
        self.intake = ttk.Frame(card, padding=(16, 15), style="Panel.TFrame")
        self.intake.pack(fill="both", expand=True)
        self.intake.columnconfigure(0, weight=1)
        ttk.Label(self.intake, text="Workspace setup", style="Section.Panel.TLabel").grid(row=0, sticky="w")
        ttk.Label(self.intake, text="Application", style="Muted.Panel.TLabel").grid(
            row=1, sticky="w", pady=(15, 2))
        source = ttk.Frame(self.intake, style="Panel.TFrame")
        source.grid(row=2, sticky="ew")
        source.columnconfigure(0, weight=1, minsize=148)
        self.source_name = ttk.Label(source, style="Value.Panel.TLabel", width=16)
        self.source_name.grid(row=0, column=0, sticky="w")
        self.source_button = ttk.Button(source, text="Browse", command=self.choose_source, style="Row.TButton")
        self.source_button.grid(row=0, column=1, sticky="e")
        self.inputs.append(self.source_button)
        self.inspect_button = ttk.Button(self.intake, text="Inspect application",
                                         command=self.inspect_selected, style="Primary.TButton")
        self.inspect_button.grid(row=3, sticky="ew", pady=(5, 8))
        tk.Frame(self.intake, height=1, background=EDGE).grid(row=4, sticky="ew", pady=(10, 12))
        ttk.Label(self.intake, text="Workspace folder", style="Muted.Panel.TLabel").grid(row=5, sticky="w")
        location = ttk.Frame(self.intake, style="Panel.TFrame")
        location.grid(row=6, sticky="ew")
        location.columnconfigure(0, weight=1)
        self.output_name = ttk.Label(location, style="Value.Panel.TLabel", wraplength=158)
        self.output_name.grid(row=0, column=0, sticky="w")
        change = ttk.Button(location, text="Change", command=self.choose_output, style="Row.TButton")
        change.grid(row=0, column=1, sticky="e")
        public = ttk.Checkbutton(self.intake, text="Google Play lookup",
                                 variable=self.online, style="Toggle.TCheckbutton")
        public.grid(row=7, sticky="ew", pady=(9, 1))
        self.inputs.extend((change, public))

        root = self.winfo_toplevel()
        self.desktop_options = tk.Toplevel(root)
        self.desktop_options.withdraw()
        self.desktop_options.transient(root)
        self.desktop_options.title("SecondBuild options")
        self.desktop_options.minsize(375, 300)
        self.desktop_options.protocol("WM_DELETE_WINDOW", self.dismiss_advanced)
        self.desktop_options.bind("<Escape>", self.dismiss_advanced)
        self.advanced = ttk.Frame(self.desktop_options, padding=18, style="Panel.TFrame")
        self.advanced.pack(fill="both", expand=True)
        self.advanced.columnconfigure(0, weight=1)
        self.advanced_button = ttk.Button(self.intake, text="Advanced options",
                                          command=self.toggle_advanced, style="Row.TButton")
        self.advanced_button.grid(row=8, sticky="w", pady=(1, 0))
        self.inputs.append(self.advanced_button)
        self.picker(self.advanced, 0, "Application path", self.source, self.choose_source)
        self.picker(self.advanced, 2, ".NET companion folder", self.companions, self.choose_companions)
        ttk.Label(self.advanced, text="Native function (optional)", style="Muted.Panel.TLabel").grid(
            row=4, sticky="w", pady=(12, 0))
        self.function = ttk.Entry(self.advanced, textvariable=self.symbol)
        self.function.grid(row=5, sticky="ew", pady=(4, 14))
        self.inputs.append(self.function)
        native_actions = ttk.Frame(self.advanced, style="Panel.TFrame")
        native_actions.grid(row=6, sticky="ew")
        self.native_button = self.button(native_actions, "Inspect with REA",
                                         lambda: self.inspect_selected(native_only=True), primary=True)
        ttk.Button(native_actions, text="Close", command=self.dismiss_advanced).pack(side="right")

    def create_workspace(self):
        content = ttk.Frame(self)
        content.grid(row=1, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(1, weight=1)
        heading = self.workspace_heading = ttk.Frame(content)
        heading.grid(row=0, sticky="ew", pady=(0, 10))
        ttk.Label(heading, text="Workspace", style="Workspace.TLabel").pack(anchor="w")
        self.workspace_label = ttk.Label(heading, style="Quiet.TLabel", wraplength=580)
        self.workspace_label.pack(anchor="w", fill="x", pady=(2, 0))
        heading.bind("<Configure>", lambda event: self.workspace_label.configure(
            wraplength=max(180, event.width)))

        self.tabs = ttk.Notebook(content)
        self.tabs.grid(row=1, sticky="nsew")
        self.analysis = ttk.Frame(self.tabs, style="Panel.TFrame", padding=16)
        self.log_page = ttk.Frame(self.tabs, style="Panel.TFrame", padding=16)
        self.tabs.add(self.analysis, text="Feature review")
        self.tabs.add(self.log_page, text="Tool output")
        self.tabs.enable_traversal()
        self.feature_summary = tk.StringVar(value="")
        self.review_heading = ttk.Frame(self.analysis, style="Panel.TFrame")
        self.review_title = ttk.Label(self.review_heading, textvariable=self.feature_summary,
                                      style="Review.Panel.TLabel", wraplength=500)
        self.review_title.pack(anchor="w", fill="x")
        self.review_heading.bind("<Configure>", lambda event: self.review_title.configure(
            wraplength=max(180, event.width)))
        navigation = ttk.Frame(self.review_heading, style="Panel.TFrame")
        self.review_navigation = navigation
        self.feature_counts = ttk.Label(navigation, style="Muted.Panel.TLabel")
        self.feature_counts.pack(side="left")
        self.section_marks = {}
        self.jump = ttk.Combobox(navigation, state="disabled", width=17)
        self.jump.set("Jump to a section")
        self.jump.bind("<<ComboboxSelected>>", self.jump_to_section)
        self.jump.pack(side="right")
        self.web_button = ttk.Button(navigation, text="Web search",
                                     command=lambda: self.open_public_url(self.public_search_url))
        self.web_button.pack(side="right", padx=(0, 6))

        self.review_body = ttk.Frame(self.analysis, style="Panel.TFrame")
        self.review_body.pack(fill="both", expand=True)
        self.review = self.text_box(self.review_body, ("Segoe UI", 10))
        self.review.tag_configure("section", foreground=ACCENT, font=("Segoe UI", 12, "bold"),
                                  spacing1=14, spacing3=5)
        self.review.tag_configure("item", foreground=TEXT, font=("Segoe UI", 10, "bold"), spacing1=7)
        self.review.tag_configure("evidence", foreground=MUTED, font=("Consolas", 9),
                                  lmargin1=10, lmargin2=10, spacing3=5)

        log_header = ttk.Frame(self.log_page, style="Panel.TFrame")
        log_header.pack(fill="x")
        ttk.Label(log_header, text="Tool output", style="Review.Panel.TLabel").pack(side="left")
        self.copy_log_button = ttk.Button(log_header, text="Copy log", command=self.copy_log, state="disabled")
        self.copy_log_button.pack(side="right")
        self.console = self.text_box(self.log_page, ("Consolas", 10))

        footer = self.workspace_footer = ttk.Frame(content, padding=(0, 10, 0, 0))
        footer.grid(row=2, sticky="ew")
        self.report_button = ttk.Button(footer, text="Open report", command=self.open_report)
        self.edit_button = ttk.Button(footer, text="Editable files", command=self.open_editable)
        self.reference_button = ttk.Button(footer, text="Reference files", command=self.open_reference)
        self.result_button = ttk.Button(footer, text="Build output", command=self.open_build_output)
        self.build_button = ttk.Button(footer, text="Build test copy", command=self.build_current,
                                       style="Primary.TButton")
        self.footer_buttons = (self.report_button, self.edit_button, self.reference_button,
                               self.result_button, self.build_button)
        self.footer_compact = None
        footer.bind("<Configure>", self.arrange_footer)
        self.create_home(content)

    def create_home(self, content):
        self.workspace_heading.grid_remove()
        self.tabs.grid_remove()
        self.workspace_footer.grid_remove()
        shell = self.home = ttk.Frame(content, padding=1, style="Border.TFrame")
        shell.grid(row=1, sticky="nsew")
        hero = ttk.Frame(shell, style="Hero.TFrame", padding=(30, 24))
        hero.pack(fill="both", expand=True)
        hero.columnconfigure(0, weight=1)
        hero.rowconfigure(0, weight=1)
        copy = ttk.Frame(hero, style="Hero.TFrame")
        copy.grid(row=0, column=0, sticky="ew")
        ttk.Label(copy, text="STUDIO WORKBENCH", style="HeroPill.Hero.TLabel").pack(anchor="w", pady=(0, 12))
        ttk.Label(copy, text="Analyze an\napplication", style="HeroTitle.Hero.TLabel",
                  justify="left").pack(anchor="w")
        ttk.Label(copy, text="Explore recovered screens, resources, and capabilities. "
                  "Build a verified test copy when your changes are ready.", style="HeroMuted.Hero.TLabel",
                  wraplength=300, justify="left").pack(anchor="w", pady=(11, 22))
        self.drop = ttk.Button(copy, text="Choose application", style="Drop.TButton",
                               command=self.home_action)
        self.drop.pack(anchor="w")
        self.drop.bind("<Return>", lambda _: self.drop.invoke())
        self.inputs.append(self.drop)
        dnd_enabled = hasattr(self.winfo_toplevel(), "TkdndVersion")
        ttk.Label(copy, text="Or drop an APK, EXE, or DLL here" if dnd_enabled else "APK, EXE, or DLL",
                  style="HeroMuted.Hero.TLabel", wraplength=310).pack(anchor="w", pady=(10, 0))
        self.hero_motion = HeroMotionCanvas(hero, width=320, height=250)
        self.hero_motion.grid(row=0, column=1, sticky="e", padx=(18, 0))

        def fit_art(event):
            show = event.width >= copy.winfo_reqwidth() + 340
            if show:
                self.hero_motion.grid()
            else:
                self.hero_motion.grid_remove()

        hero.bind("<Configure>", fit_art)
        if dnd_enabled:
            from tkinterdnd2 import DND_FILES
            for target in (hero, self.intake, self.hero_motion, self.drop):
                target.drop_target_register(DND_FILES)
                target.dnd_bind("<<DropEnter>>", self.drop_enter)
                target.dnd_bind("<<DropLeave>>", self.drop_leave)
                target.dnd_bind("<<Drop>>", self.on_drop)

    def show_workspace(self):
        self.home.grid_remove()
        self.workspace_heading.grid()
        self.tabs.grid()
        self.workspace_footer.grid()
        self.source_button.grid()

    def show_review(self):
        self.show_workspace()
        self.review_heading.pack(fill="x", before=self.review_body)

    def arrange_footer(self, event):
        required = sum(button.winfo_reqwidth() + 7 for button in self.footer_buttons)
        compact = event.width < required
        if compact == self.footer_compact:
            return
        self.footer_compact = compact
        event.widget.columnconfigure(3, weight=0 if compact else 1)
        for i, button in enumerate(self.footer_buttons):
            row, column = divmod(i, 3) if compact else (0, i if i < 3 else i + 1)
            button.grid(row=row, column=column, sticky="w", padx=(0, 7), pady=(0, 4))

    def text_box(self, parent, font):
        frame = ttk.Frame(parent, style="Border.TFrame", padding=1)
        frame.pack(fill="both", expand=True, pady=(8, 0))
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        field = tk.Text(frame, width=1, height=6, wrap="word", state="disabled", background=INSET,
                        foreground=TEXT, insertbackground=ACCENT, selectbackground="#414579",
                        selectforeground=TEXT, font=font, borderwidth=0, padx=14, pady=11,
                        highlightthickness=2, highlightbackground=INSET, highlightcolor=ACCENT,
                        cursor="xterm", takefocus=True)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=field.yview)
        field.configure(yscrollcommand=scroll.set)
        field.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        def move_focus(backward):
            target = field.tk_focusPrev() if backward else field.tk_focusNext()
            target.focus_set()
            return "break"

        field.bind("<Tab>", lambda _: move_focus(False))
        field.bind("<Shift-Tab>", lambda _: move_focus(True))
        return field

    def picker(self, parent, row, label, variable, action):
        ttk.Label(parent, text=label, style="Muted.Panel.TLabel").grid(row=row, sticky="w", pady=(8, 0))
        line = ttk.Frame(parent, style="Panel.TFrame")
        line.grid(row=row+1, sticky="ew", pady=(3, 0))
        line.columnconfigure(0, weight=1)
        entry = ttk.Entry(line, textvariable=variable, width=17)
        entry.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        browse = ttk.Button(line, text="Browse…", command=action)
        browse.grid(row=0, column=1, sticky="e")
        self.inputs.extend((entry, browse))

    @staticmethod
    def button(parent, title, action, *, primary=False):
        button = ttk.Button(parent, text=title, command=action,
                            style="Primary.TButton" if primary else "TButton")
        button.pack(side="left", padx=(0, 6))
        return button

    @staticmethod
    def write_text(box, text, *, replace=False):
        box.configure(state="normal")
        if replace:
            box.delete("1.0", "end")
        box.insert("end", text)
        box.configure(state="disabled")

    def toggle_advanced(self):
        if self.desktop_options.state() != "withdrawn":
            self.dismiss_advanced()
        else:
            self.desktop_options.deiconify()
            self.desktop_options.lift()
            self.desktop_options.grab_set()
            self.function.focus_set()

    def dismiss_advanced(self, _event=None):
        if self.desktop_options.state() == "withdrawn":
            return
        if self.desktop_options.grab_current() == self.desktop_options:
            self.desktop_options.grab_release()
        self.desktop_options.withdraw()
        self.advanced_button.focus_set()

    def copy_log(self):
        self.clipboard_clear()
        self.clipboard_append(self.console.get("1.0", "end-1c"))
        self.status.set("Tool output copied.")

    def open_public_url(self, url):
        if public_app.https_url(url):
            webbrowser.open_new_tab(url)



    def drop_enter(self, _event):
        if self.busy:
            return "refuse_drop"
        self.drop.state(["active"])
        self.hero_motion.set_hover(True)
        return "copy"

    def drop_leave(self, _event):
        self.drop.state(["!active"])
        self.hero_motion.set_hover(False)

    def on_drop(self, event):
        self.drop_leave(event)
        if self.busy:
            return "refuse_drop"
        files = self.tk.splitlist(event.data)
        if len(files) != 1 or Path(files[0]).suffix.lower() not in (".apk", ".exe", ".dll"):
            self.status.set("Drop one APK, EXE or DLL at a time.")
            return "refuse_drop"
        self.source.set(files[0])
        if Path(files[0]).suffix.lower() == ".apk":
            self.inspect_selected()
        else:
            self.status.set("Desktop file selected. Click Inspect application to continue.")
        return "copy"

    def choose_if_ready(self):
        if not self.busy:
            self.choose_source()

    def home_action(self):
        if self.inspect_button.instate(("!disabled",)):
            self.inspect_selected()
        else:
            self.choose_if_ready()

    def choose_source(self):
        value = filedialog.askopenfilename(parent=self, filetypes=[
            ("Supported applications", "*.apk *.exe *.dll"), ("All files", "*.*")])
        if value:
            self.source.set(value)
            self.status.set("Application selected. Click Inspect application to continue.")

    def choose_output(self):
        value = filedialog.askdirectory(parent=self, title="Choose the parent of new workspaces")
        if value:
            self.output.set(value)

    def choose_companions(self):
        value = filedialog.askdirectory(parent=self, title="Choose a folder of .NET companion DLLs")
        if value:
            self.companions.set(value)

    def refresh(self):
        workspace = self.workspace
        state = "disabled" if self.busy else "normal"
        for control in self.inputs:
            control.configure(state=state)
        self.drop.configure(cursor="watch" if self.busy else "hand2")
        has_input = bool(self.source.get().strip() and self.output.get().strip())
        self.drop.configure(text="Inspect application" if has_input else "Choose application")
        source = Path(self.source.get().strip())
        name = source.name or "No file selected"
        if len(name) > 19:
            name = name[:12] + "…" + name[-6:]
        self.source_name.configure(text=name)
        self.source_button.configure(text="Change" if self.source.get().strip() else "Browse")
        if self.source.get().strip() or not self.home.winfo_manager():
            self.source_button.grid()
        else:
            self.source_button.grid_remove()
        if has_input and not self.home.winfo_manager():
            self.inspect_button.grid()
        else:
            self.inspect_button.grid_remove()
        output = Path(self.output.get())
        self.output_name.configure(text=output.name or str(output))
        is_apk = source.suffix.lower() == ".apk"
        report = self.report_path()
        editable = self.editable_folder()
        references = self.reference_folder()
        project = workspace is not None and workspace.kind == "project"
        conditions = (
            (self.inspect_button, has_input),
            (self.native_button, has_input and not is_apk),
            (self.reopen_button, True),
            (self.watch_button, True),
            (self.web_button, bool(self.public_search_url)),
            (self.report_button, report is not None),
            (self.edit_button, editable is not None and editable.is_dir()),
            (self.reference_button, references is not None and references.is_dir()),
            (self.build_button, workspace and (workspace.rebuildable or
                                               (project and editable is not None and editable.is_dir()))),
            (self.result_button, self.artifact is not None),
        )
        for button, enabled in conditions:
            button.configure(state=state if enabled else "disabled")
        self.edit_button.configure(text="Source folder" if project else "Editable files")
        self.workspace_label.configure(text=str(workspace.root) if workspace else "No workspace open")

    def jump_to_section(self, _event):
        mark = self.section_marks.get(self.jump.get())
        if mark:
            self.review.see(mark)


    def show_report(self):
        self.show_review()
        self.tabs.select(self.analysis)
        self.public_search_url = ""
        self.review_navigation.pack_forget()
        self.feature_counts.configure(text="")
        self.section_marks.clear()
        self.jump.configure(state="disabled", values=())
        self.jump.set("Jump to a section")
        workspace = self.workspace
        if workspace.kind == "project":
            self.feature_summary.set("Project overview")
            report = self.report_path()
            message = "Use the SecondBuild skill to collect references and write a Full View for this project."
            if report:
                try:
                    message = report.read_text(encoding="utf-8")
                except OSError as error:
                    message = f"Could not read the project report: {error}"
            self.write_text(self.review, message, replace=True)
            return
        path = workspace.root / apk_analysis.DATA
        if not path.is_file():
            self.feature_summary.set("Workspace ready")
            hint = {
                "apk": "Inspect the original APK to generate a feature report for this older workspace.",
                "managed": "Edit the exported C# project in Editable files, then build a separate test copy.",
                "native": "Open Reference files to view the REA report.",
            }
            self.write_text(self.review, hint[workspace.kind], replace=True)
            return
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            sections = apk_analysis.report_sections(report)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.feature_summary.set("APK report unavailable")
            self.write_text(self.review, str(error), replace=True)
            return

        name = report["name"]
        if public_app.PACKAGE_ID.fullmatch(report["package"]):
            self.public_search_url = public_app.search_url(report["package"])
        self.feature_summary.set(name)
        self.write_text(self.review,
                        f'{report["package"]}  ·  Version {report["version_name"] or "unknown"}\n'
                        "Static APK review. Possible features are clues to verify before editing.\n",
                        replace=True)
        screens = sum(item["type"] in ("activity", "activity-alias") for item in report["components"])
        resources = len(report["ui_resources"])
        self.feature_counts.configure(text=f"{screens} declared screens · {resources} UI resources")
        self.review_navigation.pack(fill="x", pady=(4, 2))
        self.jump.configure(state="readonly", values=[heading for heading, _ in sections])
        self.review.configure(state="normal")
        for heading, items in sections:
            self.section_marks[heading] = self.review.index("end-1c")
            self.review.insert("end", f"{heading} ({len(items)})\n", "section")
            if not items:
                self.review.insert("end", "No matching evidence recovered.\n", "evidence")
            for name, detail, proof in items:
                self.review.insert("end", name + "\n", "item")
                self.review.insert("end", detail + "\n")
                if proof:
                    link = public_app.https_url(proof) if proof.startswith("https://") else None
                    if link:
                        tag = f"link-{self.review.index('end-1c')}"
                        self.review.tag_configure(tag, foreground=ACCENT, underline=True)
                        self.review.tag_bind(tag, "<Button-1>", lambda _, url=link: self.open_public_url(url))
                        self.review.insert("end", proof + "\n", ("evidence", tag))
                    else:
                        self.review.insert("end", proof + "\n", "evidence")
        self.review.configure(state="disabled")
        self.review.see("1.0")
        self.tabs.select(self.analysis)

    def inspect_selected(self, native_only=False):
        source = Path(self.source.get().strip())
        parent = self.output.get().strip()
        if not parent:
            self.status.set("Choose a workspace parent folder first.")
            return
        folder = self.companions.get().strip()
        companions = Path(folder) if folder and source.suffix.lower() != ".apk" and not native_only else None
        symbol = self.symbol.get().strip()
        self.workspace = None
        self.artifact = None
        self.public_search_url = ""
        online = self.online.get()
        self.dismiss_advanced()
        self.show_review()
        self.tabs.select(self.analysis)
        self.review_navigation.pack_forget()
        self.feature_summary.set("Analysis in progress")
        self.feature_counts.configure(text="")
        self.section_marks.clear()
        self.jump.configure(state="disabled", values=())
        self.jump.set("Jump to a section")
        self.write_text(self.review, "SecondBuild is reading the application. Check Tool output for details.", replace=True)
        self.start("Analyzing APK…" if source.suffix.lower() == ".apk" else "Inspecting…",
                   "inspect", lambda log: workbench.inspect(
                       source, Path(parent), companions, symbol, log, native_only=native_only,
                       public_lookup=online))

    def reopen(self):
        choice = filedialog.askdirectory(parent=self, title="Open a folder containing workspace.json")
        if choice:
            try:
                workspace = workbench.Workspace.load(Path(choice))
            except (OSError, ValueError, KeyError, TypeError, workbench.WorkbenchError) as error:
                self.status.set("Could not open workspace.")
                self.append(f"{error}\n")
                self.show_workspace()
                self.tabs.select(self.log_page)
            else:
                self.workspace = workspace
                try:
                    self.artifact = release.latest_build_dir(workspace.root)
                except workbench.WorkbenchError:
                    self.artifact = None
                self.status.set("Workspace open.")
                self.show_report()
                self.refresh()

    def watch_run(self):
        choice = filedialog.askopenfilename(
            parent=self, title="Open a SecondBuild progress journal",
            initialdir=progress.directory_path(), filetypes=[("Progress journals", "*.jsonl")])
        if choice:
            try:
                progress.open_viewer(progress.journal_path(Path(choice)))
            except (OSError, ValueError) as error:
                self.append(f"{error}\n")
                self.show_workspace()
                self.tabs.select(self.log_page)

    def build_current(self):
        workspace = self.workspace
        self.artifact = None
        self.tabs.select(self.log_page)
        self.start("Building…", "build", lambda log: workbench.build(workspace, log))

    def start(self, status, operation, action):
        self.busy = True
        self.status.set(status)
        self.status_pulse.set_state("busy")
        self.hero_motion.set_busy(True)
        self.shimmer.pack(side="right", pady=4)
        self.shimmer.start(32)
        self.refresh()
        self.append(f"\n{status}\n")

        def task():
            try:
                result = action(lambda text: self.events.put(("log", text)))
            except Exception as error:
                self.events.put(("error", (operation, str(error))))
            else:
                self.events.put((operation, result))

        threading.Thread(target=task, daemon=True).start()

    def poll(self):
        lines = []
        for _ in range(300):
            try:
                event, data = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "log":
                lines.append(data)
                continue
            self.busy = False
            self.activity.stop()
            self.activity.pack_forget()
            self.shimmer.stop()
            self.shimmer.pack_forget()
            self.hero_motion.set_busy(False)
            if event == "error":
                self.status_pulse.set_state("error")
                operation, message = data
                lines.append(f"{message}\n")
                self.status.set(f"{operation.capitalize()} failed. See tool output.")
                if operation == "inspect":
                    self.feature_summary.set("Analysis failed")
                    self.write_text(self.review, "Check Tool output for the diagnostic.", replace=True)
                self.tabs.select(self.log_page)
            elif event == "inspect":
                self.status_pulse.set_state("success")
                self.workspace = data
                self.show_report()
                if data.kind == "apk":
                    self.status.set("APK feature review ready." if data.rebuildable else
                                    "Partial APK review ready. Building needs a fully decoded standalone APK.")
                else:
                    self.status.set("Workspace ready.")
            else:
                self.status_pulse.set_state("success")
                self.artifact = data
                self.status.set("Build succeeded.")
            self.refresh()
        if lines:
            self.append("".join(lines))
        self.after(60, self.poll)

    def append(self, text):
        self.copy_log_button.configure(state="normal")
        self.write_text(self.console, text)
        self.console.see("end")

    def report_path(self):
        if self.workspace is None:
            return None
        root = self.workspace.root
        paths = (root / "project" / "full-view.md", root / "project" / "discovery.md") if (
            self.workspace.kind == "project"
        ) else (root / apk_analysis.MARKDOWN,)
        return next((path for path in paths if path.is_file()), None)

    def editable_folder(self):
        if self.workspace is None:
            return None
        if self.workspace.kind != "project":
            return self.workspace.editable
        try:
            info = json.loads((self.workspace.root / "workspace.json").read_text(encoding="utf-8"))
            source = info.get("source")
            return Path(source) if source else None
        except (OSError, ValueError, TypeError):
            return None

    def reference_folder(self):
        if self.workspace is None:
            return None
        if self.workspace.kind == "project":
            return self.workspace.root / "project" / "references"
        return self.workspace.reference

    def open_editable(self):
        self.open_folder(self.editable_folder())

    def open_reference(self):
        self.open_folder(self.reference_folder())

    def open_report(self):
        path = self.report_path()
        if path is None:
            self.status.set("The workspace report is unavailable.")
            return
        try:
            os.startfile(str(path))
        except OSError:
            try:
                subprocess.Popen(["notepad.exe", str(path)])
            except OSError as error:
                self.status.set(f"Could not open report: {error}")

    def open_build_output(self):
        self.open_folder(self.artifact if self.artifact.is_dir() else self.artifact.parent)

    def open_folder(self, folder):
        if folder is None or not folder.is_dir():
            self.status.set("The workspace folder is unavailable.")
            return
        try:
            os.startfile(str(folder))
        except OSError as error:
            self.append(f"Cannot open {folder}: {error}\n")
            self.tabs.select(self.log_page)

    def close(self):
        if self.busy:
            self.status.set("Wait for the current operation to finish before closing.")
        else:
            self.winfo_toplevel().destroy()


def desktop_root():
    root = tk.Tk()
    try:
        from tkinterdnd2 import TkinterDnD
    except ImportError:
        return root

    # TkDnD on Windows uses this variable to choose its native DLL.
    architecture = {"win-amd64": "AMD64", "win-arm64": "ARM64", "win32": "x86"}.get(get_platform())
    key = "PROCESSOR_ARCHITECTURE"
    original = os.environ.get(key)
    if architecture:
        os.environ[key] = architecture
    try:
        root.TkdndVersion = TkinterDnD.require(root)
    except RuntimeError:
        # The file picker is still available if the drag-and-drop DLL cannot load.
        root.drag_drop_unavailable = True
    finally:
        if original is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = original
    return root


def main():
    root = desktop_root()
    root.title("SecondBuild")
    width = min(1190, root.winfo_screenwidth() - 40)
    height = min(755, root.winfo_screenheight() - 80)
    root.geometry(f"{width}x{height}")
    root.minsize(min(900, width), min(590, height))
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
