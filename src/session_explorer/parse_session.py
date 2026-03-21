"""Parse Claude Code session JSONL files."""
from __future__ import annotations
import json
import os
import subprocess
from datetime import datetime, timezone


def read_jsonl_lines(path: str, max_lines: int = 0) -> list[dict]:
    """Read all lines from a JSONL file. If max_lines > 0, read first+last."""
    entries = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return entries


def read_head_tail(path: str, head: int = 10, tail: int = 20) -> tuple[list[dict], list[dict], int]:
    """Read first N and last N lines efficiently. Returns (head_entries, tail_entries, total_lines)."""
    # Count total lines
    result = subprocess.run(["wc", "-l", path], capture_output=True, text=True)
    total = int(result.stdout.strip().split()[0])

    head_entries = []
    tail_entries = []

    with open(path) as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if i < head:
                head_entries.append(entry)
            if i >= total - tail:
                tail_entries.append(entry)

    return head_entries, tail_entries, total


def extract_text_from_message(msg) -> str:
    """Extract plain text from a message content field."""
    if isinstance(msg, str):
        return msg
    if isinstance(msg, dict):
        content = msg.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        parts.append(block.get("text", ""))
            return "\n".join(parts)
    if isinstance(msg, list):
        parts = []
        for block in msg:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts)
    return ""


def is_human_message(entry: dict) -> bool:
    """Determine if a user entry is a real human message vs system-injected."""
    msg = entry.get("message", {})
    if isinstance(msg, dict):
        content = msg.get("content", "")
        # String content = real human message
        if isinstance(content, str) and content.strip():
            return True
        # Array with only tool_result blocks = system feedback
        if isinstance(content, list):
            has_text = any(
                b.get("type") == "text" and b.get("text", "").strip()
                for b in content if isinstance(b, dict)
            )
            return has_text
    elif isinstance(msg, str) and msg.strip():
        return True
    return False


def extract_tool_uses(entry: dict) -> list[dict]:
    """Extract tool use info from an assistant entry."""
    tools = []
    msg = entry.get("message", {})
    if not isinstance(msg, dict):
        return tools
    content = msg.get("content", [])
    if not isinstance(content, list):
        return tools
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            tool_info = {
                "name": block.get("name", ""),
                "id": block.get("id", ""),
            }
            inp = block.get("input", {})
            if isinstance(inp, dict):
                tool_info["description"] = inp.get("description", "")
                # For Agent tool, capture subagent info
                if block.get("name") == "Agent":
                    tool_info["subagent_type"] = inp.get("subagent_type", "")
                    tool_info["subagent_prompt"] = inp.get("prompt", "")[:200]
            tools.append(tool_info)
    return tools


def parse_session_quick(path: str) -> dict:
    """Quick parse: first/last lines only. Returns dict with index-level data."""
    size = os.path.getsize(path)

    # For small files, just read everything
    if size < 500_000:
        entries = read_jsonl_lines(path)
        head_entries = entries[:10]
        tail_entries = entries[-20:]
        total = len(entries)
    else:
        head_entries, tail_entries, total = read_head_tail(path)

    all_preview = head_entries + tail_entries

    # Extract slug from any entry
    slug = ""
    for e in all_preview:
        slug = e.get("slug", "")
        if slug:
            break

    # Timestamps
    first_ts = head_entries[0].get("timestamp", "") if head_entries else ""
    last_ts = tail_entries[-1].get("timestamp", "") if tail_entries else ""

    # Duration
    duration_minutes = 0.0
    if first_ts and last_ts:
        try:
            t1 = datetime.fromisoformat(first_ts.replace("Z", "+00:00"))
            t2 = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            duration_minutes = round((t2 - t1).total_seconds() / 60, 1)
        except (ValueError, TypeError):
            pass

    # Count entry types across all preview entries
    user_turns = 0
    assistant_turns = 0
    tool_uses = 0
    opening_prompt = ""
    last_prompt = ""

    # For full count we need to scan all entries if small, otherwise estimate
    if size < 500_000:
        for e in entries:
            etype = e.get("type", "")
            if etype == "user" and is_human_message(e):
                text = extract_text_from_message(e.get("message", {}))
                if text.strip():
                    user_turns += 1
                    if not opening_prompt:
                        opening_prompt = text[:300]
                    last_prompt = text[:300]
            elif etype == "assistant":
                text = extract_text_from_message(e.get("message", {}))
                if text.strip():
                    assistant_turns += 1
                tool_uses += len(extract_tool_uses(e))
    else:
        # Estimate from head+tail
        for e in head_entries:
            etype = e.get("type", "")
            if etype == "user" and is_human_message(e):
                text = extract_text_from_message(e.get("message", {}))
                if text.strip() and not opening_prompt:
                    opening_prompt = text[:300]

        for e in reversed(tail_entries):
            etype = e.get("type", "")
            if etype == "user" and is_human_message(e):
                text = extract_text_from_message(e.get("message", {}))
                if text.strip() and not last_prompt:
                    last_prompt = text[:300]
                    break

        # Rough counts from preview
        for e in all_preview:
            etype = e.get("type", "")
            if etype == "user" and is_human_message(e):
                user_turns += 1
            elif etype == "assistant":
                text = extract_text_from_message(e.get("message", {}))
                if text.strip():
                    assistant_turns += 1
                tool_uses += len(extract_tool_uses(e))

    return {
        "slug": slug,
        "first_ts": first_ts,
        "last_ts": last_ts,
        "duration_minutes": duration_minutes,
        "total_entries": total,
        "user_turns": user_turns,
        "assistant_turns": assistant_turns,
        "tool_uses": tool_uses,
        "opening_prompt": opening_prompt,
        "last_prompt": last_prompt,
    }


