#!/usr/bin/env python3
"""sx: Session Explorer CLI.

Usage:
    sx index [--since DATE] [--project NAME] [--with-costs] [--backup-raw] [--all]
    sx extract [SESSION_ID ...] [--from-index] [--new-only] [--with-subagents] [--max-entries N]
    sx summary [SESSION_ID ...] [--from-index] [--new-only] [--model MODEL]
    sx briefing <project|all> [--since DATE] [--until DATE] [--summarize] [--yes]
    sx report <type> [args...] [--since DATE] [--until DATE] [--all] [--known ID,ID]
    sx config                           # show current config
    sx config set KEY VALUE             # update config

Report shortcuts (sx <type> is the same as sx report <type>):
    sx overview | attention | followups | timeline | lost | project | session | topics | costs

All reports support --since/--until (YYYYMMDD) for date filtering and --all to include noise sessions.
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
    elif command == "briefing":
        from session_explorer.cmd_briefing import main as cmd_main
        sys.argv = ["sx-briefing"] + args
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


def _load_config_file() -> dict:
    """Load raw config from file."""
    from session_explorer import config as cfg
    import json
    if os.path.exists(cfg.CONFIG_PATH):
        with open(cfg.CONFIG_PATH) as f:
            return json.load(f)
    return {}


def _save_config_file(conf: dict):
    """Save config to file."""
    from session_explorer import config as cfg
    import json
    with open(cfg.CONFIG_PATH, "w") as f:
        json.dump(conf, f, indent=2)
        f.write("\n")


def cmd_config(args: list[str]):
    """Show or update config."""
    from session_explorer import config as cfg
    import json

    CONFIG_HELP = """\
Usage:
  sx config                         Show full config and paths
  sx config get KEY                 Show a single config value
  sx config set KEY VALUE           Set a config value (booleans: true/false)
  sx config delete KEY              Remove a config key
  sx config alias                   List all project aliases
  sx config alias NAME              Show alias entries for a project
  sx config alias NAME add ENCODED  Add an encoded dir to a project alias
  sx config alias NAME rm ENCODED   Remove an encoded dir from a project alias
  sx config alias NAME create       Create a new empty alias
  sx config alias NAME delete       Delete an entire alias
  sx config path                    Show just the config file path
  sx config edit                    Print path for manual editing

Settings:
  data_dir          Where sx stores data (default: ~/.session-explorer)
  claude_dir        Claude Code directory (default: ~/.claude)
  backup_raw_logs   Auto-backup raw JSONL files on index (default: false)
  backup_dir        Where full backups go (default: ~/.backups)
  project_aliases   Map project names to encoded dir names (use alias subcommand)
"""

    if not args:
        # Show full config with resolved paths
        conf = cfg.load_config()
        # Don't show aliases in main dump — too noisy
        display = {k: v for k, v in conf.items() if k != "project_aliases"}
        print(json.dumps(display, indent=2))
        alias_count = len(conf.get("project_aliases", {}))
        print(f"\nProject aliases: {alias_count} projects mapped (sx config alias to view)")
        print(f"\nConfig file: {cfg.CONFIG_PATH}")
        print(f"Data dir:    {cfg.data_dir()}")
        print(f"Index:       {cfg.index_file()}")
        print(f"Sessions:    {cfg.extractions_dir()}")
        print(f"Raw logs:    {cfg.raw_logs_dir()}")
        return

    subcmd = args[0]

    if subcmd in ("-h", "--help", "help"):
        print(CONFIG_HELP)
        return

    if subcmd == "path":
        print(cfg.CONFIG_PATH)
        return

    if subcmd == "edit":
        print(f"Config file: {cfg.CONFIG_PATH}")
        print(f"Edit with: nano {cfg.CONFIG_PATH}")
        return

    if subcmd == "get":
        if len(args) < 2:
            print("Usage: sx config get KEY", file=sys.stderr)
            sys.exit(1)
        conf = cfg.load_config()
        key = args[1]
        if key in conf:
            val = conf[key]
            if isinstance(val, (dict, list)):
                print(json.dumps(val, indent=2))
            else:
                print(val)
        else:
            print(f"Key '{key}' not found", file=sys.stderr)
            sys.exit(1)
        return

    if subcmd == "set":
        if len(args) < 3:
            print("Usage: sx config set KEY VALUE", file=sys.stderr)
            sys.exit(1)
        key = args[1]
        value = args[2]
        if value.lower() in ("true", "yes", "1"):
            value = True
        elif value.lower() in ("false", "no", "0"):
            value = False
        conf = _load_config_file()
        conf[key] = value
        _save_config_file(conf)
        print(f"Set {key} = {value}")
        return

    if subcmd == "delete":
        if len(args) < 2:
            print("Usage: sx config delete KEY", file=sys.stderr)
            sys.exit(1)
        key = args[1]
        conf = _load_config_file()
        if key in conf:
            del conf[key]
            _save_config_file(conf)
            print(f"Deleted {key}")
        else:
            print(f"Key '{key}' not found", file=sys.stderr)
        return

    if subcmd == "alias":
        cmd_config_alias(args[1:])
        return

    print(CONFIG_HELP, file=sys.stderr)


def cmd_config_alias(args: list[str]):
    """Manage project aliases."""
    import json

    conf = _load_config_file()
    aliases = conf.get("project_aliases", {})

    if not args:
        # List all aliases
        if not aliases:
            print("No project aliases configured.")
            return
        for name in sorted(aliases):
            entries = aliases[name]
            print(f"\n{name} ({len(entries)} paths):")
            for e in entries:
                print(f"  {e}")
        print(f"\n{len(aliases)} projects aliased.")
        return

    name = args[0]

    if len(args) == 1:
        # Show one alias
        if name in aliases:
            print(f"{name}:")
            for e in aliases[name]:
                print(f"  {e}")
        else:
            print(f"No alias '{name}'. Create with: sx config alias {name} create")
        return

    action = args[1]

    if action == "create":
        if name not in aliases:
            aliases[name] = []
            conf["project_aliases"] = aliases
            _save_config_file(conf)
            print(f"Created alias '{name}' (empty)")
        else:
            print(f"Alias '{name}' already exists with {len(aliases[name])} entries")
        return

    if action == "delete":
        if name in aliases:
            del aliases[name]
            conf["project_aliases"] = aliases
            _save_config_file(conf)
            print(f"Deleted alias '{name}'")
        else:
            print(f"Alias '{name}' not found")
        return

    if action == "add" and len(args) >= 3:
        encoded = args[2]
        if name not in aliases:
            aliases[name] = []
        if encoded not in aliases[name]:
            aliases[name].append(encoded)
            conf["project_aliases"] = aliases
            _save_config_file(conf)
            print(f"Added '{encoded}' to alias '{name}'")
        else:
            print(f"'{encoded}' already in alias '{name}'")
        return

    if action == "rm" and len(args) >= 3:
        encoded = args[2]
        if name in aliases and encoded in aliases[name]:
            aliases[name].remove(encoded)
            conf["project_aliases"] = aliases
            _save_config_file(conf)
            print(f"Removed '{encoded}' from alias '{name}'")
        else:
            print(f"'{encoded}' not found in alias '{name}'")
        return

    print(f"Unknown alias action: {action}", file=sys.stderr)
    print("Usage: sx config alias NAME [create|delete|add ENCODED|rm ENCODED]", file=sys.stderr)


if __name__ == "__main__":
    main()
