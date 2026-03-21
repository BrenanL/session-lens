# session-explorer

Extract, index, and summarize Claude Code session logs across all projects.

After a crash, context switch, or busy week, answers: **"What were all my agents doing, and what needs attention?"**

## Install

```bash
# Install as a CLI tool (requires uv)
uv tool install -e /path/to/session-explorer

# Or reinstall after changes
uv tool install -e /path/to/session-explorer --force
```

This puts `sx` on your PATH via `~/.local/bin/sx`. Works from any directory.

## Quick Start

```bash
# 1. Index all sessions from this week (fast, no API calls)
sx index --since 20260318

# 2. Extract full conversation data (still no API calls)
sx extract --from-index --max-entries 500

# 3. AI-summarize everything (~$0.30 for 64 sessions via haiku)
sx summary --from-index

# 4. View reports
sx attention              # what needs attention?
sx timeline               # what happened each day?
sx lost --known ID1,ID2   # what slipped through the cracks?
```

All data lives in `~/.session-explorer/` (configurable via `sx config`).

### Backup raw logs

```bash
# One-time: copy raw JSONL files alongside extractions
sx index --since 20260318 --backup-raw

# Permanent: always backup raw logs
sx config set backup_raw_logs true
```

## Configuration

All config lives in `~/.session-explorer/config.json`. Use the CLI to view and modify it — no need to find or edit the file directly.

```bash
sx config                           # show settings, paths, alias count
sx config help                      # full list of config commands
sx config get backup_raw_logs       # show a single setting
sx config set backup_raw_logs true  # change a setting
sx config delete some_key           # remove a setting
sx config path                      # print the config file path
```

### Settings

| Key | Default | Description |
|-----|---------|-------------|
| `data_dir` | `~/.session-explorer` | Where index, extractions, and raw logs are stored |
| `claude_dir` | `~/.claude` | Claude Code's data directory |
| `backup_raw_logs` | `false` | Automatically copy raw JSONL files when indexing |
| `backup_dir` | `~/.backups` | Location for full backups |
| `project_aliases` | `{}` | Map project names to encoded dir paths (see below) |

### Project Aliases

When you move a project directory (e.g. `~/tmp/consulting-research` to `~/notes/consulting-research`), Claude Code creates a new project entry. Aliases merge these so they appear as one project in all reports.

```bash
sx config alias                              # list all aliases
sx config alias consulting-research          # show one alias
sx config alias my-project create            # create a new alias
sx config alias my-project add -home-user-notes-my-project   # add a path
sx config alias my-project rm -home-user-tmp-my-project      # remove a path
sx config alias my-project delete            # delete the whole alias
```

Encoded dir names match the directory names under `~/.claude/projects/` (e.g. `-home-user-tmp-consulting-research`). You can find these with `ls ~/.claude/projects/`.

## What Each Script Does

### `sx index` — Build the session index

Scans `~/.claude/projects/` for session JSONL files. For each: reads only the first/last few lines (fast even for 50M+ files), cross-references running PIDs, `history.jsonl` prompt labels, plan files, and subagent metadata.

```bash
sx index --since 20260318              # sessions modified since date
sx index --project telescope-mcp       # filter to one project
sx index --since 20260318 --with-costs # add ccusage token/cost data
sx index --all                         # everything, no date filter
```

**Produces:** `~/.session-explorer/index.json` — one entry per session with:
- File locations (log, subagent dir, tool-results dir, memory dir, plan file)
- Opening prompt and last prompt (truncated)
- Stats (entry count, user turns, assistant turns, tool uses)
- Process status (running/dead/unknown via PID check)
- History prompts (from `~/.claude/history.jsonl`)
- Cost/token data (if `--with-costs`)
- Subagent list with types and descriptions

**Token usage:** Zero. All local file I/O.

### `sx extract` — Deep session extraction

Fully parses session JSONL files. Extracts every user message, assistant response, tool call, and file-history snapshot.

```bash
sx extract 8b55043a                          # one session (prefix match)
sx extract 8b55043a 43995557 1ec235c5        # multiple sessions
sx extract --from-index --new-only           # all unextracted sessions
sx extract 43995557 --with-subagents         # include subagent log parsing
sx extract 43995557 --max-entries 500        # cap parsing for huge logs
```

**Produces:** `~/.session-explorer/sessions/{id}.json` per session containing:
- All user messages (full text, with human vs system-injected flag)
- All assistant text responses (with model, stop_reason, tools called)
- Tool usage timeline and summary counts
- Files touched (from file-history snapshots)
- Subagent details (if `--with-subagents`): type, description, prompt, final response

**Token usage:** Zero. Local parsing only.

### `sx summary` — AI-powered summarization

