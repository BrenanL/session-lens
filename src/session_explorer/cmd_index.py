"""sx-index: Build the session index from Claude Code log files.

Scans ~/.claude/projects/, cross-references history.jsonl and running PIDs,
optionally enriches with ccusage cost data. Produces index.json.

Usage:
    sx-index --since 20260318
    sx-index --project consolidation-run
    sx-index --since 20260318 --with-costs
    sx-index --all
"""
from __future__ import annotations
import argparse
import glob
import json
import os
import sys
from datetime import datetime, timezone

# Add lib to path

from session_explorer.parse_session import parse_session_quick
from session_explorer.parse_history import load_history, get_session_labels
from session_explorer.enrich_ccusage import get_session_cost, ccusage_available
from session_explorer.models import save_json
from session_explorer import config as cfg

PROJECTS_DIR = cfg.projects_dir()
SESSIONS_DIR = cfg.sessions_meta_dir()
PLANS_DIR = cfg.plans_dir()


def get_running_sessions() -> dict[str, dict]:
    """Read ~/.claude/sessions/*.json and check which PIDs are alive.
    Returns dict of session_id -> {pid, cwd, started_at, status}.
    """
    sessions = {}
    pattern = os.path.join(SESSIONS_DIR, "*.json")
    for path in glob.glob(pattern):
        try:
            with open(path) as f:
                data = json.load(f)
            sid = data.get("sessionId", "")
            pid = data.get("pid", 0)
            # Check if process is running
            try:
                os.kill(pid, 0)
                status = "running"
            except (OSError, ProcessLookupError):
                status = "dead"

            sessions[sid] = {
                "pid": pid,
                "cwd": data.get("cwd", ""),
                "started_at": datetime.fromtimestamp(
                    data.get("startedAt", 0) / 1000, tz=timezone.utc
                ).isoformat() if data.get("startedAt") else "",
                "status": status,
            }
        except (json.JSONDecodeError, IOError):
            continue
    return sessions


def get_plan_slugs() -> set[str]:
    """Get set of slugs that have plan files."""
    slugs = set()
    if os.path.isdir(PLANS_DIR):
        for f in os.listdir(PLANS_DIR):
            if f.endswith(".md"):
                slugs.add(f[:-3])
    return slugs


def discover_sessions(since_date: str = None, project_filter: str = None) -> list[dict]:
    """Discover all session JSONL files matching filters.
    Returns list of {session_id, project_encoded, project_name, log_file, log_size, ...}.
    """
    sessions = []

    for proj_dir_name in os.listdir(PROJECTS_DIR):
        proj_path = os.path.join(PROJECTS_DIR, proj_dir_name)
        if not os.path.isdir(proj_path):
            continue

        # Skip pytest dirs
        if "pytest" in proj_dir_name:
            continue

        # Derive project name
        proj_name = proj_dir_name
        for prefix in ["-home-user-tmp-", "-home-user-dev-", "-home-user-"]:
            if proj_name.startswith(prefix):
                proj_name = proj_name[len(prefix):]
                break

        if project_filter and project_filter not in proj_name:
            continue

        # Find session JSONL files (top-level only, not in subagent dirs)
        for fname in os.listdir(proj_path):
            if not fname.endswith(".jsonl"):
                continue

            fpath = os.path.join(proj_path, fname)
            if not os.path.isfile(fpath):
                continue

            # Filter by date
            if since_date:
                mtime = os.path.getmtime(fpath)
                file_date = datetime.fromtimestamp(mtime).strftime("%Y%m%d")
                if file_date < since_date:
                    continue

            session_id = fname[:-6]  # strip .jsonl

            # Check for subagent dir
            subagent_dir = os.path.join(proj_path, session_id, "subagents")
            subagent_count = 0
            if os.path.isdir(subagent_dir):
                subagent_count = len([
                    f for f in os.listdir(subagent_dir) if f.endswith(".jsonl")
                ])

            # Check for tool-results dir
            tool_results_dir = os.path.join(proj_path, session_id, "tool-results")

            # Check for memory dir
            memory_dir = os.path.join(proj_path, "memory")

            # Decode project path from dir name
            project_real_path = "/" + proj_dir_name.replace("-", "/")
            # Fix common patterns
            project_real_path = project_real_path.replace("/home/user/", os.path.expanduser("~/"))

            sessions.append({
                "session_id": session_id,
                "project_encoded": proj_dir_name,
                "project_name": proj_name,
                "project_path": project_real_path,
                "log_file": fpath,
                "log_size_bytes": os.path.getsize(fpath),
                "subagent_dir": subagent_dir if os.path.isdir(subagent_dir) else "",
                "subagent_count": subagent_count,
                "tool_results_dir": tool_results_dir if os.path.isdir(tool_results_dir) else "",
                "memory_dir": memory_dir if os.path.isdir(memory_dir) else "",
            })

    return sessions


