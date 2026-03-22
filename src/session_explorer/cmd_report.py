"""Visualize and query session-explorer data.

Usage:
    sx overview                         # all sessions grouped by project and status
    sx attention                        # stalled / in-progress / needs-attention only
    sx followups                        # all follow-up items across sessions
    sx timeline                         # day-by-day view of what happened
    sx lost                             # sessions that closed with unfinished work
    sx lost --known ID,ID,ID            # exclude sessions you're already tracking
    sx project <name>                   # deep dive on one project
    sx session <id>                     # full detail on one session
    sx topics                           # sessions grouped by topic tags
    sx costs                            # cost breakdown (requires --with-costs index)

All reports support:
    --since DATE    Filter sessions from date (YYYYMMDD or YYYY-MM-DD)
    --until DATE    Filter sessions until date (YYYYMMDD or YYYY-MM-DD)
    --all           Include noise sessions (empty/failed) that are hidden by default
"""
from __future__ import annotations
import argparse
import json
import os
import sys
from collections import defaultdict

from session_explorer import config as cfg
from session_explorer.session_filter import (
    is_noise, filter_by_date, classify_session,
)

INDEX_FILE = cfg.index_file()
SESSIONS_DIR = cfg.extractions_dir()


def load_index():
    if not os.path.exists(INDEX_FILE):
        print("ERROR: index.json not found. Run sx index first.", file=sys.stderr)
        sys.exit(1)
    return json.load(open(INDEX_FILE))


def load_extraction(session_id: str) -> dict | None:
    path = os.path.join(SESSIONS_DIR, f"{session_id[:8]}.json")
    if os.path.exists(path):
        return json.load(open(path))
    return None


def load_all_extractions() -> list[dict]:
    results = []
    if not os.path.isdir(SESSIONS_DIR):
        return results
    for f in sorted(os.listdir(SESSIONS_DIR)):
        if f.endswith(".json"):
            results.append(json.load(open(os.path.join(SESSIONS_DIR, f))))
    return results


def _apply_filters_index(sessions: list[dict], filters: dict) -> list[dict]:
    """Apply date and noise filters to index-format sessions."""
    if not filters:
        return sessions
    result = sessions
    if not filters.get("show_all"):
        result = [s for s in result if not is_noise(s, "index")]
    result = filter_by_date(result, filters.get("since"), filters.get("until"))
    return result


def _apply_filters_extraction(extractions: list[dict], filters: dict) -> list[dict]:
    """Apply date and noise filters to extraction-format sessions."""
    if not filters:
        return extractions
    result = extractions
    if not filters.get("show_all"):
        result = [e for e in result if not is_noise(e, "extraction")]
    result = filter_by_date(result, filters.get("since"), filters.get("until"))
    return result


def fmt_size(b: int) -> str:
    if b > 1_048_576:
        return f"{b/1_048_576:.1f}M"
    if b > 1024:
        return f"{b/1024:.0f}K"
    return f"{b}B"


# ---------------------------------------------------------------------------
# Report: overview
# ---------------------------------------------------------------------------
def report_overview(filters=None):
    """All sessions grouped by project and status."""
    idx = load_index()
    sessions = _apply_filters_index(idx["sessions"], filters)

    by_proj = defaultdict(lambda: defaultdict(list))

    for s in sessions:
        sid = s["session_id"][:8]
        ext = load_extraction(sid)
        if ext and ext.get("summary"):
            summary = ext["summary"]
            status = summary.get("status", "?")
            one_line = summary.get("one_line", "?")
        else:
            status = "?"
            one_line = s.get("opening_prompt", "?")[:80]

        date = s["timing"]["last_entry"][:10] if s["timing"]["last_entry"] else "?"
        proc = s["process"]["status"]
        by_proj[s["project_name"]][status].append((sid, one_line, date, proc))

    total = len(sessions)
    print(f"Session Overview — {total} sessions\n")

    for proj in sorted(by_proj):
        counts = {k: len(v) for k, v in by_proj[proj].items()}
        total_proj = sum(counts.values())
        status_str = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
        print(f"=== {proj} ({total_proj}) — {status_str} ===")

        for status in ["needs-attention", "stalled", "in-progress", "completed", "?"]:
            items = by_proj[proj].get(status, [])
            if not items:
                continue
            for sid, line, date, proc in items:
                marker = {"needs-attention": "!!", "stalled": "! ", "in-progress": ">>",
                          "completed": "  ", "?": "? "}[status]
                running = " [RUNNING]" if proc == "running" else ""
                print(f"  {marker} {sid} ({date}){running} {line}")
        print()


