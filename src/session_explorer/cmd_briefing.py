"""Generate compact briefing for LLM consumption.

Scopes by project and date range, filters noise, optionally triggers
on-demand extraction and summarization, then outputs a compact data
package optimized for agent consumption.

Usage:
    sx briefing <project>                        # last 7 days
    sx briefing all                              # all projects, last 7 days
    sx briefing <project> --since 20260314
    sx briefing <project> --summarize            # extract + summarize first
    sx briefing <project> --summarize --yes      # skip confirmation
"""
from __future__ import annotations
import argparse
import os
import sys
from datetime import datetime, timedelta

from session_explorer import config as cfg
from session_explorer.models import load_json, save_json
from session_explorer.session_filter import (
    classify_session, filter_by_date, normalize_date,
)

INDEX_FILE = cfg.index_file()
SESSIONS_DIR = cfg.extractions_dir()


def _load_index():
    if not os.path.exists(INDEX_FILE):
        print("ERROR: index.json not found. Run sx index first.", file=sys.stderr)
        sys.exit(1)
    return load_json(INDEX_FILE)


def _load_extraction(session_id: str) -> dict | None:
    path = os.path.join(SESSIONS_DIR, f"{session_id[:8]}.json")
    if os.path.exists(path):
        return load_json(path)
    return None


def _fmt_size(b: int) -> str:
    if b > 1_048_576:
        return f"{b / 1_048_576:.1f}M"
    if b > 1024:
        return f"{b / 1024:.0f}K"
    return f"{b}B"


def _process_unsummarized(unsummarized, args):
    """Extract and summarize unsummarized sessions.

    Returns list of (index_entry, extraction) tuples for successfully processed sessions.
    """
    from session_explorer.cmd_extract import extract_session
    from session_explorer.cmd_summary import summarize_session

    total = len(unsummarized)
    needs_extract = sum(1 for _, ext in unsummarized if ext is None)

    est_cost = total * 4000 * 0.80 / 1_000_000 + total * 400 * 4.0 / 1_000_000
    est_minutes = max(1, total * 3 / 60)

    print(f"\n  Processing {total} sessions "
          f"({needs_extract} need extraction, {total} need summary)",
          file=sys.stderr)
    print(f"  Estimated: ~{est_minutes:.0f} minutes, ~${est_cost:.2f}",
          file=sys.stderr)

    if not args.yes:
        try:
            response = input("  Continue? [y/N] ")
            if response.lower() not in ("y", "yes"):
                print("  Skipping summarization.", file=sys.stderr)
                return []
        except (EOFError, KeyboardInterrupt):
            print("\n  Skipping summarization.", file=sys.stderr)
            return []

    results = []
    os.makedirs(SESSIONS_DIR, exist_ok=True)

    for s, ext in unsummarized:
        sid = s["session_id"]
        sid8 = sid[:8]

        try:
            # Extract if needed
            if ext is None:
                ext = extract_session(sid, s["files"]["log"], index_entry=s)
                out_path = os.path.join(SESSIONS_DIR, f"{sid8}.json")
                save_json(ext, out_path)

            # Summarize
            print(f"  [{sid8}] Summarizing...", file=sys.stderr, end=" ")
            summary = summarize_session(ext, model=args.model)
            ext["summary"] = summary
            out_path = os.path.join(SESSIONS_DIR, f"{sid8}.json")
            save_json(ext, out_path)

            one_line = summary.get("one_line", "?")
            print(f"OK — {one_line}", file=sys.stderr)
            results.append((s, ext))

        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)

    print(f"  Processed {len(results)}/{total} sessions.\n", file=sys.stderr)
    return results


def _print_session(kind, s, ext):
    """Print a single session entry in the briefing."""
    sid = s["session_id"][:8]
    timing = s.get("timing", {})
    date = (timing.get("last_entry", "") or timing.get("first_entry", ""))[:10]
    dur = timing.get("duration_minutes", 0)
    log_size = _fmt_size(s["files"]["log_size_bytes"])
    subs = s["files"].get("subagent_count", 0)
    proc = s["process"]["status"]
    running = " [RUNNING]" if proc == "running" else ""

    header = f"[{sid}] {date} | {dur:.0f}m | {log_size} log | {subs} subs{running}"

    if kind == "summarized" and ext and ext.get("summary"):
        summary = ext["summary"]
        print(header)
        print(f"  {summary.get('one_line', '?')}")

        for b in summary.get("bullets", []):
            print(f"  - {b}")

        followups = summary.get("followups", [])
        if followups:
            print("  Follow-ups:")
            for fu in followups:
                print(f"    -> {fu}")

        decisions = summary.get("key_decisions", [])
        if decisions:
            print(f"  Decisions: {'; '.join(decisions)}")

        print()
    else:
        # Unsummarized — show index-level data
        print(f"{header} [NOT SUMMARIZED]")
        opening = s.get("opening_prompt", "?")
        if len(opening) > 100:
            opening = opening[:100] + "..."
        print(f"  Opening: \"{opening}\"")
        stats = s.get("stats", {})
        ut = stats.get("user_turns", 0)
        at = stats.get("assistant_turns", 0)
        tu = stats.get("tool_uses", 0)
        print(f"  Stats: {ut} user turns, {at} assistant turns, {tu} tool uses")
        print()


