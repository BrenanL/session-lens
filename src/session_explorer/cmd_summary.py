"""Generate AI-powered summaries of extracted sessions.

Uses Claude API (via Claude Code OAuth credentials) to summarize sessions.

Usage:
    sx summary SESSION_ID [SESSION_ID ...]
    sx summary --from-index [--new-only]
    sx summary --from-index --limit 20
"""
from __future__ import annotations
import argparse
import json
import os
import sys


from session_explorer.claude_api import call_claude
from session_explorer.models import save_json, load_json
from session_explorer.session_filter import is_noise
from session_explorer import config as cfg

SESSIONS_DIR = cfg.extractions_dir()
INDEX_FILE = cfg.index_file()
PROMPT_FILE = os.path.join(cfg.prompts_dir(), "summarize-session.md")


def load_prompt_template() -> str:
    with open(PROMPT_FILE) as f:
        return f.read()


def build_prompt(extraction: dict) -> str:
    """Fill in the prompt template with session data."""
    template = load_prompt_template()

    # User messages
    user_msgs = extraction.get("user_messages", [])
    all_user_text = ""
    for msg in user_msgs:
        content = msg["content"]
        # Truncate very long messages
        if len(content) > 1000:
            content = content[:1000] + "... [truncated]"
        all_user_text += f"\n### Turn {msg['index']} [{msg['timestamp']}]\n{content}\n"

    # Last 3 assistant messages
    asst_msgs = extraction.get("assistant_messages", [])
    last_asst_text = ""
    for msg in asst_msgs[-3:]:
        content = msg["content"]
        if len(content) > 1500:
            content = content[:1500] + "... [truncated]"
        last_asst_text += f"\n### Turn {msg['index']} [{msg['timestamp']}]\n{content}\n"

    # Tool summary
    tool_summary = extraction.get("tool_summary", {})
    tool_str = ", ".join(f"{k}: {v}" for k, v in sorted(tool_summary.items(), key=lambda x: -x[1]))

    # Subagents
    subagent_list = ""
    for sa in extraction.get("subagent_details", []):
        subagent_list += f"- [{sa.get('agent_type', '?')}] {sa.get('description', '?')}\n"
    if not subagent_list:
        subagent_count = extraction.get("subagent_count", 0)
        if subagent_count:
            subagent_list = f"({subagent_count} subagents, details not extracted)"
        else:
            subagent_list = "(none)"

    # Files
    files_touched = extraction.get("files_touched", [])
    files_str = "\n".join(f"- {f}" for f in files_touched[:20]) if files_touched else "(none tracked)"

    # Cost
    cost = extraction.get("cost", {}) or {}
    total_cost = cost.get("total_usd", 0) if cost else 0
    models = ", ".join(cost.get("models_used", [])) if cost else "unknown"

    # Fill template
    filled = template
    replacements = {
        "{{session_id}}": extraction.get("session_id", "")[:8],
        "{{project_name}}": extraction.get("project_name", "unknown"),
        "{{project_path}}": extraction.get("project_path", "unknown"),
        "{{slug}}": extraction.get("slug", ""),
        "{{duration_minutes}}": str(extraction.get("duration_minutes", 0)),
        "{{user_turn_count}}": str(len(user_msgs)),
        "{{assistant_turn_count}}": str(len(asst_msgs)),
        "{{tool_summary}}": tool_str or "(none)",
        "{{total_cost}}": f"{total_cost:.2f}",
        "{{models_used}}": models,
        "{{process_status}}": extraction.get("status", "unknown"),
        "{{opening_prompt}}": user_msgs[0]["content"][:500] if user_msgs else "(empty session)",
        "{{all_user_messages}}": all_user_text or "(no user messages)",
        "{{last_assistant_messages}}": last_asst_text or "(no assistant messages)",
        "{{subagent_list}}": subagent_list,
        "{{files_touched}}": files_str,
    }

    for key, value in replacements.items():
        filled = filled.replace(key, value)

    return filled


def summarize_session(extraction: dict, model: str = "claude-haiku-4-5-20251001") -> dict:
    """Generate AI summary for a session extraction."""
    user_prompt = build_prompt(extraction)

    system_prompt = (
        "You analyze Claude Code session logs and produce structured JSON summaries. "
        "Be concise and specific. Focus on what happened, not generic descriptions. "
        "Output ONLY valid JSON, no markdown fences, no extra text."
    )

    response_text, usage = call_claude(
        system_prompt=system_prompt,
        user_message=user_prompt,
        model=model,
        max_tokens=2048,
    )

    # Parse the JSON response
    # Strip markdown fences if present
    text = response_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        summary = json.loads(text)
    except json.JSONDecodeError:
        summary = {
            "one_line": "Failed to parse AI summary",
            "raw_response": response_text,
            "error": "JSON parse failed",
        }

    summary["_meta"] = {
        "model": model,
        "usage": usage,
    }

    return summary


