"""Data models for session-explorer."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Optional
import json


@dataclass
class SubagentInfo:
    agent_id: str
    agent_type: str = ""
    description: str = ""
    log_file: str = ""
    log_size_bytes: int = 0


@dataclass
class HistoryEntry:
    timestamp: str = ""
    display: str = ""


@dataclass
class CostInfo:
    total_usd: float = 0.0
    total_tokens: int = 0
    models_used: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_create_tokens: int = 0
    cache_read_tokens: int = 0


@dataclass
class SessionIndex:
    session_id: str
    slug: str = ""
    project_path: str = ""
    project_name: str = ""
    project_encoded: str = ""

    # File locations
    log_file: str = ""
    log_size_bytes: int = 0
    subagent_dir: str = ""
    subagent_count: int = 0
    tool_results_dir: str = ""
    memory_dir: str = ""
    plan_file: str = ""
    extracted_file: str = ""

    # Timing
    first_entry_ts: str = ""
    last_entry_ts: str = ""
    duration_minutes: float = 0.0

    # Stats
    total_entries: int = 0
    user_turns: int = 0
    assistant_turns: int = 0
    tool_uses: int = 0

    # Process
    pid: int = 0
    status: str = "unknown"  # running | dead | unknown
    started_at: str = ""

    # Prompts
    opening_prompt: str = ""
    last_prompt: str = ""

    # History
    history_prompts: list[HistoryEntry] = field(default_factory=list)

    # Cost
    cost: Optional[CostInfo] = None

    # Subagents
    subagents: list[SubagentInfo] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


@dataclass
class MessageEntry:
    index: int = 0
    timestamp: str = ""
    content: str = ""
    is_human: bool = True
    model: str = ""
    stop_reason: str = ""
    tools_called: list[str] = field(default_factory=list)


@dataclass
class ToolEntry:
    timestamp: str = ""
    tool: str = ""
    description: str = ""
    assistant_turn: int = 0


@dataclass
class SessionExtraction:
    """Full extraction — everything from index plus deep content."""
    # Index data (copied in)
    session_id: str = ""
    slug: str = ""
    project_path: str = ""
    project_name: str = ""
    log_file: str = ""
    first_entry_ts: str = ""
    last_entry_ts: str = ""
    duration_minutes: float = 0.0
    total_entries: int = 0
    status: str = "unknown"

    # Deep content
    user_messages: list[MessageEntry] = field(default_factory=list)
    assistant_messages: list[MessageEntry] = field(default_factory=list)
    tool_timeline: list[ToolEntry] = field(default_factory=list)
    tool_summary: dict[str, int] = field(default_factory=dict)
    files_touched: list[str] = field(default_factory=list)
    subagent_details: list[SubagentInfo] = field(default_factory=list)

    # Cost
    cost: Optional[CostInfo] = None

    # AI-generated (filled by sx summary)
    summary: Optional[dict] = None

    def to_dict(self):
        return asdict(self)


def save_json(data, path: str):
    with open(path, "w") as f:
        json.dump(data if isinstance(data, (dict, list)) else data.to_dict(),
                  f, indent=2, default=str)


def load_json(path: str):
    with open(path) as f:
        return json.load(f)
