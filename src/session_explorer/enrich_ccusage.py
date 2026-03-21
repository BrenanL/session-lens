"""Enrich session data with ccusage cost/token information."""
from __future__ import annotations
import json
import subprocess
import shutil


def ccusage_available() -> bool:
    return shutil.which("ccusage") is not None


def get_session_cost(session_id: str) -> dict | None:
    """Get cost data for a specific session from ccusage."""
    if not ccusage_available():
        return None

    try:
        result = subprocess.run(
            ["ccusage", "session", "--id", session_id, "--json", "--offline"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return None

        data = json.loads(result.stdout)
        entries = data.get("entries", [])

        total_input = sum(e.get("inputTokens", 0) for e in entries)
        total_output = sum(e.get("outputTokens", 0) for e in entries)
        total_cache_create = sum(e.get("cacheCreationTokens", 0) for e in entries)
        total_cache_read = sum(e.get("cacheReadTokens", 0) for e in entries)
        models = list(set(e.get("model", "") for e in entries if e.get("model")))

        return {
            "total_usd": data.get("totalCost", 0),
            "total_tokens": data.get("totalTokens", 0),
            "models_used": models,
            "input_tokens": total_input,
            "output_tokens": total_output,
            "cache_create_tokens": total_cache_create,
            "cache_read_tokens": total_cache_read,
            "entry_count": len(entries),
        }
    except (subprocess.TimeoutExpired, json.JSONDecodeError, Exception):
        return None


def get_bulk_costs(since_date: str) -> dict[str, dict] | None:
    """Get cost data for all sessions since a date (YYYYMMDD format).
    Returns dict of project_path -> list of daily cost records.
    """
    if not ccusage_available():
        return None

    try:
        result = subprocess.run(
            ["ccusage", "daily", "--since", since_date, "--json",
             "--offline", "--instances"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return None

        data = json.loads(result.stdout)
        return data.get("projects", {})
    except (subprocess.TimeoutExpired, json.JSONDecodeError, Exception):
        return None