# ---------------------------------------------------------------------------
# Report: attention
# ---------------------------------------------------------------------------
def report_attention(filters=None):
    """Sessions needing attention (stalled / in-progress / needs-attention)."""
    extractions = load_all_extractions()
    extractions = _apply_filters_extraction(extractions, filters)

    attention = []
    for d in extractions:
        s = d.get("summary", {})
        if s.get("status") in ("stalled", "in-progress", "needs-attention"):
            attention.append(d)

    if not attention:
        print("No sessions need attention.")
        return

    print(f"{len(attention)} sessions need attention:\n")
    for d in attention:
        s = d["summary"]
        sid = d["session_id"][:8]
        full_sid = d["session_id"]
        proj = d.get("project_name", "?")
        print(f"[{sid}] {proj} — {s['status']}")
        print(f"  {s.get('one_line', '?')}")
        print(f"  Reason: {s.get('status_reason', '?')}")
        for fu in s.get("followups", []):
            print(f"    -> {fu}")
        print(f"  Resume: claude --resume {full_sid}")
        print()


# ---------------------------------------------------------------------------
# Report: followups
# ---------------------------------------------------------------------------
def report_followups(filters=None):
    """All follow-up items across sessions."""
    extractions = load_all_extractions()
    extractions = _apply_filters_extraction(extractions, filters)

    total = 0
    for d in extractions:
        s = d.get("summary", {})
        fups = s.get("followups", [])
        if not fups:
            continue
        sid = d["session_id"][:8]
        proj = d.get("project_name", "?")
        status = s.get("status", "?")
        print(f"[{sid}] {proj} ({status})")
        for fu in fups:
            print(f"  -> {fu}")
            total += 1
        print()

    print(f"--- {total} follow-ups across {len(extractions)} sessions ---")


# ---------------------------------------------------------------------------
# Report: timeline
# ---------------------------------------------------------------------------
def report_timeline(filters=None):
    """Day-by-day timeline of sessions."""
    extractions = load_all_extractions()
    extractions = _apply_filters_extraction(extractions, filters)

    by_day = defaultdict(list)

    for d in extractions:
        date = d.get("last_entry_ts", "")[:10]
        if not date:
            date = d.get("first_entry_ts", "")[:10]
        s = d.get("summary", {})
        by_day[date].append({
            "sid": d["session_id"][:8],
            "project": d.get("project_name", "?"),
            "one_line": s.get("one_line", d.get("user_messages", [{}])[0].get("content", "?")[:60] if d.get("user_messages") else "?"),
            "status": s.get("status", "?"),
            "duration": d.get("duration_minutes", 0),
        })

    for day in sorted(by_day):
        items = by_day[day]
        print(f"\n--- {day} ({len(items)} sessions) ---")
        for item in sorted(items, key=lambda x: x["project"]):
            marker = {"needs-attention": "!!", "stalled": "! ", "in-progress": ">>",
                       "completed": "  "}.get(item["status"], "? ")
            dur = f"{item['duration']:.0f}m" if item["duration"] else "?"
            print(f"  {marker} [{item['sid']}] {item['project']:30} ({dur:>5}) {item['one_line']}")


