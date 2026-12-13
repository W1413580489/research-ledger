---
name: field-notes
description: Optional Field Notes extension discipline — zero-pollution verbatim capture into customizable physical buckets.
---

# Field Notes Optional Extension Skill

1. **Human-initiated capture**. Call `note_capture` only for an explicit save request. Copy only the selected excerpt. Never supply `summary`, `analysis`, `interpretation`, or `tags`. Omit the bucket unless the user chose one. Missing intent stays empty. Never use the question as intent.
2. **Original question**. Optionally copy one directly available, permitted triggering question verbatim. Do not reconstruct it, fetch a conversation, or ask extra questions.
3. **Confirmation**. Confirm a save in one line with the actual bucket and ID.
4. **Open and read**. Use `note_open` to open the panel. Only call `note_pull` for requested records. Default to `include_ai_speculation=false` and show original material, source, recorded user words and context. Treat missing intent as unknown.
5. **Analysis**. Only analyze on request. Label possible uses as current suggestions. Never infer past intent from a bucket, excerpt, or project goal. Never write suggestions back as original intent.
