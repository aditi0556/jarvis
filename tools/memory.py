"""Long-term memory: facts about the user, kept in data/memory.json."""
import json
import threading

import config
from .registry import tool

PATH = config.DATA_DIR / "memory.json"
_lock = threading.Lock()


def load_facts():
    if PATH.exists():
        try:
            return json.loads(PATH.read_text())
        except json.JSONDecodeError:
            return []
    return []


def _save(facts):
    PATH.write_text(json.dumps(facts, indent=2, ensure_ascii=False))


@tool("remember", "Save a lasting fact about the user (preferences, people, plans, details) "
      "so you know it in future conversations. Use when they share something worth keeping "
      "or ask you to remember.",
      {"fact": {"type": "string", "description": "One short self-contained fact"}}, ["fact"])
def remember(fact):
    with _lock:
        facts = load_facts()
        if fact not in facts:
            facts.append(fact)
            _save(facts)
    return "Remembered."


@tool("forget", "Delete remembered facts that contain the given text.",
      {"text": {"type": "string"}}, ["text"])
def forget(text):
    with _lock:
        facts = load_facts()
        keep = [f for f in facts if text.lower() not in f.lower()]
        _save(keep)
    removed = len(facts) - len(keep)
    return f"Forgot {removed} fact(s)." if removed else "Nothing matched."