def build_subagent_list(subagent_dir: str) -> list[dict]:
    """Read subagent metadata from a session's subagent directory."""
    agents = []
    if not subagent_dir or not os.path.isdir(subagent_dir):
        return agents

    for fname in os.listdir(subagent_dir):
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

        agents.append({
            "agent_id": agent_id,
            "agent_type": meta.get("agentType", ""),
            "description": meta.get("description", ""),
            "log_file": log_path if os.path.exists(log_path) else "",
            "log_size_bytes": os.path.getsize(log_path) if os.path.exists(log_path) else 0,
        })

    return agents


def build_index(since_date: str = None, project_filter: str = None,
                with_costs: bool = False, output_dir: str = None) -> dict:
    """Build the full session index."""
    print(f"Discovering sessions...", file=sys.stderr)
    raw_sessions = discover_sessions(since_date, project_filter)
    print(f"  Found {len(raw_sessions)} session files", file=sys.stderr)

    running_sessions = get_running_sessions()
    print(f"  {sum(1 for s in running_sessions.values() if s['status'] == 'running')} currently running", file=sys.stderr)

    history_labels = get_session_labels(
        since_ts=datetime.strptime(since_date, "%Y%m%d").replace(
            tzinfo=timezone.utc).timestamp() if since_date else 0
    )
    plan_slugs = get_plan_slugs()

    if with_costs and not ccusage_available():
        print("  WARNING: ccusage not found, skipping cost enrichment", file=sys.stderr)
        with_costs = False

    index_entries = []
    for i, sess in enumerate(raw_sessions):
        sid = sess["session_id"]
        print(f"  [{i+1}/{len(raw_sessions)}] Parsing {sid[:8]}... ({sess['log_size_bytes']//1024}K)", file=sys.stderr)

        # Quick parse for conversation data
        try:
            quick = parse_session_quick(sess["log_file"])
        except Exception as e:
            print(f"    ERROR parsing: {e}", file=sys.stderr)
            continue

        # Process info
        proc = running_sessions.get(sid, {})

        # Plan file
        plan_file = ""
        if quick["slug"] and quick["slug"] in plan_slugs:
            plan_file = os.path.join(PLANS_DIR, f"{quick['slug']}.md")

        # Subagents
        subagents = build_subagent_list(sess["subagent_dir"])

        # History prompts
        hist = history_labels.get(sid, {})
        history_prompts = hist.get("prompts", [])

        # Cost
        cost = None
        if with_costs:
            print(f"    Fetching cost data...", file=sys.stderr)
            cost = get_session_cost(sid)

        # Extraction file path
        if output_dir:
            extracted = os.path.join(output_dir, "sessions", f"{sid[:8]}.json")
        else:
            extracted = ""

        entry = {
            "session_id": sid,
            "slug": quick["slug"],
            "project_path": sess["project_path"],
            "project_name": sess["project_name"],
            "project_encoded": sess["project_encoded"],
            "files": {
                "log": sess["log_file"],
                "log_size_bytes": sess["log_size_bytes"],
                "subagent_dir": sess["subagent_dir"],
                "subagent_count": sess["subagent_count"],
                "tool_results_dir": sess["tool_results_dir"],
                "memory_dir": sess["memory_dir"],
                "plan_file": plan_file,
                "extracted": extracted if os.path.exists(extracted) else "",
            },
            "timing": {
                "first_entry": quick["first_ts"],
                "last_entry": quick["last_ts"],
                "duration_minutes": quick["duration_minutes"],
            },
            "stats": {
                "total_entries": quick["total_entries"],
                "user_turns": quick["user_turns"],
                "assistant_turns": quick["assistant_turns"],
                "tool_uses": quick["tool_uses"],
            },
            "process": {
                "pid": proc.get("pid", 0),
                "status": proc.get("status", "unknown"),
                "started_at": proc.get("started_at", ""),
            },
            "opening_prompt": quick["opening_prompt"],
            "last_prompt": quick["last_prompt"],
            "history_prompts": history_prompts,
            "cost": cost,
            "subagents": subagents,
        }
        index_entries.append(entry)

    # Sort by last entry time descending
    index_entries.sort(
        key=lambda e: e["timing"]["last_entry"] or "",
        reverse=True,
    )

    index = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "filter": {
            "since": since_date,
            "project": project_filter,
            "with_costs": with_costs,
        },
        "total_sessions": len(index_entries),
        "sessions": index_entries,
    }

    return index