# ---------------------------------------------------------------------------
# Report: lost
# ---------------------------------------------------------------------------
def report_lost(known_ids: set[str] = None, filters=None):
    """Sessions that closed with unfinished work and aren't being tracked."""
    if known_ids is None:
        known_ids = set()

    idx = load_index()
    extractions = load_all_extractions()
    extractions = _apply_filters_extraction(extractions, filters)

    # Build set of currently running session IDs
    running_sids = set()
    for s in idx["sessions"]:
        if s["process"]["status"] == "running":
            running_sids.add(s["session_id"][:8])

    lost = []
    for d in extractions:
        sid8 = d["session_id"][:8]
        full_sid = d["session_id"]

        # Skip if running, or if user says they know about it
        if sid8 in running_sids:
            continue
        if sid8 in known_ids or full_sid in known_ids:
            continue
        # Check any prefix match
        if any(full_sid.startswith(k) or k.startswith(sid8) for k in known_ids):
            continue

        s = d.get("summary", {})
        status = s.get("status", "?")
        if status == "completed":
            continue

        lost.append(d)

    if not lost:
        print("No lost sessions found. Everything is either completed, running, or tracked.")
        return

    print(f"{len(lost)} sessions with unfinished work that you're not tracking:\n")
    for d in lost:
        s = d.get("summary", {})
        sid = d["session_id"][:8]
        full_sid = d["session_id"]
        proj = d.get("project_name", "?")
        date = d.get("last_entry_ts", "")[:10]
        print(f"[{sid}] {proj} ({date}) — {s.get('status', '?')}")
        print(f"  {s.get('one_line', '?')}")
        for fu in s.get("followups", [])[:3]:
            print(f"    -> {fu}")
        print(f"  Resume: claude --resume {full_sid}")
        print()


# ---------------------------------------------------------------------------
# Report: project
# ---------------------------------------------------------------------------
def report_project(project_name: str, filters=None):
    """Deep dive on one project."""
    idx = load_index()
    project_sessions = [s for s in idx["sessions"] if project_name in s["project_name"]]

    if not project_sessions:
        # Check if they passed a session ID instead of a project name
        import re
        if re.match(r'^[0-9a-f]{8}', project_name):
            ext = load_extraction(project_name)
            if ext:
                print(f"'{project_name}' looks like a session ID. Did you mean: sx session {project_name}", file=sys.stderr)
                print(f"Running that instead...\n", file=sys.stderr)
                report_session(project_name)
                return
        print(f"No sessions found matching '{project_name}'")
        return

    # Apply filters
    project_sessions = _apply_filters_index(project_sessions, filters)

    if not project_sessions:
        print(f"No sessions matching filters for '{project_name}'")
        return

    proj = project_sessions[0]["project_name"]
    print(f"=== {proj} — {len(project_sessions)} sessions ===\n")

    # Memory dir
    memory_dir = project_sessions[0]["files"].get("memory_dir", "")
    if memory_dir and os.path.isdir(memory_dir):
        mem_files = os.listdir(memory_dir)
        print(f"Memory files: {', '.join(mem_files)}")

    # Plan files
    plans = set()
    for s in project_sessions:
        pf = s["files"].get("plan_file", "")
        if pf:
            plans.add(os.path.basename(pf))
    if plans:
        print(f"Plan files: {', '.join(plans)}")
    print()

    for s in project_sessions:
        sid = s["session_id"][:8]
        ext = load_extraction(sid)
        summary = ext.get("summary", {}) if ext else {}
        status = summary.get("status", "?")
        one_line = summary.get("one_line", s.get("opening_prompt", "?")[:60])
        date = s["timing"]["last_entry"][:10] if s["timing"]["last_entry"] else "?"
        dur = s["timing"]["duration_minutes"]
        size = fmt_size(s["files"]["log_size_bytes"])
        subs = s["files"]["subagent_count"]
        proc = s["process"]["status"]

        marker = {"needs-attention": "!!", "stalled": "! ", "in-progress": ">>",
                   "completed": "  "}.get(status, "? ")
        running = " [RUNNING]" if proc == "running" else ""

        print(f"{marker} {sid} ({date}, {dur:.0f}m, {size}, {subs} subs){running}")
        print(f"   {one_line}")
        fups = summary.get("followups", [])
        if fups:
            for fu in fups[:2]:
                print(f"     -> {fu}")
        print()


