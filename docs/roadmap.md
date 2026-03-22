# Session Explorer Roadmap

Ideas, priorities, and design notes for the future of sx. This is a living document — agents and humans should update it as things get built, deprioritized, or reconsidered.

Last updated: 2026-03-21

---

## Priority Tiers

### Tier 1 — Build next (high impact, clear path)
- [Token/cost tracking per session](#token-and-cost-tracking)
- [Context generation for agent onboarding](#context-generation-for-agent-onboarding)
- [Test harness and quality validation](#test-harness-and-quality-validation)
- [Search across sessions](#search)
- [`sx running` — active session view](#active-session-awareness)

### Tier 2 — Build soon (high impact, needs design)
- [Hook integration for session start](#hook-integration)
- [Decision log aggregation](#decision-log)
- [File-centric view](#file-centric-view)
- [Scheduled backup and summarization](#scheduled-operations)
- [Memory visibility](#memory-integration)

### Tier 3 — Build when ready (cool but complex)
- [Cross-session threading](#cross-session-threading)
- [Follow-up resolution tracking](#follow-up-resolution)
- [Error and failure analytics](#error-and-failure-analytics)
- [Tool call sequence extraction](#tool-call-sequence-extraction)
- [Quality audit capability](#quality-audit-capability)

### Tier 4 — Future / stretch
- [Output format options](#output-format-improvements)
- [Conflict detection](#conflict-detection)
- [Subagent analysis](#subagent-analysis)
- [Semantic search](#semantic-search)
- [Cross-project dependency tracking](#cross-project-awareness)
- [Agent deconvergence detection](#agent-deconvergence-detection)

---

## Tier 1: Build Next

### Token and cost tracking

**Why this is urgent:** With the default context window now at 1 million tokens, it's extremely easy to accidentally burn through tens of millions of cache tokens in a single conversation. One read of a 50K-token file that stays cached across 80 turns can dominate the cost of an entire session. There's currently no visibility into this.

**What it looks like:**
- Per-session token breakdown: input, output, cache-create, cache-read, by model
- Per-session estimated cost (needs accurate pricing data per model)
- Cost shown in briefing output alongside each session
- Aggregate cost views: by project, by time period, by model
- Ability to see "this session cost $X, here's why" — which turns were expensive

**Data source options:**
- `ccusage` tool already exists and can provide this data — sx could wrap it or use it as a reference implementation for how to extract token data
- Claude Code session logs may already contain usage data in the JSONL entries (needs investigation)
- Could also potentially read from billing/usage APIs

**Implementation notes:**
- The `--with-costs` flag already exists on `sx index` using ccusage enrichment, but it's optional and slow
- Goal: make cost data a first-class part of the index, not an optional enrichment
- Need to figure out accurate pricing data — either hardcode known rates or fetch from somewhere
- Cost per model matters: an Opus session and a Haiku session with the same token count have very different costs

**Use case — A/B testing and development:**
When building tools for agents, you often run the same task with different instructions or configurations. Being able to compare two sessions side by side — cost, tool call count, tool call order, outcome — is valuable for optimization. Token tracking is the foundation of this.

---

### Context generation for agent onboarding

**Why this matters most:** This is the single most impactful thing sx could do. Right now, when an agent starts a session in a project, it has no idea what's been happening. It reads CLAUDE.md, maybe some memory files, and that's it. It doesn't know what decisions were made, what's in progress, what follow-ups exist, or what other agents are running.

**What it looks like:**
- `sx context <project>` — generates a compact context package designed for injection at session start
- Different from `sx briefing` — briefing is about recent activity, context is about persistent state
- Includes:
  - Recent key decisions and why they were made
  - Open follow-ups that haven't been addressed
  - Currently running sessions (and what they're doing)
  - Recently active files and what happened to them
  - Memory file contents (pulled from the project's memory dir)
  - Optionally: beads task status if the project uses beads
- Output is optimized for token efficiency — this gets injected into every session start, so it needs to be compact

**Integration with existing tools:**
- Could call or integrate with `brief` (the codebase crawler) — so instead of just "here's where things are," you also get "here's what's been going on"
- Could integrate with beads to show task status alongside session activity
- Correlating beads tasks to Claude Code sessions could work by matching timestamps, project directories, or explicit task references in session prompts

**Integration with hooks:**
- Use `hitch` (the hook manager) or a global Claude Code hook to run `sx context` at session start
- Inject the output as initial context
- Should be configurable — sometimes you don't want agents biased by what's been happening (e.g., fresh-perspective reviews)
- Config could live in sx config: `sx config set auto_context true`, `sx config set auto_context_projects "helm,consulting-research"`

**Memory visibility:**
Claude Code memory files have very poor visibility to humans. They influence agent behavior but you can't easily see what's in them or why an agent is behaving a certain way. sx context could surface memory contents in a readable format, helping both humans and agents understand the persistent context.

---

### Test harness and quality validation

**Why this is critical:** We don't actually know if any of the AI-generated data is good. The summaries, status markers, follow-ups, key decisions, topics — all of it is Haiku's interpretation of truncated session data. We have zero validation.

**What needs testing:**

1. **Extraction accuracy** — Are messages being parsed correctly? Are tool calls captured? Are files touched actually tracked? This is deterministic and testable with fixture data.

2. **Summary quality** — Given a known session, does Haiku produce an accurate one-line summary? Are the bullets actually what happened? This requires human review of a sample.

3. **Decision extraction** — Are key_decisions actually capturing the important choices? Or are they generic filler? This is the foundation of the decision log feature — if the extraction is bad, the feature is useless.

4. **Follow-up quality** — Are follow-ups actionable and specific? Or vague ("continue working on X")? Do they capture what actually needs to happen next?

5. **Status accuracy** — We already know this is unreliable (see NOTES.md), but quantifying how unreliable would help decide whether to improve the prompt or abandon status as a concept.

6. **Topic relevance** — Are topic tags meaningful for search/grouping? Or are they too generic ("development", "coding")?

**Test approach:**
- Build a test fixture set: 10-15 sessions of varying types (short, long, multi-agent, empty, rate-limited, architecture decision, routine automation)
- Run extraction + summarization on the fixture set
- Human-review the outputs against the actual session content
- Score each dimension (summary accuracy, decision capture, follow-up quality, etc.)
- Use scores to prioritize prompt improvements

**Quality audit as a feature:**
Beyond testing sx itself, sx could offer quality audit capabilities — assess whether an agent session went well. Did it accomplish what the user asked? Did it diverge? Did it make errors? This is the "agent deconvergence detection" idea in a simpler form. It could be built on top of the existing summarization prompt by adding assessment fields.

---

### Search

**Why it matters:** The "can't miss anything" goal requires search. Right now, if you want to find where a decision was made, when a file was created, or which session discussed a particular concept, you're back to grepping raw JSONL logs — which is exactly what sx is supposed to prevent.

**What it looks like:**

- **`sx search "database schema" [--project NAME] [--since DATE]`** — Full-text search across session content (user messages, assistant messages)
- **`sx search --file "cmd_report.py"`** — Find all sessions that referenced or modified a specific file
- **`sx search --topic "pipeline"`** — Search by topic tags from summaries
- **`sx search --decision "PostgreSQL"`** — Search across key_decisions fields

**Implementation considerations:**
- Full-text search across raw session content is expensive (reading all JSONL files)
- Could build a lightweight search index during extraction — store searchable text alongside the extraction JSON
- Topic and decision search is cheap — just scan summary fields in extraction JSONs
- File search could work from the `files_touched` field in extractions, but also from tool call parameters (Read, Edit, Write tool calls contain file paths)
- Fuzzy/semantic search is tier 4 — start with exact and substring matching

**Use cases:**
- "I don't know who made this file or when" → `sx search --file "marketing-scorecard.csv"`
- "When did we decide to use OAuth instead of API keys?" → `sx search "OAuth" --project consulting-research`
- "Which sessions worked on the backend?" → `sx search --topic "backend"`
- "Find all sessions that modified the auth module" → `sx search --file "auth"`

---

### Active session awareness

**What it looks like:**
- **`sx running`** — Dedicated view of currently running sessions with useful context
- Shows: session ID, project, how long it's been running, opening prompt, recent tool activity
- Highlights sessions that might be stuck (running but no activity for a long time)
- No human ever remembers the command to find Claude Code process IDs — `sx running` is easy to remember

**Beyond running sessions — "active" sessions:**
Even closed sessions can be "active" in the sense that they have unresolved work. There's a distinction between:
- **Running** — PID is alive, agent is executing
- **Paused** — Agent stopped but work is clearly unfinished, user intends to resume
- **Abandoned** — Agent stopped, work unfinished, no indication of planned resumption

The current `sx attention` report tries to cover this but relies on unreliable status markers. A structural approach (running PID, recency, follow-up count, whether the session ended naturally or was killed) would be more reliable.

**Session health monitoring:**
- Detect sessions that are still "running" (PID alive) but haven't had log activity in a long time — might be stuck, leaked, or waiting for input
- Detect terminals that were left open after agent completion — the user mentioned keeping terminals open for the final summary/suggestions, which is easy to lose track of

---

## Tier 2: Build Soon

### Hook integration

Connecting sx to Claude Code's session lifecycle so context is automatically available.

**Approaches:**
1. **Global Claude Code hook** — A pre-session hook that runs `sx context <project>` and injects the output. Could be configured via `hitch` (the hook manager).
2. **Beads-style BD prime hook** — Similar to how beads uses a hook to inject task context at session start.
3. **CLAUDE.md integration** — Instead of a hook, sx could write a `SESSION_CONTEXT.md` file that CLAUDE.md references. Simpler but less dynamic.

**Configuration needs:**
- On/off toggle per project (sometimes you want a fresh perspective)
- Control over what's included (decisions only? follow-ups? running sessions? memory?)
- Token budget — context injection shouldn't consume half the context window
- Integration with `brief` — combine codebase structure with session history in one injection

**Important design note:** The hook should be configurable so that agents aren't always biased by what's been happening. For tasks like code review or security audit, you might want the agent to form its own opinions before seeing what previous agents decided.

---

### Decision log

**`sx decisions <project> [--since DATE]`** — Aggregate all `key_decisions` across sessions into a chronological decision log.

This is one of the highest-value features for agent onboarding. When you join a project mid-stream, the most important thing to know is "what was decided and why." Code shows you the current state but not the reasoning.

**What it looks like:**
```
Decisions: consolidation-run | Mar 14 – Mar 21

2026-03-16 [8795e0d2]
  * Delegated terminal chunk processing to Sonnet agents for token efficiency
  * Used scripted grep verification over manual spot-checking
  * Accepted 79% exact-match as sufficient (line-wrap formatting differences)

2026-03-18 [443884ff]
  * Parallelized sub-agent analysis (24 agents) over sequential processing
  * Organized by workstreams (sales/infra/research) over alphabetical

2026-03-20 [1ec235c5]
  * Rename /tmp to /exp to reduce confusion
  * Create dedicated /tools directory for MCP servers
  * Move projects first, then fix paths (no symlinks)
```

**Dependency:** Requires validating that the `key_decisions` extraction is actually capturing meaningful decisions. If Haiku is producing generic filler ("chose to use Python"), the feature is useless. This is why the test harness is tier 1.

**Potential integration with context:** The decision log could be a core component of the `sx context` output — recent decisions are exactly what a new agent needs to know.

---

### File-centric view

**`sx files <project> [--since DATE]`** — Show all files touched across sessions, grouped by file path.

Thinking of this like a Git lens for agent sessions — not just git history but agent history. Which agents touched which files, and what did they do?

**What it looks like:**
```
Files: consolidation-run | Mar 14 – Mar 21

src/session_explorer/cmd_report.py
  M [8b55043a] Mar 20 — Created report system with 10 report types
  M [1c900f85] Mar 21 — Added date filtering and noise suppression

src/session_explorer/cmd_briefing.py
  A [1c900f85] Mar 21 — New briefing command for LLM-optimized data packages

docs/improvements.md
  A [1c900f85] Mar 21 — Improvement plan and design decisions
```

**Data sources:**
- `files_touched` from extractions (file-history snapshots)
- Tool call parameters — Read, Edit, Write, Glob, Grep calls all contain file paths
- Git integration — could cross-reference with actual git commits to show M/A/D status

**Implementation:**
- Session summaries could include a compact file change list (like `git log --stat`)
- The extraction already tracks `files_touched` — just needs a report view
- Tool call parameter extraction would give richer data (which files were read vs written)
- This naturally connects to the search feature (`sx search --file`)

---

### Scheduled operations

**Why:** Log data is perishable — Claude Code may clean up old logs, and session context is most valuable when it's fresh. A scheduling system ensures data is captured and processed regularly without manual intervention.

**What it looks like:**
- `sx schedule backup weekly` — Index and backup raw logs every week
- `sx schedule summarize daily` — Extract and summarize new sessions daily
- `sx schedule report weekly --output ~/reports/` — Generate a weekly markdown report

**Implementation notes:**
- Could be a simple cron wrapper — sx generates the crontab entry, the user installs it
- All operations use existing sx commands — no agent needed
- The nice part: scheduling uses entirely sx commands, no API calls unless summarization is included
- Could integrate with the backup system that already exists (`--backup-raw`)

**Weekly backup workflow:**
1. `sx index --all --backup-raw` — Full index with raw log backup
2. `sx extract --from-index --new-only` — Extract anything new
3. `sx summary --from-index --new-only` — Summarize anything new
4. Produces a fresh, complete dataset every week

**Monthly archive:**
Claude dumps logs periodically (around 30 days). A monthly archive job could ensure nothing is lost:
1. Full index of everything
2. Full extraction
3. Summarize all unsummarized
4. Backup raw logs
5. Generate a monthly summary report

---

### Memory integration

**Problem:** Claude Code memory files have very poor human visibility. They influence agent behavior but you can't easily see what's in them, what's outdated, or why an agent is behaving a certain way.

**What sx could do:**
- **`sx memories <project>`** — List all memory files with their content, organized by type (user, feedback, project, reference)
- **Include memories in `sx context`** — Surface relevant memory alongside session history
- **Memory diff** — What memories were added/changed recently? Which sessions created them?
- **Memory audit** — Flag potentially stale memories (old dates, reference things that no longer exist)

**What sx should NOT do:**
- Write to memory — that's Claude Code's job
- Interpret memory — just surface it for visibility

**The deeper issue:** Memory and sx are parallel persistence systems with no connection. Memory stores preferences and context that persist across sessions. sx stores session history and analysis. They're complementary — memory is "what should I know?" and sx is "what happened?" Connecting them in the context generation feature would be powerful without coupling the systems.

---

## Tier 3: Build When Ready

### Cross-session threading

Detecting when sessions continue from each other and linking them into arcs.

**Why it's hard:** There's no explicit "this session continues from session X" signal. You have to infer it from:
- Same project, sequential timing
- Overlapping files touched
- Opening prompt references previous work ("continue with...", "pick up where...")
- Similar topic tags

**Why it's cool:** An agent asking "what's the history of the auth rewrite?" would get a threaded view: "Started March 14 (session A: designed schema), continued March 15 (session B: implemented models), completed March 17 (sessions C, D: tests and deployment)."

**Existing patterns that would benefit:**
- The spec-kit workflow: brief → spec → review → task generation → implementation. These are all part of the same arc, run in series, sometimes over a single multi-hour agent run.
- Multi-agent workloads where an orchestrator (like Gastown) spawns multiple agents — the orchestrator metadata could provide the threading automatically.

**Integration with orchestrators:**
If agents are spawned by an orchestrator that provides metadata (parent session, task ID, workflow step), threading becomes trivial. This suggests sx should have an extensible metadata system where orchestrators can annotate sessions.

---

### Follow-up resolution

Cross-reference follow-ups from session A with the content of later sessions B, C, D. Did the follow-up get addressed?

**Current problem:** The follow-ups report shows hundreds of items with no sense of which are stale, resolved, or still relevant. This makes the report almost useless at scale.

**Approach:**
- For each follow-up, search later sessions in the same project for evidence it was addressed
- Evidence could be: matching file edits, similar topic tags, explicit references
- Mark follow-ups as "likely resolved" vs "still open"
- This is essentially the cross-session threading problem applied specifically to follow-ups

**Simpler alternative:** When generating a briefing or context, only include follow-ups from the most recent N sessions per project. Older follow-ups are likely either resolved or no longer relevant. Not perfect but much better than showing everything.

---

### Error and failure analytics

Track what went wrong across sessions — not just what was accomplished.

**What to track:**
- Rate limit errors — frequency, timing, which projects/models
- Tool failures — which tools fail most often? What errors?
- Session kills — was the agent terminated mid-task? (Detectable from log structure: last entry is mid-assistant-response, or process status is "dead")
- Terminal left open after agent completion — detectable if PID is dead but session has a clean ending
- Crash recovery patterns — sessions that start with "recover" or "fix" or reference a previous failure

**Use cases:**
- Dev tool for improving agents: "My telescope MCP sessions have a 30% tool failure rate on transcript extraction — here's where they fail"
- Personal analytics: "I hit rate limits 15 times this week, mostly between 2-4 PM"
- System health: "3 sessions crashed mid-task yesterday — were they all the same issue?"

---

### Tool call sequence extraction

**`sx tools <session_id>`** — Ordered list of every tool call in a session with parameters.

**Why this matters for development:** When optimizing tool calling order and usage, you need to see the full sequence: what was called, in what order, with what parameters. This is huge for:
- Identifying unnecessary reads (reading the same file multiple times)
- Spotting inefficient patterns (grep → read → grep → read when one grep would suffice)
- Comparing approaches — two sessions tackling the same task with different tool sequences
- Understanding cache behavior — a Read of a 50K-token file that stays cached for 80 turns

**What it looks like:**
```
Session: 8b55043a | consolidation-run | 83m

Turn 1 (user): "Design and implement session-explorer..."
  [1] Glob("**/*.py")                              → 12 files
  [2] Read("/home/user/tools/session-explorer/...")  → 145 lines
  [3] Read("/home/user/.claude/projects/...")         → 2,847 lines  ← large read
  [4] Write("src/session_explorer/cli.py")           → new file
  [5] Write("src/session_explorer/cmd_index.py")     → new file
Turn 2 (user): "Now add the report system..."
  [6] Read("src/session_explorer/cmd_index.py")      → 120 lines (already read turn 1)
  ...
```

**Data availability:** The extraction already captures `tool_timeline` with tool names and timestamps. Adding parameter extraction (file paths, search patterns) would make this much richer. The data is in the JSONL logs — it's a matter of parsing it during extraction.

---

### Quality audit capability

**Two dimensions:**

1. **Audit sx itself** — Are our summaries, decisions, follow-ups, topics accurate? This is the test harness from tier 1, but as an ongoing capability rather than a one-time validation.

2. **Audit agent sessions** — Did an agent session accomplish what the user asked? Did it build the right thing? Did it diverge from the spec?

**For sx self-audit:**
- Periodically sample sessions and compare AI-generated summaries against actual content
- Track quality metrics over time — are summaries getting better or worse?
- A/B test prompt changes — run two versions of the summary prompt on the same sessions and compare

**For agent session audit:**
- Given a session and its opening prompt (the task), assess: was the task completed? Were there errors? Did the agent diverge from the request?
- This is the "agent deconvergence detection" concept in practical form
- Could be a summary prompt enhancement: add fields like `task_completion: "full|partial|diverged|failed"` and `divergence_notes: "..."`
- More sophisticated version: compare the session's output against a spec or task description

---

## Tier 4: Future / Stretch

### Output format improvements

- **`--format json`** on all reports for programmatic consumption
- **`--format markdown`** for shareable reports (weekly summaries, monthly archives)
- **`--compact`** flag for one-line-per-session views vs the current detailed output
- **Prettier terminal output** for human readability — alignment, borders, color
- If scheduling is implemented, markdown reports written to a file on a schedule would be valuable for archival and review

---

### Conflict detection

Two running sessions touching the same files in the same project.

**What it looks like:**
- `sx conflicts` — Show any currently running sessions that share recently-touched files
- Could be part of `sx running` output
- Useful as a dev tool: "Did parallel agents conflict during that multi-agent run?"

**Retrospective conflict detection:**
- After the fact, identify sessions that overlapped in time and touched the same files
- Helpful for diagnosing merge issues or unexpected state

---

### Subagent analysis

- Which agent types (Explore, Plan, general-purpose) are used most?
- Success rates per agent type
- Cost of subagents vs parent session
- Agent tree visualization for deeply nested agent spawning
- Failed subagent detection — subagents that errored or produced no useful output

---

### Semantic search

Beyond text matching — find sessions that are semantically related to a query.

- "Find sessions about authentication" should match sessions that discussed OAuth, JWT, session tokens, login flows, etc.
- Could use embeddings or a small model for query expansion
- Much more complex than text search — tier 4 for a reason

---

### Cross-project awareness

**Project groups / workstreams:**
The alias system handles project renaming, but there's a broader concept: workstreams. The beads consolidation identified three workstreams across 24 projects (Sales Demo Suite, Infrastructure, Research & Data). sx could support grouping projects into workstreams for aggregate reporting.

**Cross-project dependencies:**
Session A in project X creates a file or tool that session B in project Y depends on. Hard to detect automatically, but could be annotated manually or inferred from file paths and import statements.

**Scale considerations:**
At 3-5 active projects, detailed per-project views work fine. At 10-15+, the "all projects" briefing needs grouping, prioritization, or filtering by workstream. The alias system might bloat if agents are spawning many isolated workspace directories that should all be part of one project.

---

### Agent deconvergence detection

The stretch version of quality audit — detecting when an agent builds something different from what was requested.

**Why it's hard:** Requires understanding both the intent (from the prompt/spec) and the outcome (from the session content). Comparing these is a semantic judgment.

**Why it's valuable:** This is one of the most common failure modes with agents — they build something plausible but wrong. Catching this automatically would be transformative.

**Possible approach:** Compare the opening prompt / task description against the session's actual outcomes (files created, tools used, final assistant messages). Flag divergences. This could be a specialized summary prompt that focuses on task fidelity rather than activity description.

---

## Design Principles

These should guide all feature development:

1. **sx is a dumb tool.** It doesn't understand project structure, business logic, or workflows. It indexes, extracts, summarizes, and reports on session data. Intelligence comes from the consuming agent, not from sx itself.

2. **Pre-compute when cheap, lazy-load when expensive.** Indexing, extraction, and classification are free (no API calls). Summarization costs money. Reports should be instant. On-demand processing (like briefing --summarize) is the right pattern for API-dependent features. Warn the user when something will take more than a minute or cost money.

3. **Optimize for agent consumption first, human readability second.** The primary consumer is an Opus agent synthesizing a narrative. Output should be compact, structured, and high-signal. But humans also need to be able to glance at things — so prettier output matters too, just as a secondary concern.

4. **Don't filter by AI-generated status markers.** Use structural signals (turn counts, tool use, process status) for filtering. Show AI-generated status as contextual information only. See NOTES.md.

5. **Historical data always matters.** Don't assume "last 7 days" is always enough. Support full project lifecycle queries. But default to recent data for common operations.

6. **Don't build things without a use case.** Every feature should have a concrete scenario where someone would use it. "It would be nice to have" is not enough.

---

## Integration Map

How sx connects to other tools in the ecosystem:

```
brief (codebase crawler)
  ↕ context generation combines structure + history
sx (session explorer)
  ↕ beads task correlation
beads (task management)
  ↕ task-to-session mapping
hitch (hook manager)
  ↕ auto-inject context at session start
Claude Code
  ↕ session logs, memory files, process status
ccusage
  ↕ token/cost data enrichment
Gastown (orchestrator)
  ↕ threading metadata for multi-agent workflows
```

**Key integration points:**
- **brief + sx** → Combined codebase structure + session history in one context injection
- **beads + sx** → Correlate tasks to sessions, see which sessions worked on which tasks
- **hitch + sx** → Auto-run `sx context` at session start via hooks
- **ccusage + sx** → Token and cost data (already partially implemented)
- **Gastown + sx** → Orchestrator provides threading metadata, sx provides session analysis

---

## Open Questions

Things to figure out before or during implementation:

1. **How to correlate beads tasks to Claude Code sessions?** There might be matching timestamps, project directories, or explicit task references in session prompts. Need to investigate what data is available in both systems.

2. **What's the right token budget for context injection?** If `sx context` output gets injected at every session start, it needs to be compact. How many tokens is acceptable? 1K? 5K? Should it scale with context window size?

3. **Should the scheduling system be built into sx or use external cron?** Built-in is more portable but adds complexity. External cron is simpler but requires the user to manage crontab entries. A hybrid (sx generates the crontab entry, user installs it) might be best.

4. **How to handle the alias system at scale?** If an orchestrator spins up 10 isolated workspace directories for one project, that's 10 alias entries. Does the alias system need wildcard support or a different approach?

5. **What pricing data to use for cost estimates?** Hardcode known rates? Fetch from an API? Use ccusage's approach? Rates change — need a maintenance strategy.

6. **What's the right granularity for file tracking?** Track every file referenced in tool calls? Or just files that were written/edited? The former is comprehensive but noisy. The latter misses reads that influenced decisions.

7. **How much historical data is practical to index?** A month of heavy usage could be thousands of sessions. Does the index scale? Does the search?

8. **Should sx have a concept of "session importance" beyond noise filtering?** We decided against numeric scoring, but should there be a qualitative tier (routine/notable/critical) that a human or agent can assign after the fact?

9. **Is there value in sx tracking what humans do between agent sessions?** Manual file edits, git operations, etc. that happen outside of Claude Code but affect the project state. Probably out of scope, but worth asking.

10. **How should sx handle concurrent access?** If two agents try to run `sx index` at the same time, or one is writing while another is reading, what happens? Need at least basic file locking or atomic writes.
