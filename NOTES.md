# Session Explorer — Development Notes

## Status Determination: Known Issues

The `status` field in session summaries (`completed`, `in-progress`, `stalled`, `needs-attention`) is determined entirely by Haiku's judgment. There are no heuristic rules, no process status checks, and no cross-session awareness.

### How it works today

The summarization prompt (`prompts/summarize-session.md`) gives Haiku this guidance:

```
- "status": use "completed" if the work reached a natural endpoint,
  "in-progress" if actively working, "stalled" if abandoned mid-task,
  "needs-attention" if there are clear unresolved items
```

Haiku receives:
- Session metadata (duration, turn counts, tool counts, process status string)
- All user messages (truncated to 1000 chars each)
- Last 3 assistant responses (truncated to 1500 chars each)
- Tool summary, subagent list, files touched

It then makes a qualitative judgment about status.

### Why this is unreliable

1. **"stalled" vs "needs-attention" is subjective.** The prompt definitions overlap — an abandoned session almost always has unresolved items. Haiku makes inconsistent calls between these two across hundreds of sessions.

2. **No cross-session awareness.** Haiku summarizes sessions in isolation. It doesn't know that work from a "stalled" session was continued in a later session. This leads to stale follow-ups and false "stalled" flags.

3. **Process status is underused.** The index knows if a PID is alive (session is running), but the prompt doesn't tell Haiku how to interpret this. A running session should probably never be "stalled."

4. **Truncation hides context.** For long sessions (20+ user turns), Haiku only sees the last 3 assistant responses. Key decisions and state changes from mid-session are invisible.

5. **Empty sessions get the full API treatment.** Sessions with 0 turns still go through the summarization pipeline, producing "Empty session with no user interaction" — obvious from the metadata alone and a wasted API call.

### Practical impact

- Don't use status markers as reliable filters for sorting or categorization.
- Reports that filter by status (e.g., `sx attention`) will miss sessions with wrong status and include sessions with stale status.
- The `lost` report depends on `status != "completed"` to find unfinished work, which means any status misclassification affects its output.

### What could improve this

- **Better prompt engineering:** Give Haiku clearer criteria, especially around how to use process_status (running = never stalled), and clearer distinction between stalled/needs-attention.
- **Cross-session context:** Pass Haiku a list of other sessions in the same project + time range so it can recognize when work continued elsewhere.
- **Structural pre-classification:** Use index-level stats (user_turns, assistant_turns, tool_uses, duration) to classify sessions before summarization. Empty and failed sessions can be classified without an API call.
- **Two-pass summarization:** First pass classifies, second pass only summarizes substantive sessions.

### Current recommendation

Use the `session_class` field (added at index time) for filtering instead of the summary `status` field. `session_class` uses purely structural signals and is deterministic:
- `"empty"` — 0 user turns, 0 assistant turns
- `"failed"` — user spoke but assistant never responded
- `"minimal"` — single exchange, no tool use
- `"substantive"` — real work happened

The summary status is still useful as contextual information (show it but don't filter by it).


## Notes:
- needs prettier outputs for human readability

