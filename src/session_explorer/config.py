"""Configuration loader for session-explorer.

Config file location: ~/.session-explorer/config.json

All scripts resolve paths through this module so output
goes to ~/.session-explorer/ regardless of where the
scripts are invoked from.
"""
from __future__ import annotations
import json
import os

DEFAULT_CONFIG = {
    "data_dir": "~/.session-explorer",
    "claude_dir": "~/.claude",
    "backup_raw_logs": False,
    "backup_dir": "~/.backups",
    "project_aliases": {},
}

CONFIG_PATH = os.path.expanduser("~/.session-explorer/config.json")

_config = None


def load_config() -> dict:
    global _config
    if _config is not None:
        return _config

    config = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            user_config = json.load(f)
        config.update(user_config)

    # Expand ~ in all path values
    for key in ("data_dir", "claude_dir", "backup_dir"):
        if key in config:
            config[key] = os.path.expanduser(config[key])

    _config = config
    return config


def data_dir() -> str:
    """Root data directory (~/.session-explorer)."""
    return load_config()["data_dir"]


def claude_dir() -> str:
    """Claude Code directory (~/.claude)."""
    return load_config()["claude_dir"]


def projects_dir() -> str:
    return os.path.join(claude_dir(), "projects")


def sessions_meta_dir() -> str:
    return os.path.join(claude_dir(), "sessions")


def plans_dir() -> str:
    return os.path.join(claude_dir(), "plans")


def history_file() -> str:
    return os.path.join(claude_dir(), "history.jsonl")


def index_file() -> str:
    return os.path.join(data_dir(), "index.json")


def extractions_dir() -> str:
    return os.path.join(data_dir(), "sessions")


def raw_logs_dir() -> str:
    return os.path.join(data_dir(), "raw-logs")


def backup_raw_logs() -> bool:
    return load_config().get("backup_raw_logs", False)


def backup_dir() -> str:
    return load_config()["backup_dir"]


def prompts_dir() -> str:
    """Prompts are bundled inside the package."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")


def project_aliases() -> dict[str, list[str]]:
    """Return project alias mapping.
    Keys are canonical project names, values are lists of encoded dir names
    that should merge under that name.
    """
    return load_config().get("project_aliases", {})


def resolve_project_name(project_encoded: str) -> str:
    """Resolve an encoded project dir name to its canonical project name.
    Checks aliases first, then falls back to the standard prefix-stripping.
    """
    aliases = project_aliases()
    for canonical, encoded_list in aliases.items():
        if project_encoded in encoded_list:
            return canonical

    # Default: strip common prefixes
    name = project_encoded
    for prefix in ["-home-user-tmp-", "-home-user-dev-", "-home-user-exp-",
                   "-home-user-notes-", "-home-user-tools-", "-home-user-showcase-",
                   "-home-user-downloads-", "-home-user-"]:
        if name.startswith(prefix):
            return name[len(prefix):]
    return name


def ensure_dirs():
    """Create required directories if they don't exist."""
    os.makedirs(extractions_dir(), exist_ok=True)
    os.makedirs(raw_logs_dir(), exist_ok=True)
