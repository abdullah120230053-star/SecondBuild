"""Local progress journal and Tk viewer for a SecondBuild run."""

from __future__ import annotations

import argparse
import json
import msvcrt
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4


FINAL_STATES = ("Completed", "Failed", "Stopped")
LOCK_BYTE = 1 << 40


def append_event(path: Path, kind: str, message: str, **fields):
    event = {
        "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "kind": kind,
        "message": message,
        **fields,
    }
    data = (json.dumps(event, ensure_ascii=True) + "\n").encode("ascii")
    # Commands may run in separate shells. Lock writers while publishing one record.
    with path.open("r+b", buffering=0) as journal:
        journal.seek(LOCK_BYTE)
        msvcrt.locking(journal.fileno(), msvcrt.LK_LOCK, 1)
        try:
            journal.seek(0, os.SEEK_END)
            journal.write(data)
        finally:
            journal.seek(LOCK_BYTE)
            msvcrt.locking(journal.fileno(), msvcrt.LK_UNLCK, 1)


def open_viewer(path: Path):
    executable = Path(sys.executable)
    windowless = executable.with_name("pythonw.exe")
    subprocess.Popen(
        [str(windowless if windowless.is_file() else executable),
         str(Path(__file__).resolve()), str(path)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def directory_path() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "SecondBuild" / "progress"


def journal_path(path: Path) -> Path:
    path = path.resolve()
    if path.parent != directory_path().resolve() or path.suffix != ".jsonl" or not path.is_file():
        raise ValueError("Use the journal path returned by progress start.")
    return path



def start(title: str) -> Path:
    directory = directory_path()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:12]}.jsonl"
    path.touch(exist_ok=False)
    append_event(path, "start", title)
    try:
        open_viewer(path)
    except OSError as error:
        append_event(path, "note", f"Could not launch the progress window: {error}")
        print(f"Could not open progress window. Journal: {path}\n{error}", file=sys.stderr)
    return path


def read_events(path: Path, offset: int, limit: int = 250):
    events = []
    with path.open("rb") as journal:
        journal.seek(offset)
        for _ in range(limit):
            line = journal.readline()
            if not line.endswith(b"\n"):
                break
            offset = journal.tell()
            events.append(json.loads(line))
    return offset, events


def show(path: Path):
    import tkinter as tk
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText

    from ui_motion import GradientRule, ShimmerBar, StatusPulse
    from ui_style import EDGE, INSET, TEXT, theme

    root = tk.Tk()
    theme(root)
    root.title("SecondBuild Progress")
    root.geometry("820x580")
    root.minsize(540, 400)
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(5, weight=1)

    title = tk.StringVar(value="SecondBuild run")
    status = tk.StringVar(value="Waiting for updates…")
    ttk.Label(frame, textvariable=title, font=("Segoe UI Semibold", 15),
              wraplength=560).grid(row=0, sticky="w")
    GradientRule(frame, height=2).grid(row=1, sticky="ew", pady=(6, 6))
    status_row = ttk.Frame(frame)
    status_row.grid(row=2, sticky="ew", pady=(2, 8))
    pulse = StatusPulse(status_row, size=14)
    pulse.set_state("busy")
    pulse.pack(side="left", padx=(0, 8))
    ttk.Label(status_row, textvariable=status, style="Status.TLabel", wraplength=560).pack(side="left")
    bar = ShimmerBar(frame, width=320, height=6)
    bar.grid(row=3, sticky="ew")
    bar.start(32)

    links = ttk.Frame(frame)
    links.grid(row=4, sticky="w", pady=8)
    paths = {}

    def open_location(key):
        location = paths[key]
        try:
            if key == "report":
                subprocess.Popen(["notepad.exe", str(location)])
                return
            os.startfile(str(location if location.is_dir() else location.parent))
        except OSError as error:
            status.set(f"Could not open folder: {error}")

    buttons = {}
    for key, label in (("report", "Open APK report"), ("workspace", "Open workspace"),
                       ("artifact", "Open build output"), ("comparison", "Open comparison")):
        button = ttk.Button(links, text=label, state="disabled",
                            command=lambda item=key: open_location(item))
        button.pack(side="left", padx=(0, 6))
        buttons[key] = button

    panes = ttk.Panedwindow(frame, orient="vertical")
    panes.grid(row=5, sticky="nsew")

    def panel(label, weight):
        pane = ttk.Frame(panes, padding=(0, 4))
        ttk.Label(pane, text=label).pack(anchor="w")
        box = ScrolledText(pane, wrap="word", height=6, state="disabled", background=INSET,
                           foreground=TEXT, selectbackground=EDGE, borderwidth=0, padx=8, pady=6)
        box.pack(fill="both", expand=True)
        panes.add(pane, weight=weight)
        return box

    timeline = panel("Activity", 1)
    output = panel("Tool output", 2)
    ttk.Label(frame, text=str(path), wraplength=500).grid(row=6, sticky="w", pady=(6, 0))

    def insert(box, value):
        if value:
            follow = box.yview()[1] >= 0.99
            box.configure(state="normal")
            box.insert("end", value)
            box.configure(state="disabled")
            if follow:
                box.see("end")

    offset = 0
    finished = False

    def poll():
        nonlocal offset, finished
        try:
            offset, events = read_events(path, offset)
        except (OSError, ValueError) as error:
            status.set(f"Could not read progress journal: {error}")
            pulse.set_state("error")
            bar.stop()
            return

        activity, logs = [], []
        for event in events:
            kind, message = event["kind"], event["message"]
            if kind == "output":
                logs.append(message)
                continue
            activity.append(f'{event["time"][11:19]}  {message}\n')
            if kind == "start":
                title.set(message)
                status.set("Running")
                pulse.set_state("busy")
            elif kind == "finish":
                finished = True
                summary = event.get("summary")
                status.set(f"{event['state']} · {summary}" if summary else event["state"])
                pulse.set_state("error" if event.get("state") == "Failed" else "success")
                bar.stop()
            elif not finished:
                if kind == "operation" and event.get("summary"):
                    state = event.get("state")
                    status.set(f"{state} · {event['summary']}" if state else str(event["summary"]))
                else:
                    status.set(message)
            if kind == "operation" and event.get("state") == "running":
                for key in ("artifact", "comparison") if event.get("operation") == "build" else buttons:
                    paths.pop(key, None)
                    buttons[key].configure(state="disabled")
            for key, button in buttons.items():
                if event.get(key):
                    paths[key] = Path(event[key])
                    button.configure(state="normal")
        insert(timeline, "".join(activity))
        insert(output, "".join(logs))
        root.after(200, poll)

    root.after(0, poll)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Watch a SecondBuild progress journal.")
    parser.add_argument("journal", type=Path)
    show(parser.parse_args().journal)
