# Ask: a site companion you can talk to

Ask is a multimodal, multi-turn conversation with the job site. Its memory is the Strata knowledge graph. People on site ask by voice, photo or text and get spoken and written answers grounded in the graph, with proof. They can also *tell* it things, and those become captures.

## 1. Principles

1. **Ask is Amber's first client.** The Ask agent talks to Strata **through the MCP server** (the `mcp` Python client over in-memory or streamable HTTP), never by importing the engine directly. Every Ask conversation is a live proof that the MCP tools work for an agent.
2. **The graph is the memory.** Long-term memory is the bi-temporal site graph. Short-term memory is the conversation state (below). Nothing else.
3. **Grounded or silent.** Every entity, room, quantity and date in an answer must come from a tool envelope in this turn or an earlier turn. A verifier checks this. Ungrounded claims are removed, or the answer becomes `needs_human`.
4. **Deterministic core, model at the edges.** Gemini is used for: transcription, image reading, planning tool calls (function calling), and phrasing the answer. Graph logic stays in the engine.

## 2. Conversation state (short-term memory)

A `sessions` table (SQLite, in the project DB) keyed by `session_id`. Per session:
- `turns[]`: question (text + modality + evidence ids), tool calls, envelope ids, answer, citations
- `focus`: the current subject entities, room and time window (`as_of`) that the conversation is about
- `resolved`: map of phrases to entity ids from earlier turns ("the big Trane unit" → eq:CH-4B), so follow-ups like "where was **it** on Tuesday?", "and the other one?" or "what about level 3?" resolve without re-asking
- `pending`: open questions the agent asked the user (clarifications), and draft captures awaiting confirmation

## 3. Turn pipeline

1. **Normalize input.**
   - Audio → transcript with timestamps (cached by hash).
   - Image → extraction with the engine's normal extractors (cached by hash).
   - Both are stored as Evidence.
2. **Resolve references.** Pronouns, ordinals ("second generator"), nicknames and deictic words ("this unit" + photo, "here" + room_hint) are resolved against the conversation state and planned graph, with confidence. If ambiguous → a clarifying question with candidates (not a guess).
3. **Plan + act** (agent loop, ≤ 6 steps). Gemini function-calling, with tools generated from MCP `list_tools`:
   - `where_is`, `verify_location`, `what_was_decided`, `get_changes`, `site_snapshot`, `explain_finding`
   - a new `graph_context`: a compact subgraph around entities/rooms as of t, with evidence ids. This is the GraphRAG retrieval step.
   - `ingest_capture` only when the user is clearly reporting something new, and only after confirmation.

   A deterministic fallback planner (intent rules + regex over planned ids) runs when there's no quota or the model fails.
4. **Compose.** Gemini writes `text` and `spoken` (≤ 40 words) from the collected envelopes only. Prompted with the facts as a numbered list carrying evidence ids, and asked to cite by id.
5. **Verify.** Extract every tag, room id, number and date from the answer, and check each against the envelopes' facts. Unsupported ones are dropped or rewritten, `grounded` is set, and citations are the evidence ids actually used.
6. **Respond** with an Envelope that has `answer` (AskAnswer) + `findings` / `evidence` / `entities`. Also a `session_id` and `follow_ups` (2–3 suggested next questions built from the graph, e.g. "Show the RFI draft", "Where was it on 3 Mar?").

## 4. Telling, not just asking

If the user says something that is new site information ("we just moved PDU-2B to bay 3", or a photo + "this arrived damaged"), Ask drafts a capture (voice/photo + structured interpretation) and asks for confirmation. Once confirmed, it is ingested through MCP `ingest_capture`. The graph changes, findings update, and the console shows it live. This is the "talk to the site" loop.

## 5. Interfaces

- `POST /api/projects/{pid}/ask` (multipart: `text?`, `audio?`, `image?`, `session_id?`, `room_hint?`, `role?`) → Envelope.
- `POST /api/projects/{pid}/ask/stream` → SSE events: `transcript`, `resolved`, `step` (each tool call + summary), `answer_delta`, `answer` (final Envelope).
- MCP tool `ask_site(question, image_base64?, audio_base64?, filename?, session_id?)`.
- CLI `uv run strata ask "..." [--image] [--audio] [--session]` and `uv run strata chat` (interactive REPL with memory).

## 6. Ask evaluation (part of eval/)

`truth/ask_eval.jsonl` per project. 25–40 items, including **multi-turn dialogues** (follow-ups with pronouns), photo questions, audio questions, unanswerable questions (should abstain), and "telling" turns.

Metrics:
- **entity accuracy:** the answer names the right entities, rooms and dates
- **grounding rate:** share of answer claims supported by envelopes; must be ≈ 1.0
- **citation precision/recall:** against the expected evidence
- **abstention:** precision/recall of `needs_human` on unanswerable items
- **follow-up resolution accuracy**
- **latency p50/p95** and **cost per turn**

Reported in `eval/reports/<project>_ask.md`.