# ---------------------------------------------------------------------------
# Report: session
# ---------------------------------------------------------------------------
def report_session(session_id: str):
    """Full detail on one session."""
    ext = load_extraction(session_id)
    if not ext:
        print(f"No extraction found for {session_id}. Run sx extract first.")
        return

    sid = ext["session_id"]
    s = ext.get("summary", {})

    print(f"Session: {sid}")
    print(f"Slug: {ext.get('slug', '?')}")
    print(f"Project: {ext.get('project_name', '?')} ({ext.get('project_path', '?')})")
    print(f"Duration: {ext.get('duration_minutes', 0):.0f} minutes")
    print(f"Entries: {ext.get('total_entries', 0)}")
    print(f"Log: {ext.get('log_file', '?')}")
    print()

    if s:
        print(f"Summary: {s.get('one_line', '?')}")
        print(f"Status: {s.get('status', '?')} — {s.get('status_reason', '')}")
        print()
        print("What happened:")
        for b in s.get("bullets", []):
            print(f"  - {b}")
        print()
        if s.get("key_decisions"):
            print("Key decisions:")
            for d in s["key_decisions"]:
                print(f"  * {d}")
            print()
        if s.get("followups"):
            print("Follow-ups:")
            for fu in s["followups"]:
                print(f"  -> {fu}")
            print()
        if s.get("topics"):
            print(f"Topics: {', '.join(s['topics'])}")
            print()

    # Tool usage
    ts = ext.get("tool_summary", {})
    if ts:
        print(f"Tools: {', '.join(f'{k}:{v}' for k, v in sorted(ts.items(), key=lambda x: -x[1]))}")

    # Files touched
    ft = ext.get("files_touched", [])
    if ft:
        print(f"\nFiles touched ({len(ft)}):")
        for f in ft[:15]:
            print(f"  {f}")
        if len(ft) > 15:
            print(f"  ... and {len(ft) - 15} more")

    # Subagents
    sa = ext.get("subagent_details", [])
    if sa:
        print(f"\nSubagents ({len(sa)}):")
        for a in sa[:10]:
            print(f"  [{a.get('agent_type', '?')}] {a.get('description', '?')}")
        if len(sa) > 10:
            print(f"  ... and {len(sa) - 10} more")

    # Cost
    cost = ext.get("cost")
    if cost:
        print(f"\nCost: ${cost.get('total_usd', 0):.2f} | {cost.get('total_tokens', 0):,} tokens")
        print(f"  Models: {', '.join(cost.get('models_used', []))}")

    print(f"\nResume: claude --resume {sid}")


# ---------------------------------------------------------------------------
# Report: topics
# ---------------------------------------------------------------------------
def report_topics(filters=None):
    """Sessions grouped by topic tags."""
    extractions = load_all_extractions()
    extractions = _apply_filters_extraction(extractions, filters)

    by_topic = defaultdict(list)

    for d in extractions:
        s = d.get("summary", {})
        topics = s.get("topics", [])
        sid = d["session_id"][:8]
        proj = d.get("project_name", "?")
        one_line = s.get("one_line", "?")
        status = s.get("status", "?")
        for topic in topics:
            by_topic[topic.lower()].append((sid, proj, one_line, status))

    print(f"{len(by_topic)} topics across {len(extractions)} sessions:\n")
    for topic in sorted(by_topic, key=lambda t: -len(by_topic[t])):
        items = by_topic[topic]
        print(f"[{topic}] ({len(items)} sessions)")
        for sid, proj, line, status in items:
            marker = "*" if status != "completed" else " "
            print(f"  {marker} {sid} {proj}: {line}")
        print()