Feeds extracted session data through a prompt template and calls Claude (haiku by default) to generate structured summaries.

```bash
sx summary 8b55043a                   # summarize one session
sx summary --from-index --new-only    # batch summarize all unsummarized
sx summary 8b55043a --model claude-sonnet-4-6  # use a different model
```

**Produces:** Embeds a `summary` object into each extraction JSON:
```json
{
  "one_line": "Built contact review pipeline with card viewer and ranking",
  "bullets": ["...", "...", "..."],
  "status": "completed | in-progress | stalled | needs-attention",
  "status_reason": "...",
  "followups": ["Fix viewer metric", "Correct message records"],
  "key_decisions": ["Template 2 outperforms Template 1"],
  "topics": ["pipeline", "outreach"]
}
```

**Token usage:** ~4K input + ~400 output per session (haiku). 64 sessions ≈ $0.30.

**Auth:** Uses Claude Code OAuth credentials from `~/.claude/.credentials.json`. No API key needed.

### `sx report` — Visualize and query

Reads the pre-computed index and extractions. No API calls. Ten report types:

```bash
sx report overview                      # all sessions grouped by project and status
sx report attention                     # stalled / in-progress / needs-attention
sx report followups                     # every follow-up item across all sessions
sx report timeline                      # day-by-day view of what happened
sx report lost                          # unfinished sessions you're not tracking
sx report lost --known ID1,ID2,ID3      # exclude sessions you know about
sx report project consulting-research   # deep dive on one project
sx report session 8b55043a              # full detail on one session
sx report topics                        # sessions grouped by topic tags
sx report costs                         # cost breakdown (needs --with-costs index)
```

**Token usage:** Zero. Reads local JSON files only.

## Data Sources

The tool merges five data sources:

| Source | What it provides |
|--------|-----------------|
| `~/.claude/projects/*/*.jsonl` | Session conversation logs (messages, tool calls, file history) |
| `~/.claude/history.jsonl` | Prompt display labels per session |
| `~/.claude/sessions/*.json` | PID + running status for active sessions |
| `~/.claude/projects/*/memory/` | Persistent project context and memory files |
| `ccusage` (optional) | Token counts, costs, model breakdown per session |

## Project Structure

```
session-explorer/
├── src/session_explorer/       # Python package
│   ├── cli.py                  # CLI entry point (sx command)
│   ├── cmd_index.py            # sx index
│   ├── cmd_extract.py          # sx extract
│   ├── cmd_summary.py          # sx summary
│   ├── cmd_report.py           # sx report / sx <shortcut>
│   ├── config.py               # Config loader
│   ├── claude_api.py           # OAuth credential auth + API client
│   ├── enrich_ccusage.py       # ccusage cost/token enrichment
│   ├── models.py               # Data models and JSON helpers
│   ├── parse_history.py        # history.jsonl parser
│   ├── parse_session.py        # JSONL session log parser
│   └── prompts/
│       └── summarize-session.md
├── pyproject.toml              # Package definition
├── .gitignore
└── README.md

~/.session-explorer/            # Data dir (not in repo)
├── config.json                 # Configuration
├── index.json                  # Session index
├── sessions/*.json             # Extractions with summaries
└── raw-logs/                   # Backed up JSONL files (optional)
```

## For Agents

The output files are designed for agent consumption. An agent in any project can orient itself by reading the pre-computed JSON:

```python
import json

# Load the index
index = json.load(open(os.path.expanduser("~/.session-explorer/index.json")))

# Find sessions for a project
sessions = [s for s in index["sessions"] if s["project_name"] == "consulting-research"]

# Check which need attention
for s in sessions:
    ext = json.load(open(os.path.expanduser(f"~/.session-explorer/sessions/{s['session_id'][:8]}.json")))
    summary = ext.get("summary", {})
    if summary.get("status") in ("stalled", "in-progress"):
        print(summary["one_line"], summary.get("followups", []))
```

No LLM calls needed to browse — summaries, follow-ups, and status assessments are pre-computed.

## Performance

Tested on a week with 64 sessions (2,115 total files including subagents):

| Step | Time | API Cost | What happens |
|------|------|----------|-------------|
| `sx index` | ~15s | $0 | Scans files, reads head/tail of each JSONL |
| `sx index --with-costs` | ~30s | $0 | Same + ccusage parsing per session |
| `sx extract --from-index` | ~30s | $0 | Full parse of all 64 sessions |
| `sx summary --from-index` | ~3min | ~$0.30 | 64 haiku API calls |
| `sx report <any>` | instant | $0 | Reads pre-computed JSON |

Large sessions (58M) are handled via `--max-entries` which reads first N + last N entries instead of the full file.
