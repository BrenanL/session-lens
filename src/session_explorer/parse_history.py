"""Parse ~/.claude/history.jsonl for session display labels."""
from __future__ import annotations
import json
import os
from collections import defaultdict
from datetime import datetime, timezone


def load_history(since_ts: float = 0) -> dict[str, list[dict]]:
    """Load history.jsonl, optionally filtered by timestamp.
    Returns dict of session_id -> list of history entries.
    """
    try:
        from session_explorer import config as cfg
        path = cfg.history_file()
    except ImportError:
        path = os.path.expanduser("~/.claude/history.jsonl")
    if not os.path.exists(path):
        return {}

    by_session = defaultdict(list)
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            ts = entry.get("timestamp", 0)
            if since_ts and ts < since_ts * 1000:  # history uses ms
                continue

            sid = entry.get("sessionId", "")
            if sid:
                by_session[sid].append({
                    "timestamp": datetime.fromtimestamp(
                        ts / 1000, tz=timezone.utc
                    ).isoformat() if ts else "",
                    "display": entry.get("display", ""),
                    "project": entry.get("project", ""),
                })

    return dict(by_session)


def get_session_labels(since_ts: float = 0) -> dict[str, dict]:
    """Get first and last display text for each session.
    Returns dict of session_id -> {first_display, last_display, prompt_count, project}.
    """
    by_session = load_history(since_ts)
    labels = {}
    for sid, entries in by_session.items():
        entries.sort(key=lambda e: e["timestamp"])
        labels[sid] = {
            "first_display": entries[0]["display"],
            "last_display": entries[-1]["display"],
            "prompt_count": len(entries),
            "project": entries[0]["project"],
            "prompts": entries,
        }
    return labels