# ---------------------------------------------------------------------------
# Report: costs
# ---------------------------------------------------------------------------
def report_costs(filters=None):
    """Cost breakdown by project (requires --with-costs index)."""
    idx = load_index()
    sessions = _apply_filters_index(idx["sessions"], filters)

    by_proj = defaultdict(lambda: {"sessions": 0, "cost": 0.0, "tokens": 0})

    has_costs = False
    for s in sessions:
        proj = s["project_name"]
        by_proj[proj]["sessions"] += 1
        cost = s.get("cost")
        if cost:
            has_costs = True
            by_proj[proj]["cost"] += cost.get("total_usd", 0)
            by_proj[proj]["tokens"] += cost.get("total_tokens", 0)

    if not has_costs:
        print("No cost data available. Re-run sx index with --with-costs.")
        return

    print(f"{'Project':<40} {'Sessions':>8} {'Cost':>10} {'Tokens':>14}")
    print("-" * 76)
    total_cost = 0
    total_tokens = 0
    for proj in sorted(by_proj, key=lambda p: -by_proj[p]["cost"]):
        d = by_proj[proj]
        print(f"  {proj:<38} {d['sessions']:>8} ${d['cost']:>9.2f} {d['tokens']:>13,}")
        total_cost += d["cost"]
        total_tokens += d["tokens"]
    print("-" * 76)
    print(f"  {'TOTAL':<38} {sum(d['sessions'] for d in by_proj.values()):>8} ${total_cost:>9.2f} {total_tokens:>13,}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Visualize and query session-explorer data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Reports:
  overview              All sessions grouped by project and status
  attention             Stalled / in-progress / needs-attention sessions
  followups             All follow-up items across sessions
  timeline              Day-by-day view of what happened
  lost                  Sessions with unfinished work you're not tracking
  project <name>        Deep dive on one project
  session <id>          Full detail on one session
  topics                Sessions grouped by topic tags
  costs                 Cost breakdown by project

Filters (all reports):
  --since DATE          Show sessions from date (YYYYMMDD or YYYY-MM-DD)
  --until DATE          Show sessions until date (YYYYMMDD or YYYY-MM-DD)
  --all                 Include noise sessions (empty/failed) hidden by default
        """,
    )
    parser.add_argument("report", help="Report type")
    parser.add_argument("args", nargs="*", help="Report-specific arguments")
    parser.add_argument("--known", help="Comma-separated session IDs you're already tracking (for 'lost' report)")
    parser.add_argument("--since", help="Filter sessions from date (YYYYMMDD or YYYY-MM-DD)")
    parser.add_argument("--until", help="Filter sessions until date (YYYYMMDD or YYYY-MM-DD)")
    parser.add_argument("--all", dest="show_all", action="store_true",
                        help="Include noise sessions (empty/failed) hidden by default")

    args = parser.parse_args()
    report = args.report.lower()

    filters = {
        "since": args.since,
        "until": args.until,
        "show_all": args.show_all,
    }

    if report == "overview":
        report_overview(filters)
    elif report == "attention":
        report_attention(filters)
    elif report == "followups":
        report_followups(filters)
    elif report == "timeline":
        report_timeline(filters)
    elif report == "lost":
        known = set()
        if args.known:
            known = set(args.known.split(","))
        report_lost(known, filters)
    elif report == "project":
        if not args.args:
            print("Usage: sx project <name>", file=sys.stderr)
            sys.exit(1)
        report_project(args.args[0], filters)
    elif report == "session":
        if not args.args:
            print("Usage: sx session <id>", file=sys.stderr)
            sys.exit(1)
        report_session(args.args[0])
    elif report == "topics":
        report_topics(filters)
    elif report == "costs":
        report_costs(filters)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
