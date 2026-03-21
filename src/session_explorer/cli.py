#!/usr/bin/env python3
"""sx: Session Explorer CLI.

Usage:
    sx index [--since DATE] [--project NAME] [--with-costs] [--backup-raw] [--all]
    sx extract [SESSION_ID ...] [--from-index] [--new-only] [--with-subagents] [--max-entries N]
    sx summary [SESSION_ID ...] [--from-index] [--new-only] [--model MODEL]
    sx report <type> [args...] [--known ID,ID]
    sx config                           # show current config
    sx config set KEY VALUE             # update config

Report shortcuts (sx <type> is the same as sx report <type>):
    sx overview | attention | followups | timeline | lost | project | session | topics | costs
"""
from __future__ import annotations
import os
import sys


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        sys.exit(0)

    command = sys.argv[1]
    args = sys.argv[2:]

    if command == "index":
        from session_explorer.cmd_index import main as cmd_main
        sys.argv = ["sx-index"] + args
        cmd_main()
    elif command == "extract":
        from session_explorer.cmd_extract import main as cmd_main
        sys.argv = ["sx-extract"] + args
        cmd_main()
    elif command == "summary":
        from session_explorer.cmd_summary import main as cmd_main
        sys.argv = ["sx-summary"] + args
        cmd_main()
    elif command == "report":
        from session_explorer.cmd_report import main as cmd_main
        sys.argv = ["sx-report"] + args
        cmd_main()
    elif command == "config":
        cmd_config(args)
    else:
        # Maybe a report shorthand: sx timeline, sx attention, etc.
        report_types = {"overview", "attention", "followups", "timeline", "lost",
                        "project", "session", "topics", "costs"}
        if command in report_types:
            from session_explorer.cmd_report import main as cmd_main
            sys.argv = ["sx-report", command] + args
            cmd_main()
        else:
            print(f"Unknown command: {command}", file=sys.stderr)
            print(__doc__)
            sys.exit(1)


def cmd_config(args: list[str]):
    """Show or update config."""
    from session_explorer import config as cfg
    import json

    if not args:
        conf = cfg.load_config()
        print(json.dumps(conf, indent=2))
        print(f"\nConfig file: {cfg.CONFIG_PATH}")
        print(f"Data dir:    {cfg.data_dir()}")
        print(f"Index:       {cfg.index_file()}")
        print(f"Sessions:    {cfg.extractions_dir()}")
        print(f"Raw logs:    {cfg.raw_logs_dir()}")
        return

    if args[0] == "set" and len(args) >= 3:
        key = args[1]
        value = args[2]
        if value.lower() in ("true", "yes", "1"):
            value = True
        elif value.lower() in ("false", "no", "0"):
            value = False

        conf = {}
        if os.path.exists(cfg.CONFIG_PATH):
            with open(cfg.CONFIG_PATH) as f:
                conf = json.load(f)
        conf[key] = value
        with open(cfg.CONFIG_PATH, "w") as f:
            json.dump(conf, f, indent=2)
            f.write("\n")
        print(f"Set {key} = {value}")
        return

    print("Usage: sx config | sx config set KEY VALUE", file=sys.stderr)


if __name__ == "__main__":
    main()
