"""sx-extract: Deep extraction of session data to JSON.

Fully parses session JSONL files and produces rich extractions.

Usage:
    sx-extract SESSION_ID [SESSION_ID ...]
    sx-extract --from-index [--new-only]
    sx-extract SESSION_ID --with-subagents
"""
from __future__ import annotations
import argparse
import json
import os
import sys


from session_explorer.parse_session import parse_session_full
from session_explorer.enrich_ccusage import get_session_cost, ccusage_available
from session_explorer.models import save_json
from session_explorer import config as cfg

INDEX_FILE = cfg.index_file()


def find_session_in_index(session_id_prefix: str) -> dict | None:
    """Find a session in the index by ID prefix."""
    if not os.path.exists(INDEX_FILE):
        return None
    with open(INDEX_FILE) as f:
        index = json.load(f)
    for s in index.get("sessions", []):
        if s["session_id"].startswith(session_id_prefix):
            return s
    return None


def find_session_log(session_id_prefix: str) -> str | None:
    """Find a session log file by ID prefix, searching ~/.claude/projects/."""
    import glob
    base = cfg.projects_dir()
    for proj_dir in os.listdir(base):
        proj_path = os.path.join(base, proj_dir)
        if not os.path.isdir(proj_path):
            continue
        for fname in os.listdir(proj_path):
            if fname.endswith(".jsonl") and fname.startswith(session_id_prefix):
                return os.path.join(proj_path, fname)
    return None


def extract_session(session_id: str, log_file: str = None,
                    with_subagents: bool = False,
                    max_entries: int = 0,
                    index_entry: dict = None) -> dict:
    """Extract full session data."""
    # Find log file
    if not log_file:
        idx = find_session_in_index(session_id)
        if idx:
            log_file = idx["files"]["log"]
            index_entry = idx
        else:
            log_file = find_session_log(session_id)

    if not log_file or not os.path.exists(log_file):
        raise FileNotFoundError(f"Session log not found for {session_id}")

    print(f"Extracting {session_id[:8]}... ({os.path.getsize(log_file)//1024}K)", file=sys.stderr)

    # Full parse
    parsed = parse_session_full(log_file, max_entries=max_entries)

    # Build extraction
    extraction = {
        "session_id": session_id,
        "slug": parsed.get("slug", ""),
        "log_file": log_file,
        "first_entry_ts": parsed["first_ts"],
        "last_entry_ts": parsed["last_ts"],
        "duration_minutes": parsed["duration_minutes"],
        "total_entries": parsed["total_entries"],
        "user_messages": parsed["user_messages"],
        "assistant_messages": parsed["assistant_messages"],
        "tool_timeline": parsed["tool_timeline"],
        "tool_summary": parsed["tool_summary"],
        "files_touched": parsed["files_touched"],
    }

    # Add index metadata if available
    if index_entry:
        extraction["project_path"] = index_entry.get("project_path", "")
        extraction["project_name"] = index_entry.get("project_name", "")
        extraction["status"] = index_entry.get("process", {}).get("status", "unknown")
        extraction["cost"] = index_entry.get("cost")
        extraction["subagent_count"] = index_entry["files"].get("subagent_count", 0)
    else:
        # Try to get cost
        if ccusage_available():
            extraction["cost"] = get_session_cost(session_id)

    # Extract subagent details
    if with_subagents:
        subagent_dir = ""
        if index_entry:
            subagent_dir = index_entry["files"].get("subagent_dir", "")
        else:
            # Derive from log file path
            parent_dir = os.path.dirname(log_file)
            sid_dir = os.path.join(parent_dir, session_id, "subagents")
            if os.path.isdir(sid_dir):
                subagent_dir = sid_dir

        if subagent_dir and os.path.isdir(subagent_dir):
            extraction["subagent_details"] = extract_subagents(subagent_dir, max_entries)
        else:
            extraction["subagent_details"] = []

    return extraction