def main():
    parser = argparse.ArgumentParser(description="Build Claude Code session index")
    parser.add_argument("--since", help="Filter from date (YYYYMMDD)")
    parser.add_argument("--project", "-p", help="Filter to project name substring")
    parser.add_argument("--with-costs", action="store_true", help="Enrich with ccusage cost data")
    parser.add_argument("--output", "-o", help="Output file path",
                        default=cfg.index_file())
    parser.add_argument("--all", action="store_true", help="Index all sessions (no date filter)")
    parser.add_argument("--backup-raw", action="store_true",
                        help="Copy raw JSONL log files to data dir")
    args = parser.parse_args()

    if not args.since and not args.all:
        # Default to last 7 days
        from datetime import timedelta
        week_ago = datetime.now() - timedelta(days=7)
        args.since = week_ago.strftime("%Y%m%d")
        print(f"No --since specified, defaulting to last 7 days ({args.since})", file=sys.stderr)

    cfg.ensure_dirs()
    output_dir = os.path.dirname(os.path.abspath(args.output))

    index = build_index(
        since_date=args.since if not args.all else None,
        project_filter=args.project,
        with_costs=args.with_costs,
        output_dir=output_dir,
    )

    save_json(index, args.output)
    print(f"\nIndex written to {args.output}", file=sys.stderr)
    print(f"  {index['total_sessions']} sessions indexed", file=sys.stderr)

    # Backup raw logs if requested (flag or config)
    if args.backup_raw or cfg.backup_raw_logs():
        import shutil
        raw_dir = cfg.raw_logs_dir()
        backed = 0
        for s in index["sessions"]:
            src = s["files"]["log"]
            if not os.path.exists(src):
                continue
            # Preserve project grouping in backup
            proj = s["project_encoded"]
            dest_dir = os.path.join(raw_dir, proj)
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, os.path.basename(src))
            # Only copy if source is newer or dest doesn't exist
            if not os.path.exists(dest) or os.path.getmtime(src) > os.path.getmtime(dest):
                shutil.copy2(src, dest)
                backed += 1
            # Also backup subagent dir if present
            sub_dir = s["files"].get("subagent_dir", "")
            if sub_dir and os.path.isdir(sub_dir):
                sid = s["session_id"]
                dest_sub = os.path.join(dest_dir, sid, "subagents")
                if not os.path.exists(dest_sub):
                    shutil.copytree(sub_dir, dest_sub)
                    backed += 1
        print(f"  {backed} raw log files backed up to {raw_dir}", file=sys.stderr)

        # Backup memory directories for each project
        mem_backed = 0
        seen_projects = set()
        for s in index["sessions"]:
            proj = s["project_encoded"]
            if proj in seen_projects:
                continue
            seen_projects.add(proj)
            mem_src = s["files"].get("memory_dir", "")
            if not mem_src or not os.path.isdir(mem_src):
                continue
            # Check if there are actual files in it
            mem_files = [f for f in os.listdir(mem_src) if not f.startswith(".")]
            if not mem_files:
                continue
            dest_mem = os.path.join(raw_dir, proj, "memory")
            os.makedirs(dest_mem, exist_ok=True)
            for mf in mem_files:
                src_file = os.path.join(mem_src, mf)
                dest_file = os.path.join(dest_mem, mf)
                if os.path.isfile(src_file):
                    if not os.path.exists(dest_file) or os.path.getmtime(src_file) > os.path.getmtime(dest_file):
                        shutil.copy2(src_file, dest_file)
                        mem_backed += 1
        if mem_backed:
            print(f"  {mem_backed} memory files backed up", file=sys.stderr)

    # Also print a quick summary to stdout
    by_project = {}
    for s in index["sessions"]:
        p = s["project_name"]
        by_project.setdefault(p, []).append(s)

    print(json.dumps({
        "total_sessions": index["total_sessions"],
        "by_project": {p: len(ss) for p, ss in sorted(by_project.items(), key=lambda x: -len(x[1]))},
        "running": sum(1 for s in index["sessions"] if s["process"]["status"] == "running"),
        "dead": sum(1 for s in index["sessions"] if s["process"]["status"] == "dead"),
        "unknown": sum(1 for s in index["sessions"] if s["process"]["status"] == "unknown"),
    }, indent=2))


if __name__ == "__main__":
    main()
