---
name: field-notes
description: Optional Field Notes extension discipline — zero-pollution verbatim capture into customizable physical buckets.
---

# Field Notes Optional Extension Skill

1. **Human-Initiated Only**: Call `note_capture` ONLY when the user explicitly asks to save a snippet. Never auto-capture in the background.
2. **Verbatim & Zero AI Pollution**: Save only the exact sentences indicated by the user. Never pass `summary`, `analysis`, `interpretation`, or `tags`.
3. **Verbatim Trigger Prompts**: If passing `user_prompts_verbatim`, copy the user's exact prompt verbatim without paraphrasing.
4. **One-Line Confirmation**: After saving, reply with one brief confirmation line (e.g. `Saved to Counter & Risk (id: ...)`). Do not ask follow-up organizing questions.
5. **Clean Retrieval**: Call `note_pull(..., include_ai_speculation=false)` by default so human intent, objective snapshot, and verbatim excerpt are shown cleanly.