def _output_briefing(proj_display, since_display, until_display,
                     summarized, unsummarized, noise_count, project_filter):
    """Output the briefing data package to stdout."""
    total = len(summarized) + len(unsummarized)
    print(f"Briefing: {proj_display} | {since_display} → {until_display}")
    print(f"{total} substantive sessions | {noise_count} noise filtered")
    print()

    # Combine and sort by date
    all_sessions = []
    for s, ext in summarized:
        all_sessions.append(("summarized", s, ext))
    for s, ext in unsummarized:
        all_sessions.append(("unsummarized", s, ext))

    def sort_key(item):
        _, s, _ = item
        timing = s.get("timing", {})
        return timing.get("last_entry", "") or timing.get("first_entry", "") or ""

    all_sessions.sort(key=sort_key)

    # Group by project if showing all
    if not project_filter:
        by_project = {}
        for kind, s, ext in all_sessions:
            proj = s.get("project_name", "?")
            by_project.setdefault(proj, []).append((kind, s, ext))

        for proj in sorted(by_project):
            items = by_project[proj]
            print(f"=== {proj} ({len(items)} sessions) ===")
            print()
            for kind, s, ext in items:
                _print_session(kind, s, ext)
    else:
        for kind, s, ext in all_sessions:
            _print_session(kind, s, ext)

    # Footer hint
    unsummarized_count = len(unsummarized)
    if unsummarized_count > 0:
        proj_arg = project_filter or "all"
        print(f"{unsummarized_count} sessions need summarization."
              f" Run: sx briefing {proj_arg} --summarize")


def main():
    parser = argparse.ArgumentParser(
        description="Generate compact briefing for LLM consumption",
    )
    parser.add_argument("project",
                        help="Project name (or 'all' for all projects)")
    parser.add_argument("--since",
                        help="Start date (YYYYMMDD or YYYY-MM-DD)")
    parser.add_argument("--until",
                        help="End date (YYYYMMDD or YYYY-MM-DD)")
    parser.add_argument("--summarize", action="store_true",
                        help="Extract and summarize unsummarized sessions first")
    parser.add_argument("--model", default="claude-haiku-4-5-20251001",
                        help="Model for summarization (default: haiku)")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="Skip confirmation for summarization")
    args = parser.parse_args()

    # Default to last 7 days
    if not args.since:
        week_ago = datetime.now() - timedelta(days=7)
        args.since = week_ago.strftime("%Y%m%d")

    # Load and filter index
    index = _load_index()
    sessions = index["sessions"]

    # Filter by project
    project_filter = None if args.project == "all" else args.project
    if project_filter:
        sessions = [s for s in sessions
                    if project_filter in s["project_name"]]

    # Filter by date
    sessions = filter_by_date(sessions, args.since, args.until)

    # Classify and separate noise from substantive
    noise_count = 0
    substantive = []
    for s in sessions:
        cls = s.get("session_class") or classify_session(s, "index")
        if cls in ("empty", "failed"):
            noise_count += 1
        else:
            substantive.append(s)

    # Check extraction/summary status
    summarized = []
    unsummarized = []
    for s in substantive:
        sid = s["session_id"][:8]
        ext = _load_extraction(sid)
        if ext and ext.get("summary"):
            summarized.append((s, ext))
        else:
            unsummarized.append((s, ext))

    # Report status to stderr
    since_display = normalize_date(args.since) if args.since else "all time"
    until_display = normalize_date(args.until) if args.until else "now"
    proj_display = args.project if args.project != "all" else "all projects"

    print(f"Briefing: {proj_display} | {since_display} → {until_display}",
          file=sys.stderr)
    print(f"  {len(substantive)} substantive sessions"
          f" | {noise_count} noise filtered", file=sys.stderr)
    print(f"  {len(summarized)} summarized"
          f" | {len(unsummarized)} unsummarized", file=sys.stderr)

    # On-demand processing
    if args.summarize and unsummarized:
        newly_summarized = _process_unsummarized(unsummarized, args)
        summarized.extend(newly_summarized)
        newly_sids = {s["session_id"] for s, _ in newly_summarized}
        unsummarized = [(s, ext) for s, ext in unsummarized
                        if s["session_id"] not in newly_sids]

    # Output briefing to stdout
    _output_briefing(proj_display, since_display, until_display,
                     summarized, unsummarized, noise_count, project_filter)


if __name__ == "__main__":
    main()