def extract_subagents(subagent_dir: str, max_entries: int = 0) -> list[dict]:
    """Extract summary data from subagent logs."""
    agents = []
    for fname in sorted(os.listdir(subagent_dir)):
        if not fname.endswith(".meta.json"):
            continue

        agent_id = fname.replace("agent-", "").replace(".meta.json", "")
        meta_path = os.path.join(subagent_dir, fname)
        log_path = os.path.join(subagent_dir, f"agent-{agent_id}.jsonl")

        try:
            with open(meta_path) as f:
                meta = json.load(f)
        except (json.JSONDecodeError, IOError):
            meta = {}

        agent_info = {
            "agent_id": agent_id,
            "agent_type": meta.get("agentType", ""),
            "description": meta.get("description", ""),
            "log_file": log_path,
            "log_size_bytes": os.path.getsize(log_path) if os.path.exists(log_path) else 0,
        }

        # Quick parse the subagent log for basic stats
        if os.path.exists(log_path) and os.path.getsize(log_path) > 0:
            try:
                parsed = parse_session_full(log_path, max_entries=max_entries or 200)
                agent_info["duration_minutes"] = parsed["duration_minutes"]
                agent_info["tool_summary"] = parsed["tool_summary"]
                agent_info["user_message_count"] = len(parsed["user_messages"])
                agent_info["assistant_message_count"] = len(parsed["assistant_messages"])
                # Get the initial prompt (first user message)
                if parsed["user_messages"]:
                    agent_info["prompt"] = parsed["user_messages"][0]["content"][:500]
                # Get the final response
                if parsed["assistant_messages"]:
                    agent_info["final_response"] = parsed["assistant_messages"][-1]["content"][:500]
            except Exception as e:
                agent_info["parse_error"] = str(e)

        agents.append(agent_info)

    return agents


def main():
    parser = argparse.ArgumentParser(description="Extract Claude Code session data")
    parser.add_argument("session_ids", nargs="*", help="Session ID(s) or prefixes")
    parser.add_argument("--from-index", action="store_true",
                        help="Extract all sessions from index.json")
    parser.add_argument("--new-only", action="store_true",
                        help="Only extract sessions not yet extracted")
    parser.add_argument("--with-subagents", action="store_true",
                        help="Also extract subagent logs")
    parser.add_argument("--max-entries", type=int, default=0,
                        help="Limit entries parsed per session (0=all)")
    parser.add_argument("--output-dir", "-o", default=cfg.extractions_dir(),
                        help="Output directory for extractions")
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)

    session_ids = []

    if args.from_index:
        if not os.path.exists(INDEX_FILE):
            print("ERROR: index.json not found. Run sx-index first.", file=sys.stderr)
            sys.exit(1)
        with open(INDEX_FILE) as f:
            index = json.load(f)
        for s in index["sessions"]:
            sid = s["session_id"]
            out_path = os.path.join(args.output_dir, f"{sid[:8]}.json")
            if args.new_only and os.path.exists(out_path):
                continue
            session_ids.append((sid, s["files"]["log"], s))
    else:
        if not args.session_ids:
            parser.print_help()
            sys.exit(1)
        for sid_prefix in args.session_ids:
            idx = find_session_in_index(sid_prefix)
            if idx:
                session_ids.append((idx["session_id"], idx["files"]["log"], idx))
            else:
                log = find_session_log(sid_prefix)
                if log:
                    full_sid = os.path.basename(log).replace(".jsonl", "")
                    session_ids.append((full_sid, log, None))
                else:
                    print(f"WARNING: Session {sid_prefix} not found", file=sys.stderr)

    print(f"Extracting {len(session_ids)} sessions...", file=sys.stderr)

    for sid, log_file, idx_entry in session_ids:
        try:
            extraction = extract_session(
                sid, log_file,
                with_subagents=args.with_subagents,
                max_entries=args.max_entries,
                index_entry=idx_entry,
            )
            out_path = os.path.join(args.output_dir, f"{sid[:8]}.json")
            save_json(extraction, out_path)
            print(f"  -> {out_path}", file=sys.stderr)
        except Exception as e:
            print(f"  ERROR extracting {sid[:8]}: {e}", file=sys.stderr)

    print(f"\nDone. {len(session_ids)} sessions extracted.", file=sys.stderr)


if __name__ == "__main__":
    main()