def parse_session_full(path: str, max_entries: int = 0) -> dict:
    """Full parse: every entry. Returns dict with all extractable data."""
    entries = read_jsonl_lines(path)
    if max_entries > 0 and len(entries) > max_entries:
        # Keep first half and last half of max_entries
        half = max_entries // 2
        entries = entries[:half] + entries[-half:]

    user_messages = []
    assistant_messages = []
    tool_timeline = []
    tool_counts = {}
    files_touched = []
    user_idx = 0
    asst_idx = 0
    asst_turn = 0

    slug = ""
    first_ts = entries[0].get("timestamp", "") if entries else ""
    last_ts = entries[-1].get("timestamp", "") if entries else ""

    for e in entries:
        if not slug:
            slug = e.get("slug", "")

        etype = e.get("type", "")
        ts = e.get("timestamp", "")

        if etype == "user" and is_human_message(e):
            text = extract_text_from_message(e.get("message", {}))
            if text.strip():
                user_idx += 1
                user_messages.append({
                    "index": user_idx,
                    "timestamp": ts,
                    "content": text,
                    "is_human": True,
                })

        elif etype == "assistant":
            text = extract_text_from_message(e.get("message", {}))
            tools = extract_tool_uses(e)

            if text.strip() or tools:
                asst_idx += 1
                asst_turn += 1
                tool_names = [t["name"] for t in tools]
                if text.strip():
                    assistant_messages.append({
                        "index": asst_idx,
                        "timestamp": ts,
                        "content": text,
                        "model": e.get("message", {}).get("model", ""),
                        "stop_reason": e.get("message", {}).get("stop_reason", ""),
                        "tools_called": tool_names,
                    })

                for t in tools:
                    name = t["name"]
                    tool_counts[name] = tool_counts.get(name, 0) + 1
                    tool_timeline.append({
                        "timestamp": ts,
                        "tool": name,
                        "description": t.get("description", ""),
                        "assistant_turn": asst_turn,
                    })

        elif etype == "file-history-snapshot":
            snapshot = e.get("snapshot", {})
            backups = snapshot.get("trackedFileBackups", {})
            for fpath in backups:
                if fpath not in files_touched:
                    files_touched.append(fpath)

    # Duration
    duration_minutes = 0.0
    if first_ts and last_ts:
        try:
            t1 = datetime.fromisoformat(first_ts.replace("Z", "+00:00"))
            t2 = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            duration_minutes = round((t2 - t1).total_seconds() / 60, 1)
        except (ValueError, TypeError):
            pass

    return {
        "slug": slug,
        "first_ts": first_ts,
        "last_ts": last_ts,
        "duration_minutes": duration_minutes,
        "total_entries": len(entries),
        "user_messages": user_messages,
        "assistant_messages": assistant_messages,
        "tool_timeline": tool_timeline,
        "tool_summary": tool_counts,
        "files_touched": files_touched,
    }
