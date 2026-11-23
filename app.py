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
from tkinter.scrolledtext import ScrolledText

import apk_analysis
import progress
import public_app
import workbench

from ui_style import ACCENT, ASSETS, EDGE, INSET, MUTED, TEXT, theme

class App(ttk.Frame):
    def __init__(self, root):
        theme(root)
        super().__init__(root, padding=(20, 12, 20, 12))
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

        header = ttk.Frame(self)
        header.grid(row=0, columnspan=2, sticky="ew", pady=(0, 13))
        try:
            self.logo = tk.PhotoImage(file=str(ASSETS / "secondbuild-56.png"))
        except tk.TclError:
            self.logo = None
        if self.logo:
            ttk.Label(header, image=self.logo).pack(side="left", padx=(0, 8))
        identity = ttk.Frame(header)
        identity.pack(side="left")
        ttk.Label(identity, text="SecondBuild", style="Title.TLabel").pack(anchor="w")
        ttk.Label(identity, text="App analysis and rebuild", style="Quiet.TLabel").pack(anchor="w")
        tools = ttk.Frame(header)
        tools.pack(side="right")
        self.reopen_button = self.button(tools, "Open workspace", self.reopen)
        self.watch_button = self.button(tools, "Watch agent run…", self.watch_run)

        self.intake = ttk.Frame(self, padding=16, style="Panel.TFrame")
        self.intake.grid(row=1, column=0, sticky="nsew", padx=(0, 14))
        self.intake.columnconfigure(0, weight=1)
        ttk.Label(self.intake, text="Application", style="Section.Panel.TLabel").grid(
            row=0, sticky="w", pady=(0, 10))
        dnd_enabled = hasattr(root, "TkdndVersion")
        drop_prompt = ("Drop an APK here\nor click to choose a file" if dnd_enabled
                       else "Choose an APK, EXE or DLL\nClick to browse")
        self.drop = tk.Label(self.intake, width=27, height=3, text=drop_prompt,
                             background=INSET, foreground=TEXT, font=("Segoe UI", 11, "bold"),
                             highlightbackground=EDGE, highlightthickness=1, cursor="hand2",
                             takefocus=True)
        self.drop.grid(row=1, sticky="ew")
        self.drop.bind("<Button-1>", lambda _: self.choose_if_ready())
        self.drop.bind("<Return>", lambda _: self.choose_if_ready())
        if dnd_enabled:
            from tkinterdnd2 import DND_FILES
            self.drop.drop_target_register(DND_FILES)
            self.drop.dnd_bind("<<DropEnter>>", self.drop_enter)
            self.drop.dnd_bind("<<DropLeave>>", self.drop_leave)
            self.drop.dnd_bind("<<Drop>>", self.on_drop)

        self.picker(self.intake, 2, "Application file", self.source, self.choose_source)
        self.picker(self.intake, 4, "Workspace parent folder", self.output, self.choose_output)

        public = ttk.Checkbutton(self.intake, text="Google Play lookup: On",
                                 variable=self.online, style="Panel.TCheckbutton")
        public.grid(row=6, sticky="w", pady=(8, 3))
        self.online.trace_add("write", lambda *_: public.configure(
            text="Google Play lookup: " + ("On" if self.online.get() else "Off")))
        self.inputs.append(public)

        actions = ttk.Frame(self.intake, style="Panel.TFrame")
        actions.grid(row=7, sticky="ew", pady=(3, 8))
        self.inspect_button = self.button(actions, "Inspect app", self.inspect_selected, primary=True)
        self.desktop_options = tk.Toplevel(root)
        self.desktop_options.withdraw()
        self.desktop_options.transient(root)
        self.desktop_options.title("Desktop inspection options")
        self.desktop_options.minsize(365, 220)
        self.desktop_options.protocol("WM_DELETE_WINDOW", self.desktop_options.withdraw)
        self.advanced = ttk.Frame(self.desktop_options, padding=16, style="Panel.TFrame")
        self.advanced.pack(fill="both", expand=True)
        self.advanced.columnconfigure(0, weight=1)
        self.advanced_button = ttk.Button(self.intake, text="Desktop options", command=self.toggle_advanced)
        self.advanced_button.grid(row=8, sticky="w")
        self.inputs.append(self.advanced_button)
        self.picker(self.advanced, 0, ".NET companion folder", self.companions, self.choose_companions)
        ttk.Label(self.advanced, text="Native function (optional)", style="Muted.Panel.TLabel").grid(
            row=2, sticky="w")
        function = ttk.Entry(self.advanced, textvariable=self.symbol)
        function.grid(row=3, sticky="ew", pady=(3, 6))
        self.inputs.append(function)
        native_actions = ttk.Frame(self.advanced, style="Panel.TFrame")
        native_actions.grid(row=4, sticky="w")
        self.native_button = self.button(native_actions, "Inspect with REA",
                                         lambda: self.inspect_selected(native_only=True))

        content = ttk.Frame(self)
        content.grid(row=1, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(1, weight=1)
        self.workspace_label = ttk.Label(content, style="Quiet.TLabel", wraplength=680)
        self.workspace_label.grid(row=0, sticky="ew", pady=(0, 8))
        content.bind("<Configure>", lambda event: self.workspace_label.configure(
            wraplength=max(240, event.width - 8)))
        self.tabs = ttk.Notebook(content)
        self.tabs.grid(row=1, sticky="nsew")
        self.analysis = ttk.Frame(self.tabs, style="Panel.TFrame", padding=12)
        self.log_page = ttk.Frame(self.tabs, style="Panel.TFrame", padding=12)
        self.tabs.add(self.analysis, text="Feature review")
        self.tabs.add(self.log_page, text="Tool output")
        self.feature_summary = tk.StringVar(value="Drop an APK or choose a file to begin.")
        ttk.Label(self.analysis, textvariable=self.feature_summary, style="Section.Panel.TLabel",
                  wraplength=500).pack(anchor="w")
        navigation = ttk.Frame(self.analysis, style="Panel.TFrame")
        navigation.pack(fill="x", pady=(5, 0))
        self.feature_counts = ttk.Label(navigation, style="Muted.Panel.TLabel")
        self.feature_counts.pack(side="left")
        self.section_marks = {}
        self.jump = ttk.Combobox(navigation, state="disabled", width=22)
        self.jump.set("Jump to a section")
        self.jump.bind("<<ComboboxSelected>>", self.jump_to_section)
        self.jump.pack(side="right")
        self.web_button = ttk.Button(navigation, text="Web search",
                                     command=lambda: self.open_public_url(self.public_search_url))
        self.web_button.pack(side="right", padx=(0, 6))
        self.review = self.text_box(self.analysis, ("Segoe UI", 10))
        self.review.tag_configure("section", foreground=ACCENT, font=("Segoe UI", 12, "bold"),
                                  spacing1=12, spacing3=3)
        self.review.tag_configure("item", foreground=TEXT, font=("Segoe UI", 10, "bold"), spacing1=5)
        self.review.tag_configure("evidence", foreground=MUTED, font=("Consolas", 9),
                                  lmargin1=10, lmargin2=10, spacing3=3)
        self.console = self.text_box(self.log_page, ("Consolas", 10))
        self.write_text(self.review, "SecondBuild will show recovered screens, UI labels, device capabilities and code indicators here.")
        footer = ttk.Frame(content, padding=(0, 8, 0, 0))
        footer.grid(row=2, sticky="ew")
        self.report_button = ttk.Button(footer, text="Open report", command=self.open_report)
        self.edit_button = ttk.Button(footer, text="Editable files",
                                       command=lambda: self.open_folder(self.workspace.editable))
        self.reference_button = ttk.Button(footer, text="Reference files",
                                            command=lambda: self.open_folder(self.workspace.reference))
        self.build_button = ttk.Button(footer, text="Build", command=self.build_current,
                                       style="Primary.TButton")
        self.result_button = ttk.Button(footer, text="Build output", command=self.open_build_output)
        self.footer_buttons = (self.report_button, self.edit_button, self.reference_button,
                               self.build_button, self.result_button)
        self.footer_compact = None
        footer.bind("<Configure>", self.arrange_footer)

        status_bar = ttk.Frame(self, padding=(0, 8, 0, 0))
        status_bar.grid(row=2, columnspan=2, sticky="ew")
        self.activity = ttk.Progressbar(status_bar, mode="indeterminate", length=105)
        ttk.Label(status_bar, textvariable=self.status, style="Status.TLabel").pack(side="left")
        for field in (self.source, self.output):
            field.trace_add("write", lambda *_: self.refresh())
        self.refresh()
        self.after(60, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def arrange_footer(self, event):
        required = sum(button.winfo_reqwidth() + 6 for button in self.footer_buttons)
        compact = event.width < required
        if compact == self.footer_compact:
            return
        self.footer_compact = compact
        for i, button in enumerate(self.footer_buttons):
            row, column = divmod(i, 3) if compact else (0, i)
            button.grid(row=row, column=column, sticky="w", padx=(0, 6), pady=(0, 4))


    def text_box(self, parent, font):
        field = ScrolledText(parent, height=8, wrap="word", state="disabled", background=INSET,
                             foreground=TEXT, insertbackground=ACCENT, selectbackground=EDGE,
                             selectforeground=TEXT, font=font, borderwidth=0, padx=10, pady=8)
        field.pack(fill="both", expand=True, pady=(7, 0))
        return field

    def picker(self, parent, row, label, variable, action):
        ttk.Label(parent, text=label, style="Muted.Panel.TLabel").grid(row=row, sticky="w", pady=(8, 0))
        line = ttk.Frame(parent, style="Panel.TFrame")
        line.grid(row=row+1, sticky="ew", pady=(3, 0))
        line.columnconfigure(0, weight=1)
        entry = ttk.Entry(line, textvariable=variable, width=19)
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
            self.desktop_options.withdraw()
        else:
            self.desktop_options.deiconify()
            self.desktop_options.lift()

    def open_public_url(self, url):
        if public_app.https_url(url):
            webbrowser.open_new_tab(url)



    def drop_enter(self, _event):
        if self.busy:
            return "refuse_drop"
        self.drop.configure(highlightbackground=ACCENT)
        return "copy"

    def drop_leave(self, _event):
        self.drop.configure(highlightbackground=EDGE)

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
            self.status.set("Desktop file selected. Click Inspect app to continue.")
        return "copy"

    def choose_if_ready(self):
        if not self.busy:
            self.choose_source()

    def choose_source(self):
        value = filedialog.askopenfilename(parent=self, filetypes=[
            ("Supported applications", "*.apk *.exe *.dll"), ("All files", "*.*")])
        if value:
            self.source.set(value)
            self.status.set("Application selected. Click Inspect app to continue.")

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
        is_apk = Path(self.source.get()).suffix.lower() == ".apk"
        conditions = (
            (self.inspect_button, has_input),
            (self.native_button, has_input and not is_apk),
            (self.reopen_button, True),
            (self.watch_button, True),
            (self.web_button, bool(self.public_search_url)),
            (self.report_button, workspace and (workspace.root / apk_analysis.MARKDOWN).is_file()),
            (self.edit_button, workspace and workspace.editable.is_dir()),
            (self.reference_button, workspace and workspace.reference.is_dir()),
            (self.build_button, workspace and workspace.rebuildable),
            (self.result_button, self.artifact is not None),
        )
        for button, enabled in conditions:
            button.configure(state=state if enabled else "disabled")
        self.workspace_label.configure(text=str(workspace.root) if workspace else "Workspace")

    def jump_to_section(self, _event):
        mark = self.section_marks.get(self.jump.get())
        if mark:
            self.review.see(mark)


    def show_report(self):
        self.public_search_url = ""
        self.feature_counts.configure(text="")
        self.section_marks.clear()
        self.jump.configure(state="disabled", values=())
        self.jump.set("Jump to a section")
        workspace = self.workspace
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
        self.feature_summary.set(name if len(name) <= 54 else name[:51] + "…")
        self.write_text(self.review,
                        f'{report["package"]}  ·  Version {report["version_name"] or "unknown"}\n'
                        "Static APK review. Possible features are clues to verify before editing.\n",
                        replace=True)
        screens = sum(item["type"] in ("activity", "activity-alias") for item in report["components"])
        resources = len(report["ui_resources"])
        self.feature_counts.configure(text=f"{screens} declared screens · {resources} UI resources")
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
        self.desktop_options.withdraw()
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
                self.tabs.select(self.log_page)
            else:
                self.workspace = workspace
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
                self.tabs.select(self.log_page)

    def build_current(self):
        workspace = self.workspace
        self.artifact = None
        self.tabs.select(self.log_page)
        self.start("Building…", "build", lambda log: workbench.build(workspace, log))

    def start(self, status, operation, action):
        self.busy = True
        self.status.set(status)
        self.activity.pack(side="right")
        self.activity.start(16)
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
            if event == "error":
                operation, message = data
                lines.append(f"{message}\n")
                self.status.set(f"{operation.capitalize()} failed. See tool output.")
                if operation == "inspect":
                    self.feature_summary.set("Analysis failed")
                    self.write_text(self.review, "Check Tool output for the diagnostic.", replace=True)
                self.tabs.select(self.log_page)
            elif event == "inspect":
                self.workspace = data
                self.show_report()
                if data.kind == "apk":
                    self.status.set("APK feature review ready." if data.rebuildable else
                                    "Partial APK review ready. Building needs a fully decoded standalone APK.")
                else:
                    self.status.set("Workspace ready.")
            else:
                self.artifact = data
                self.status.set("Build succeeded.")
            self.refresh()
        if lines:
            self.append("".join(lines))
        self.after(60, self.poll)

    def append(self, text):
        self.write_text(self.console, text)
        self.console.see("end")

    def open_report(self):
        path = self.workspace.root / apk_analysis.MARKDOWN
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
    width = min(1120, root.winfo_screenwidth() - 40)
    height = min(720, root.winfo_screenheight() - 80)
    root.geometry(f"{width}x{height}")
    root.minsize(min(900, width), min(590, height))
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
