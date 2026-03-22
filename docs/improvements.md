# Session Explorer Improvements

Planned and implemented improvements based on real-world usage of sx for project-level and time-range queries.

## The Problem

sx produces **per-session summaries**, but users ask **project-level and time-range questions**:
- "What happened in this project this week?"
- "What's been going on across my projects?"
- "What are the important things I should know about?"

There's a gap between what sx outputs (session-level data) and what the user needs (synthesized, scoped intelligence).

### Specific pain points observed

1. **No scoped query.** Getting project + date-range data required running multiple commands (timeline, project report, manual grep), then mentally intersecting the results.

2. **Noise drowning signal.** A 7-day timeline showed 166 sessions for one day alone — most were empty, rate-limited, or abandoned. The 5-6 sessions that mattered were buried in noise.

3. **Pipeline is batch, questions are on-demand.** When someone asks "what happened this week?", they don't want to wait for index → extract → summarize across 341 sessions. They want the answer for the specific scope they asked about.

4. **Status markers are unreliable.** The summary `status` field (completed/stalled/in-progress/needs-attention) is Haiku's judgment call with no structural backing. See NOTES.md for details. Reports that filter by status produce inconsistent results.

5. **No narrative synthesis layer.** Even with all the data, the consuming agent (typically Opus) must manually synthesize a coherent narrative from individual session summaries. This is actually fine — Opus is better at synthesis than a cached summary would be — but sx should make the data easier to consume.

## Implemented Changes

### 1. `sx briefing` command

A data preparation command that scopes, filters, and packages session data for LLM consumption.

```bash
sx briefing consolidation-run              # last 7 days (default)
sx briefing consolidation-run --since 20260314
sx briefing all --since 20260314 --until 20260321
sx briefing consolidation-run --summarize  # on-demand summarize first
sx briefing consolidation-run --summarize --yes  # skip confirmation
```

What it does:
1. Loads the index, filters by project + date range
2. Classifies sessions, filters out noise (empty/failed)
3. Checks extraction and summary status for remaining sessions
4. If `--summarize`: extracts and summarizes unsummarized substantive sessions on the spot
5. Outputs a compact, LLM-optimized data package

What it does NOT do:
- Generate narrative synthesis (that's the consuming agent's job)
- Cache its output (it goes stale immediately when more work happens)
- Filter by summary status markers (unreliable, see NOTES.md)

Output format: Chronological session list. Summarized sessions get full summary data, unsummarized sessions get index-level metadata (opening prompt, stats). Grouped by project when showing all projects.

### 2. Date filtering on all reports

All report commands now accept `--since` and `--until` flags:

```bash
sx timeline --since 20260318
sx attention --since 20260314 --until 20260321
sx project consulting-research --since 20260318
sx followups --since 20260318
```

Date format: YYYYMMDD or YYYY-MM-DD.

### 3. Noise suppression by default

All reports now hide empty and failed sessions by default. Use `--all` to include them.

A session is classified as noise based on structural signals at index time:
- **empty**: 0 user turns AND 0 assistant turns
- **failed**: user sent a message but assistant never responded (rate limit, crash, etc.)

These classifications use the `session_class` field computed during indexing. No summary/API data needed.

Sessions classified as **minimal** (single exchange, no tool use) are NOT hidden by default — they may contain a meaningful clarification or decision even if brief.

### 4. On-demand summarization in briefing

When `sx briefing` encounters unsummarized substantive sessions, it:
1. Reports how many need processing
2. With `--summarize`: extracts and summarizes them on the spot
3. Shows cost/time estimate and asks for confirmation (skip with `--yes`)

This is the "lazy loading" model — sessions are only processed when their data is actually needed, not in a 341-session batch run.

### 5. Session classification at index time

`sx index` now computes a `session_class` for each entry:
- `"empty"` — 0 user turns, 0 assistant turns
- `"failed"` — user spoke, assistant never responded
- `"minimal"` — single exchange, no tool use
- `"substantive"` — real work happened

This is stored in `index.json` and used by all downstream commands for noise filtering. It uses purely structural signals (turn counts, tool use counts) — no text analysis or API calls.

### 6. Noise-aware batch summarization

`sx summary --from-index` now skips noise sessions by default, avoiding wasted API calls on empty/failed sessions. Use `--all` to include them.

## Design Decisions

### Why not cache briefing output?
Briefings go stale the moment more work happens. The consuming agent (Opus) can read 6-10 session summaries and synthesize a narrative trivially. The value is in data preparation (scoping, filtering, packaging), not in pre-generating narratives.

### Why not score session significance?
Volume metrics (duration, tool count, subagent count) are misleading. An 11-hour scraping session with thousands of tool calls is trivially summarizable in one sentence. A 10-minute session with a key architectural decision is far more important. Significance is context-dependent — the scraping session matters when asking "how much data do we have?" but not when asking "what decisions were made?" Let the consuming agent judge relevance.

### Why classify at index time instead of extraction time?
The index is always available and fast to load. Extractions may not exist yet. By classifying at index time, all downstream commands can filter noise without requiring the full extraction pipeline.

### Why not fix the status markers?
The status markers (completed/stalled/etc.) are Haiku's qualitative judgment. Improving them requires better prompt engineering and potentially cross-session context. This is future work. For now, we use structural classification (session_class) for filtering and treat status as contextual information only.
