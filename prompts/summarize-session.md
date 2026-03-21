You are analyzing a Claude Code session log extraction. Produce a structured summary.

## Session Metadata
- Session ID: {{session_id}}
- Project: {{project_name}} ({{project_path}})
- Slug: {{slug}}
- Duration: {{duration_minutes}} minutes
- User turns: {{user_turn_count}}
- Assistant turns: {{assistant_turn_count}}
- Tools used: {{tool_summary}}
- Cost: ${{total_cost}}
- Models: {{models_used}}
- Status: {{process_status}}

## Opening Prompt (why this session was started)
{{opening_prompt}}

## All User Messages (chronological)
{{all_user_messages}}

## Last 3 Assistant Responses
{{last_assistant_messages}}

## Subagents Spawned
{{subagent_list}}

## Files Touched
{{files_touched}}

---

Produce ONLY valid JSON with no other text, using this schema:
{
  "one_line": "...",
  "bullets": ["...", "..."],
  "status": "completed | in-progress | stalled | needs-attention",
  "status_reason": "...",
  "followups": ["...", "..."],
  "key_decisions": ["..."],
  "topics": ["...", "..."]
}

Rules:
- "one_line" should be 10-15 words capturing what the session accomplished
- "bullets" should be 3-5 key things that happened, in chronological order
- "status": use "completed" if the work reached a natural endpoint, "in-progress" if actively working, "stalled" if abandoned mid-task, "needs-attention" if there are clear unresolved items
- "followups" should list concrete next actions. Empty list if none identified.
- "key_decisions" should capture any choices made during the session
- "topics" should be 2-4 categorization tags