def main():
    parser = argparse.ArgumentParser(description="AI-powered session summarization")
    parser.add_argument("session_ids", nargs="*", help="Session ID prefixes")
    parser.add_argument("--from-index", action="store_true",
                        help="Summarize all extracted sessions (implies --new-only unless --rescan)")
    parser.add_argument("--new-only", action="store_true",
                        help="Only summarize sessions without existing summaries")
    parser.add_argument("--rescan", action="store_true",
                        help="Re-summarize even sessions that already have summaries")
    parser.add_argument("--model", default="claude-haiku-4-5-20251001",
                        help="Model to use for summarization")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="Skip confirmation prompt for large batches")
    parser.add_argument("--limit", type=int, default=0,
                        help="Max number of sessions to summarize (0=no limit)")
    parser.add_argument("--all", dest="show_all", action="store_true",
                        help="Include noise sessions (empty/failed). Skipped by default.")
    args = parser.parse_args()

    # --from-index defaults to --new-only behavior unless --rescan is set
    if args.from_index and not args.rescan:
        args.new_only = True

    # Find extraction files to summarize
    targets = []
    noise_skipped = 0

    if args.from_index:
        for fname in sorted(os.listdir(SESSIONS_DIR)):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(SESSIONS_DIR, fname)
            extraction = load_json(path)
            if args.new_only and extraction.get("summary"):
                continue
            if not args.show_all and is_noise(extraction, "extraction"):
                noise_skipped += 1
                continue
            targets.append((fname, path, extraction))
    else:
        if not args.session_ids:
            parser.print_help()
            sys.exit(1)
        for sid_prefix in args.session_ids:
            # Find matching extraction file
            found = False
            for fname in os.listdir(SESSIONS_DIR):
                if fname.startswith(sid_prefix) and fname.endswith(".json"):
                    path = os.path.join(SESSIONS_DIR, fname)
                    extraction = load_json(path)
                    targets.append((fname, path, extraction))
                    found = True
                    break
            if not found:
                print(f"WARNING: No extraction found for {sid_prefix}. Run sx extract first.",
                      file=sys.stderr)

    if noise_skipped:
        print(f"  Skipped {noise_skipped} noise sessions (use --all to include)",
              file=sys.stderr)

    if not targets:
        print("No sessions to summarize.", file=sys.stderr)
        sys.exit(0)

    # Apply limit
    if args.limit > 0 and len(targets) > args.limit:
        print(f"Limiting to {args.limit} of {len(targets)} sessions.", file=sys.stderr)
        targets = targets[:args.limit]

    # Warn on large batches
    WARN_THRESHOLD = 20
    if len(targets) > WARN_THRESHOLD and not args.yes:
        est_minutes = len(targets) * 3 / 60  # ~3s per call
        est_cost = len(targets) * 4000 * 0.80 / 1_000_000 + len(targets) * 400 * 4.0 / 1_000_000
        print(f"\n  About to summarize {len(targets)} sessions.", file=sys.stderr)
        print(f"  Estimated: ~{est_minutes:.0f} minutes, ~${est_cost:.2f} (haiku)", file=sys.stderr)
        print(f"  Use --limit N to cap, or --yes to skip this prompt.\n", file=sys.stderr)
        try:
            response = input("  Continue? [y/N] ")
            if response.lower() not in ("y", "yes"):
                print("Cancelled.", file=sys.stderr)
                sys.exit(0)
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled.", file=sys.stderr)
            sys.exit(0)

    print(f"Summarizing {len(targets)} sessions with {args.model}...", file=sys.stderr)

    for fname, path, extraction in targets:
        sid = extraction.get("session_id", fname[:8])
        print(f"  [{sid[:8]}] Summarizing...", file=sys.stderr, end=" ")

        try:
            summary = summarize_session(extraction, model=args.model)
            extraction["summary"] = summary
            save_json(extraction, path)

            one_line = summary.get("one_line", "?")
            status = summary.get("status", "?")
            followups = len(summary.get("followups", []))
            print(f"OK — {status} — {one_line}", file=sys.stderr)
            if followups:
                print(f"           {followups} follow-up(s) identified", file=sys.stderr)
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)

    # Print summary report to stdout
    print("\n--- Summary Report ---\n")
    for fname, path, extraction in targets:
        summary = extraction.get("summary", {})
        sid = extraction.get("session_id", "?")[:8]
        proj = extraction.get("project_name", "?")
        print(f"[{sid}] {proj}")
        print(f"  {summary.get('one_line', '?')}")
        print(f"  Status: {summary.get('status', '?')} — {summary.get('status_reason', '')}")
        bullets = summary.get("bullets", [])
        for b in bullets:
            print(f"    - {b}")
        followups = summary.get("followups", [])
        if followups:
            print(f"  Follow-ups:")
            for f in followups:
                print(f"    -> {f}")
        print()


if __name__ == "__main__":
    main()
