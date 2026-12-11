"""Reminders, timers and a to-do list, kept in data/*.json.

A background thread checks every few seconds and announces due reminders.
"""
import datetime as dt
import json
import subprocess
import threading
import time
import uuid

import config
from .registry import tool

REM_PATH = config.DATA_DIR / "reminders.json"
TODO_PATH = config.DATA_DIR / "todos.json"
_lock = threading.Lock()


def _load(path):
    if path.exists():
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            pass
    return []


def _save(path, items):
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False))


@tool("set_reminder",
      "Set a reminder or timer. Give EITHER in_minutes (for timers / 'in 20 minutes') "
      "OR at (a local date-time 'YYYY-MM-DD HH:MM').",
      {"message": {"type": "string"},
       "in_minutes": {"type": "number"},
       "at": {"type": "string", "description": "Local time, format YYYY-MM-DD HH:MM"}},
      ["message"])
def set_reminder(message, in_minutes=None, at=None):
    now = dt.datetime.now()
    if in_minutes is not None:
        due = now + dt.timedelta(minutes=float(in_minutes))
    elif at:
        try:
            due = dt.datetime.fromisoformat(at.strip().replace("T", " "))
        except ValueError:
            return "Error: 'at' must look like 2026-12-11 18:30."
    else:
        return "Error: give in_minutes or at."
    if due <= now:
        return "That time is already past. Ask the user for a future time."
    item = {"id": uuid.uuid4().hex[:6], "message": message, "due": due.isoformat(timespec="seconds")}
    with _lock:
        items = _load(REM_PATH)
        items.append(item)
        _save(REM_PATH, items)
    return f"Reminder {item['id']} set for {due:%a %d %b %H:%M:%S}."


@tool("list_reminders", "List upcoming reminders and timers.")
def list_reminders():
    with _lock:
        return sorted(_load(REM_PATH), key=lambda r: r["due"]) or "No reminders."


@tool("cancel_reminder", "Cancel a reminder by its id.", {"id": {"type": "string"}}, ["id"])
def cancel_reminder(id):
    with _lock:
        items = _load(REM_PATH)
        keep = [r for r in items if r["id"] != id]
        _save(REM_PATH, keep)
    return "Cancelled." if len(keep) < len(items) else "No reminder with that id."


@tool("add_todo", "Add an item to the user's to-do list.", {"task": {"type": "string"}}, ["task"])
def add_todo(task):
    with _lock:
        items = _load(TODO_PATH)
        items.append({"id": uuid.uuid4().hex[:6], "task": task, "added": dt.date.today().isoformat()})
        _save(TODO_PATH, items)
    return "Added to your to-do list."


@tool("list_todos", "Show the user's to-do list.")
def list_todos():
    with _lock:
        return _load(TODO_PATH) or "The to-do list is empty."


@tool("complete_todo", "Remove a finished item from the to-do list, by id.",
      {"id": {"type": "string"}}, ["id"])
def complete_todo(id):
    with _lock:
        items = _load(TODO_PATH)
        keep = [t for t in items if t["id"] != id]
        _save(TODO_PATH, keep)
    return "Marked done." if len(keep) < len(items) else "No to-do with that id."


def start_scheduler(announce):
    """Run forever in a daemon thread; call announce(text) when a reminder is due."""
    def loop():
        while True:
            now = dt.datetime.now().isoformat(timespec="seconds")
            with _lock:
                items = _load(REM_PATH)
                due = [r for r in items if r["due"] <= now]
                if due:
                    _save(REM_PATH, [r for r in items if r["due"] > now])
            for r in due:
                try:
                    subprocess.run(["notify-send", "-u", "critical", "Jarvis reminder", r["message"]])
                except FileNotFoundError:
                    pass
                announce(f"Reminder: {r['message']}")
            time.sleep(5)

    threading.Thread(target=loop, daemon=True).start()
