"""Session classification and filtering utilities.

Provides structural classification of sessions based on turn counts
and tool use — no AI/API calls needed. Used for noise suppression
and data preparation across all sx commands.
"""
from __future__ import annotations


def classify_session(session_data: dict, source: str = "index") -> str:
    """Classify a session based on structural signals.

    Args:
        session_data: Index entry or extraction dict.
        source: "index" for index entries, "extraction" for extraction dicts.

    Returns one of:
        "empty"       — 0 user turns, 0 assistant turns
        "failed"      — user spoke but assistant never responded
        "minimal"     — single exchange, no tool use
        "substantive" — real work happened
    """
    if source == "index":
        user_turns = session_data.get("stats", {}).get("user_turns", 0)
        assistant_turns = session_data.get("stats", {}).get("assistant_turns", 0)
        tool_uses = session_data.get("stats", {}).get("tool_uses", 0)
    else:
        user_turns = len(session_data.get("user_messages", []))
        assistant_turns = len(session_data.get("assistant_messages", []))
        tool_uses = sum(session_data.get("tool_summary", {}).values())

    if user_turns == 0 and assistant_turns == 0:
        return "empty"

    if user_turns >= 1 and assistant_turns == 0:
        return "failed"

    if user_turns <= 1 and assistant_turns <= 1 and tool_uses == 0:
        return "minimal"

    return "substantive"


def is_noise(session_data: dict, source: str = "index") -> bool:
    """Check if a session is noise (empty or failed).

    "minimal" sessions are NOT considered noise — they may contain
    a meaningful clarification or decision even if brief.
    """
    return classify_session(session_data, source) in ("empty", "failed")


def filter_by_date(sessions: list[dict], since: str = None,
                   until: str = None) -> list[dict]:
    """Filter sessions by date range.

    Accepts YYYYMMDD or YYYY-MM-DD format for since/until.
    Works with both index entries and extraction dicts.
    """
    if not since and not until:
        return sessions

    since_norm = normalize_date(since) if since else None
    until_norm = normalize_date(until) if until else None

    filtered = []
    for s in sessions:
        date = get_session_date(s)
        if not date:
            if not since_norm:
                filtered.append(s)
            continue
        date_str = date[:10]

        if since_norm and date_str < since_norm:
            continue
        if until_norm and date_str > until_norm:
            continue
        filtered.append(s)

    return filtered


def normalize_date(date_str: str) -> str:
    """Convert YYYYMMDD or YYYY-MM-DD to YYYY-MM-DD."""
    d = date_str.strip()
    if len(d) == 8 and d.isdigit():
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    return d


def get_session_date(session: dict) -> str:
    """Extract date string from a session dict (index or extraction)."""
    timing = session.get("timing", {})
    if timing:
        return timing.get("last_entry", "") or timing.get("first_entry", "")
    return session.get("last_entry_ts", "") or session.get("first_entry_ts", "")
