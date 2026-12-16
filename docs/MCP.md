# Strata over MCP

Strata is an MCP server. Amber, Claude Desktop, or any MCP client connects to it and gets
sixteen tools that answer questions about the physical job site and run the work that follows from them. Every tool returns one `Envelope`
(see [`strata/schema.py`](../strata/schema.py)): structured, cited, and carrying a confidence score.

## Connect

### stdio (local: Claude Desktop, Claude Code, any desktop agent)

```json
{
  "mcpServers": {
    "strata": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/repo", "run", "strata-mcp"],
      "env": { "STRATA_PROJECT": "alpha" }
    }
  }
}
```

In Claude Desktop this goes in `claude_desktop_config.json`. In Claude Code, run
`claude mcp add strata -- uv --directory /absolute/path/to/repo run strata-mcp`.

### Streamable HTTP (remote agents such as Amber)

```bash
uv run strata-mcp --http                 # MCP only, http://127.0.0.1:8001/mcp
uv run strata serve                      # MCP on :8001 and the REST API + UI backend on :8000
```

URL: `http://127.0.0.1:8001/mcp`. It binds to localhost with DNS-rebinding protection on.
Use `--host 0.0.0.0` only behind your own auth proxy. `strata serve` runs both servers in one
process, so a capture Amber ingests over MCP shows up straight away on the UI's live stream.

### Environment

| Variable | Meaning |
|---|---|
| `STRATA_PROJECT` | default `project_id` when a tool call omits it |
| `STRATA_PROJECTS_DIR` | where projects live (default `data/projects/`) |
| `STRATA_AUTO_REPLAY=1` | replay the project's capture manifest the first time a project is opened (demo servers) |
| `STRATA_ASK_PROVIDER` | `auto` (Gemini when a key is set, else rules), `gemini`, or `rules` (deterministic planner, no model) |
| `STRATA_ASK_MODEL` | Gemini model for Ask planning and phrasing (default: `STRATA_VISION_MODEL`) |
| `STRATA_STUB=1` | serve synthetic envelopes from `strata/_stub_service.py` (interface development only) |
| `STRATA_MCP_TEXT=summary` | send only the one-line text block, not the JSON text copy |
| `STRATA_MCP_TEXT_LIMIT` | size cap for the JSON text copy (default 25000 characters) |
| `STRATA_WRITE_TOKEN` | when set, write tools called over streamable HTTP need `Authorization: Bearer <token>`; reads stay open, stdio is exempt |
| `STRATA_DEMO=1` | enables the stage-kit REST routes `demo/reset` and `demo/ingest` |

## What a tool call returns

- **`structuredContent`**: the Envelope. Each tool publishes the Envelope JSON Schema as its
  `outputSchema`, so clients can validate it.
- **`content[0]`**: one line, for example
  `[needs_human] CH-4B is in L3-MECH-301 per a site-walk decision; drawing, submittal and schedule still say L4-MECH-401 | confidence 0.91 | 1 finding(s) | 4 evidence | NEEDS HUMAN: ...`
- **`content[1]`**: the same Envelope as JSON text, for clients that ignore `structuredContent`.
  This follows the MCP spec's backward-compatibility advice. It is dropped when larger than 25k characters.
- **`isError`** is true only when `status == "error"`.

Failures never surface as protocol errors. A bad project id, a malformed time, a missing file or
an engine crash all come back as an Envelope with `status: "error"`, `confidence: 0` and a
`summary` that says what to fix, such as the list of valid project ids or an example ISO time.

## Tools

Every tool also takes an optional `project_id`, a folder under `data/projects/`. When it is omitted,
the server uses `$STRATA_PROJECT`, then the only project, then `alpha`. Times are ISO 8601; a time
without an offset is read in the project's timezone.

| Tool | Annotations | Arguments | Returns (Envelope fields that matter) |
|---|---|---|---|
| `ingest_capture` | write | `file` (path, absolute or project-relative) **or** `content_base64` + `filename`; `kind` (`photo`, `nameplate`, `slip`, `voice`, `meeting`, `video`, `whiteboard`, `document`); `sim_time`; `device_id`; `location_hint`; `note`; `ticket_id?` (the capture is that ticket's proof); `by_role?`; `step_id?` (Build Steps: the capture or `note` claims that step; judged in order) | `findings` the capture caused, `graph_delta`, `evidence`, `actions`; with `ticket_id` the ticket moves to `proof_submitted` with a pre-check |
| `ingest_site_walk` | write | `file` or `content_base64` + `filename` (video or audio); `started_at`; `device_id` | as above; decisions heard in narration, evidence with `frame_ts` / `t_start` |
| `verify_location` | read-only, idempotent | `room_id`, `as_of?` | one finding per item in or planned for the room: `VERIFIED_MATCH`, `WRONG_LOCATION`, `SPEC_MISMATCH`, `DECISION_NOT_IN_SYSTEM`, ... |
| `where_is` | read-only, idempotent | `query` (tag, serial, PO, description), `as_of?` | a `LOCATED` finding; `timeline` of sightings and moves; `AMBIGUOUS_IDENTITY` with `candidates` when unsure |
| `what_was_decided` | read-only, idempotent | `topic?`, `room_id?`, `since?`, `until?` | `timeline` of decisions (role, what, when, audio seconds); `DECISION_NOT_IN_SYSTEM`, `CONFLICTING_DECISIONS` |
| `get_changes` | read-only, idempotent | `cursor?`, `limit` (1–500, default 50) | new `findings` since `cursor`, plus the next `cursor`; the summary says when more is waiting |
| `site_snapshot` | read-only, idempotent | `as_of?` (default: latest capture), `room_id?`, `layer?` (`planned`, `observed`, `decision`), `max_nodes` (default 300) | `snapshot` (nodes and edges valid **and** known at `as_of`); trimmed with a note when over `max_nodes` |
| `explain_finding` | read-only, idempotent | `finding_id` | the finding with expected / observed / decision claims, candidates, actions, all evidence |
| `resolve_finding` | write, idempotent | `finding_id`, `resolution`, `by_role` | the updated finding (`resolved: true`) |
| `graph_context` | read-only, idempotent | `entities?` (tags or ids), `room_id?`, `as_of?`, `hops` (1–2), `max_facts` | `timeline` = ranked facts (`fact`, `kind`, `entity_ids`, `evidence_ids`, `valid_from`, `confidence`). The retrieval step before answering a free-form question |
| `resolve_reference` | read-only, idempotent | `text` ("the big Trane unit", "CH 48"), `context_entities?`, `room_hint?` | ranked `entities` with scores and reasons in `timeline`; `needs_human` + a question when ambiguous |
| `ask_site` | write (only a confirmed report writes) | `question?`, `image_base64?`, `audio_base64?`, `filename?`, `session_id?`, `room_hint?`, `role?` | `answer` (AskAnswer): `text`, `spoken`, `citations`, `steps`, `grounded`, `session_id`, `follow_ups`, `draft_capture` |
| `tickets` | write, not idempotent | `action` (`list`, `get`, `assign`, `ack`, `start`, `submit_proof`, `verify`, `reject_proof`, `choose_option`, `close_without_proof`, `escalate`, `reopen`, `authorize`, `cant_do`); `ticket_id?`; `role?`, `state?` (default `open`), `source?` (list); `by_role` (every write); `note?`; `capture_id?`; `option_id?`; `as_of?` | `timeline` = Tickets (doer, accountable, verifier, proof spec, `need_by`, `options`, `drafts`, `precheck`, `events`). A refused action is an `error` Envelope saying why; nothing changes |
| `dependencies` | read-only, idempotent | `tag?`, `activity_id?`, `lookahead_days` (1–14, default 3), `frontier_role?`, `as_of?` | with `tag`: `summary` = who is blocking whom, `timeline` = a `chain` row (ordered steps: state, owner, Cx level, hold/witness) then `risk` rows. Without: every risk in the look-ahead and the `frontier` (ready now) |
| `changes` | write, not idempotent | `action` (`list`, `approve`, `reject`, `pick`); `change_id?` (approve / reject); `finding_id?` (pick: a `CONFLICTING_DECISIONS` finding id or the pick ticket id); `keep?` (`A`, `B`, a decision id, or `need_engineer`); `by_role` (every write); `note?`; `as_of?`; `include_answered?` (list) | list: `timeline` = open pick tickets first (options A / B each carry `source`: quotes, `said_at`, `source_kind`, `speaker_role`, `evidence_id`, `t_start`, and `impact`: `records`, `supersedes`, `told`, `schedule`, `work_done`), then ChangeRequests; `needs_human` + `human_question` while anything waits. pick: the loser stays on record as superseded history, its conflict findings resolve, the listed roles get the final answer in-app. A wrong role is an `error` Envelope; nothing changes |
| `inbox` | write (mark read only), idempotent | `role`, `unread_only?`, `mark_read?` (ids or `["all"]`), `as_of?` | `timeline` = Notifications, newest first (`kind`, `title`, `body`, `ticket_id`, `interrupt`, `read`). In-app only: Strata never sends anything outside |
| `checklist` | write, not idempotent | `action` (`list`, `cascade`, `ack`, `done`, `cant_do`); `role` (list); `change_id` (cascade); `ticket_id` + `by_role` (ack / done / cant_do); `note` (required for `cant_do`); `capture_id?` (done); `date?`; `as_of?` | list: `item` rows for the role by need-by (`status`: told, acked, late, never_acked, cant_do, to_check) and, for the project manager, `change` rows first (`total`, `done`, `late`, `never_acked`, `cant_do` with reasons, `closed`, `children`). An approved change opens one item per affected role; every child's state rolls up to the PM in-app |
| `site_fly` | write, not idempotent | `action` (`list`, `status`, `get`, `request`); `flight_id` (get, status); `verdict?` (`match`, `updates`, `contradicts`, `unknown`; comma-separated), `t_from?`, `t_to?` (get, seconds); `area?`, `note?`, `by_role?` (request) | get: `timeline[0]` = the flight with `tags` (`t_start`, `t_end`, `label`, `room_id`, `planned_room_id`, `entity_id`, `verdict`, `boxes` [{t, bbox}], `evidence_ids` with frame_ts + bbox locators, and `finding_id` + `ticket_id` for updates / contradictions). status: per-flight progress while frames are read. request: an in-app ticket for the `drone_operator` role and the operator card (phone shown as text; Strata never dials or texts). Add a flight with `ingest_capture(kind="flight", file=…)` |
| `crew_scores` | read-only, idempotent | `period?` (`all`, `week`, or an ISO date), `as_of?` | `timeline` = one `crew` row per role (`assigned`, `done_on_time`, `done_late`, `late`, `median_ack_h`, `first_pass`, `reopened`, `open_now`, `points`, `weeks`, `rank`, and `events`: the ticket events behind every number) plus a `rules` row. Fewer than 3 tasks: `note` = "not enough work yet", no rank |
| `build_steps` | read-only, idempotent | `action` (`next`, `list`, `explain`, `why_blocked`); `element?` (element id or step id); `crew?` (a role: only its steps; `project_manager` / `superintendent` see all); `level?`; `area?` (`yard`, `dh101`, `elec111` or a room id); `as_of?` | the instruction book. `step` rows (`id`, `element`, `label`, `owner`, `date`, `state` = `done`/`ready`/`curing`/`waiting`/`caught`, `reason`, `rule`, `cite`, `proof`, `n`, `of`), `element` rows (`box` on `sheet`, `status`, `current`), `catch` rows (`wrong_piece`, `out_of_order`, `too_early`, `skipped`; `sentence`, `rule`, `ticket_id`, `fixed`), `risk` (3-day look-ahead), `crew` ("Next up: …"), `rule` (plain words for a trade crew), `progress`. Prove a step with `ingest_capture(step_id=…)` |

The tool names are the contract names in CONTRACT §8. Clients namespace them by server, for
example `mcp__strata__where_is` in Claude, so they don't need a `strata_` prefix.

### Which tool when (tickets)

1. `tickets(action="list", role=…)` for someone's work.
2. `dependencies(tag=…)` before booking a crew or a crane.
3. `ingest_capture(file, ticket_id=…)` to submit a photo as proof.
4. `tickets(action="verify")` only as a role other than the doer: the two-person rule refuses the doer.
5. `inbox(role=…)` for holds (`DO NOT CONNECT …`), released steps and verifications.
6. `changes(action="list")` for what waits on the project manager: changes to approve or reject, and conflicting
   decisions to pick between. Ask the person; never approve or pick on their behalf. Then
   `changes(action="pick", finding_id=…, keep="A"|"B"|"need_engineer", by_role="project_manager")` records the pick.
7. `checklist(action="list", role=…)` for "what's on my list" (the PM also sees the changes in flight);
   `checklist(action="cascade", change_id=…)` for one change; the doer answers with `checklist(action="ack"|"done"|"cant_do",
   ticket_id=…, by_role=…, note=…)`. `inbox(role=…)` is the notification center (`mark_read` to mark read).
8. `crew_scores(period=…)` for "who's behind this week?": points come only from ticket events, each number with its events.
9. Never say anything was "sent": notifications are in-app only ("queued in-app for the superintendent").
10. Drone flights: `ingest_capture(kind="flight", file=…)` reads a flight (1 fps, 4 frames per model call, cached by
   content hash); `site_fly(action="status")` while it reads; `site_fly(action="get", flight_id=…, verdict="contradicts")`
   for what contradicts the records, then `tickets(action="get", ticket_id=…)`; `site_fly(action="request", area=…)` asks
   the drone operator in-app and returns their card (phone as text, never dialled).

11. Build Steps: `build_steps(action="next", crew=…)` for "what do I do next?"; `build_steps(action="list", area=…)`
   for the booklet (Step N of M, plan, catches, look-ahead); `build_steps(action="why_blocked", element=…)` for "why
   can't we pour?"; `ingest_capture(step_id=…, note=… or file=…)` proves a step. Caught work becomes a ticket.

Strata never releases a gate step (energized, first start) by itself; the authorized role signs it off.

## Resources

| URI | Content |
|---|---|
| `strata://projects` | Envelope: `entities` = projects; `timeline` = each `project.json` plus the engine backend in use |
| `strata://project/{id}/graph` | Envelope with the current full snapshot |
| `strata://finding/{id}` | Envelope explaining one finding, searched across projects |
| `strata://evidence/{id}` | Envelope holding one `Evidence` record: file, sha256, locator, excerpt |

## Confidence and hand-off to a human

Strata never guesses. Each `Finding` carries `confidence` (0–1). The Envelope's `confidence`
is the minimum over the unresolved findings that drive its status, or 1.0 when there are none.

| `status` | Meaning | What the calling agent should do |
|---|---|---|
| `ok` | Answered, every finding above threshold | Act on it and cite `evidence` |
| `needs_human` | At least one finding is below threshold, ambiguous, or needs a sign-off | Don't act. Send `human_question` (top level, or per finding) to the role in the related `DraftAction.to_role`, then call `resolve_finding` once they answer |
| `no_match` | Nothing in the graph matches | Report that it's unknown. Don't substitute a near match |
| `error` | The call failed | Read `summary`, fix the arguments, retry |

`needs_human: true` always comes with a concrete `human_question`. Items that resolve to nothing
come back as `UNMATCHED_ITEM`, and close calls come back as `AMBIGUOUS_IDENTITY` with ranked
`candidates`, each with its `reasons`. Strata never picks a candidate for you. `actions` are drafts only
(`status: "draft"`, `requires_approval: true`); Strata never sends anything.

**Citations.** Every `evidence_ids` entry in a finding or claim is in `envelope.evidence`, and
each one names a file (`source`, `sha256`) and a `locator`: `bbox` for a photo region, `t_start`/`t_end`
for audio seconds, `frame_ts` for a video frame, `row` for a CSV line, `svg_element_id` for a drawing element.
Over REST, `GET /api/projects/{pid}/evidence/{eid}/file` streams the raw file and supports HTTP Range.

**The push loop.** Poll `get_changes` with the last `cursor`. Finding ids are stable hashes,
so a replay or re-ingest never produces a duplicate.

## Example: `DECISION_NOT_IN_SYSTEM`

The case Strata exists for. A stateless checker would call the chiller below "wrong location".
Strata heard the superintendent move it on the site walk, so it says the chiller is right on
site and that the records are stale. This is an illustrative envelope; `tests/interface/test_docs.py`
checks that it validates against the schema.

```json
{
  "schema": "strata/1.0",
  "tool": "verify_location",
  "request_id": "req_4f1c2a9be0d3",
  "project_id": "alpha",
  "as_of": "2026-11-04T10:42:00-05:00",
  "status": "needs_human",
  "summary": "CH-4B is installed in L3-MECH-301 as decided on the 3 Nov site walk; the drawing, submittal and schedule still place it in L4-MECH-401. Raise an RFI before the records drift further.",
  "confidence": 0.91,
  "needs_human": true,
  "human_question": "Superintendent moved CH-4B to L3-MECH-301 on the 3 Nov site walk. Should the project engineer issue an RFI to revise drawing M-401 and the schedule?",
  "findings": [
    {
      "id": "fd_8c2e71b04a19",
      "code": "DECISION_NOT_IN_SYSTEM",
      "severity": "high",
      "title": "CH-4B relocated to L3-MECH-301 by site decision; records not updated",
      "explanation": "Equipment schedule row 14 and drawing M-401 specify CH-4B in L4-MECH-401. The nameplate photo from 4 Nov shows CH-4B (S/N YK-22-03817) in L3-MECH-301. On the 3 Nov site walk the superintendent said at 02:16 'CH-4B goes to three-oh-one instead, the fourth floor slab isn't ready'. The site matches the decision; the system records are stale.",
      "subject": { "id": "eq:CH-4B", "type": "Equipment", "label": "CH-4B, 500 ton centrifugal chiller", "tag": "CH-4B" },
      "location": { "id": "room:L3-MECH-301", "type": "Room", "label": "L3-MECH-301 Mechanical Room" },
      "expected": {
        "summary": "Specified in L4-MECH-401 (equipment schedule, drawing M-401)",
        "values": { "room": "L4-MECH-401", "sheet": "M-401" },
        "evidence_ids": ["ev_1a7f03c2d9e4", "ev_52b9e08a1c37"]
      },
      "observed": {
        "summary": "Nameplate CH-4B read in L3-MECH-301 (door QR tag and drawing match)",
        "values": { "room": "L3-MECH-301", "serial": "YK-22-03817" },
        "evidence_ids": ["ev_9d04c6e2b871"]
      },
      "decision": {
        "summary": "Superintendent: move CH-4B to 301 (site walk, 3 Nov)",
        "values": { "by_role": "superintendent", "to_room": "L3-MECH-301", "reason": "L4 slab not ready" },
        "evidence_ids": ["ev_e3a1f5b7c602"]
      },
      "confidence": 0.91,
      "needs_human": true,
      "human_question": "Superintendent moved CH-4B to L3-MECH-301 on the 3 Nov site walk. Should the project engineer issue an RFI to revise drawing M-401 and the schedule?",
      "candidates": [],
      "action_ids": ["act_rfi_7e2d", "act_upd_19bc"],
      "node_ids": ["eq:CH-4B", "room:L3-MECH-301", "room:L4-MECH-401", "obs:cap_0031#1", "dec:cap_0024#2"],
      "edge_ids": ["e_specified_ch4b_401", "e_observed_ch4b_301", "e_supersedes_ch4b"],
      "detected_at": "2026-11-04T10:41:12-05:00",
      "resolved": false
    }
  ],
  "entities": [
    { "id": "eq:CH-4B", "type": "Equipment", "label": "CH-4B, 500 ton centrifugal chiller", "tag": "CH-4B" },
    { "id": "room:L3-MECH-301", "type": "Room", "label": "L3-MECH-301 Mechanical Room" },
    { "id": "room:L4-MECH-401", "type": "Room", "label": "L4-MECH-401 Mechanical Room" }
  ],
  "actions": [
    {
      "id": "act_rfi_7e2d",
      "kind": "rfi",
      "title": "RFI: confirm relocation of CH-4B from L4-MECH-401 to L3-MECH-301",
      "to_role": "project_engineer",
      "body": "On the 3 Nov site walk the superintendent relocated CH-4B to L3-MECH-301 because the L4 slab is not ready (recording 02:16). CH-4B is now set in L3-MECH-301 (nameplate photo, 4 Nov). Please confirm with the engineer of record and revise M-401, the equipment schedule and activity MECH-L4-220.",
      "status": "draft",
      "requires_approval": true
    },
    {
      "id": "act_upd_19bc",
      "kind": "update_record",
      "title": "Update CH-4B location in the equipment schedule and schedule activity",
      "to_role": "project_engineer",
      "body": "Change the CH-4B room from L4-MECH-401 to L3-MECH-301 once the RFI is answered.",
      "status": "draft",
      "requires_approval": true
    }
  ],
  "evidence": [
    {
      "id": "ev_1a7f03c2d9e4",
      "source": "planned/equipment.csv",
      "source_kind": "csv",
      "sha256": "3b5d5c3712955042212316173ccf37be8000e4e5c1b0d3a1e9a3c1f0a4b2d6e8",
      "locator": { "row": 14, "column": "room_id" },
      "excerpt": "CH-4B,chiller,York,YK-500,{\"tons\": 500},L4-MECH-401,SUB-M-023,PO-4410,2,MECH-L4-220",
      "extracted_by": "csv"
    },
    {
      "id": "ev_52b9e08a1c37",
      "source": "planned/drawings/M-401.svg",
      "source_kind": "svg",
      "sha256": "a1f2e3d4c5b6a7980112233445566778899aabbccddeeff00112233445566778",
      "locator": { "svg_element_id": "eq-CH-4B" },
      "excerpt": "symbol data-tag=CH-4B inside room L4-MECH-401",
      "extracted_by": "deterministic"
    },
    {
      "id": "ev_9d04c6e2b871",
      "source": "captures/day3/IMG_0412.jpg",
      "source_kind": "image",
      "sha256": "0f9e8d7c6b5a49382716051f2e3d4c5b6a798011223344556677889900aabbcc",
      "locator": { "bbox": [0.31, 0.22, 0.68, 0.47] },
      "excerpt": "TAG CH-4B  MODEL YK-500  S/N YK-22-03817  460V 3PH",
      "extracted_by": "cache:gemini-flash-lite"
    },
    {
      "id": "ev_e3a1f5b7c602",
      "source": "captures/day2/sitewalk_L3_L4.m4a",
      "source_kind": "audio",
      "sha256": "c7d8e9f00112233445566778899aabbccddeeff00112233445566778899aabb0",
      "locator": { "t_start": 136.2, "t_end": 141.8 },
      "excerpt": "CH-4B goes to three-oh-one instead, the fourth floor slab isn't ready.",
      "extracted_by": "cache:gemini-flash-lite"
    }
  ],
  "graph_delta": null,
  "snapshot": null,
  "timeline": null,
  "cursor": null,
  "telemetry": {
    "latency_ms": 184,
    "models": [
      { "model": "gemini-flash-lite", "calls": 0, "cache_hits": 2, "input_tokens": 0, "output_tokens": 0, "usd": 0.0 }
    ]
  },
  "provenance_hash": "5e0c9a3f1b7d24e68a90c1f3d5b7e9a0c2e4f6a8b0d2f4e6a8c0e2a4c6e8a0b2"
}
```

How Amber should read it: the site is right and the paperwork is wrong, so nothing on site
needs undoing. `needs_human` is true because changing project records needs a person's sign-off.
Amber forwards `human_question` with the draft RFI to the `project_engineer`, and calls
`resolve_finding` once the RFI is issued.

## Ask: talking to the site (`ask_site`)

`ask_site` is a conversational agent built on the tools above (design: [ASK_DESIGN.md](ASK_DESIGN.md)).
It reaches the graph only through this MCP server, so every conversation also shows the tools working for an agent.

1. A voice question is transcribed and a photo is read, with the same extraction prompts and cache as capture
   ingest. Both become Evidence (`ev_ask_…`, with seconds or a bbox).
2. References are resolved against the session memory and the planned graph: tags (also spoken "CH 4B"), rooms,
   "it", "the other one", "the second one", "this unit" + photo, "here" + `room_hint`, and times
   ("on Tuesday", "day 4", "5 Mar"). When a reference is ambiguous, Ask asks a clarifying question with the
   candidates instead of guessing.
3. Gemini function calling over this server's read tools, at most 6 calls. Without a key, when the quota is
   out, or when the model fails, a deterministic planner (intent keywords + ids) runs instead.
4. The answer is phrased only from the numbered facts the tools returned. A verifier then checks every tag,
   room id, number and date against the facts of this and earlier turns. Sentences it cannot support are
   removed, `grounded` becomes false and the answer is routed to a human.
5. A *telling* turn ("we just moved PDU-2B to Data Hall 101", photo + "this arrived damaged") returns
   `draft_capture` and asks for confirmation. Only "confirm" in the same session ingests it through `ingest_capture`.

Keep the `session_id` from `answer.session_id` for follow-ups. The same agent is served at
`POST /api/projects/{pid}/ask` (multipart: `text`, `audio`, `image`, `session_id`, `room_hint`, `role`), at
`POST /api/projects/{pid}/ask/stream` (SSE: `transcript`, `resolved`, `step`, `answer_delta`, `answer`), and on the
CLI as `uv run strata ask "…" [--image f] [--audio f] [--session id]` and `uv run strata chat`.

## REST twin

The web UI uses the same engine through REST on `:8000` (CONTRACT §9; OpenAPI at `/docs`),
including multipart capture upload, raw evidence with Range, drawing SVGs, and an SSE stream
(`/api/projects/{pid}/stream`). `POST /api/projects/{pid}/replay?pace_ms=400` replays captures one
at a time in the background, so the graph grows live on that stream.

Ticket twins: `GET /api/projects/{pid}/tickets` (`role`, `state`, `source`, `as_of`), `GET …/tickets/{tid}`,
`POST …/tickets/{tid}/{action}` (body `{by_role, note?, capture_id?, option_id?}`), `POST …/tickets/{tid}/proof`
(multipart `file`, `by_role`), `GET …/dependencies` (`tag`, `activity_id`, `days`, `role`, `as_of`),
`GET …/inbox` (`role`, `unread_only`) and `POST …/inbox/read` (`{role, ids?}`). Checklist and Crew twins:
`GET …/checklist` (`role`, `date`, `as_of`), `GET …/changes/{cid}/cascade`, `POST …/tickets/{tid}/cant_do` (note
required) and `GET …/crew` (`period`, `as_of`). Site Fly twins: `GET …/flights`, `GET …/flights/{id}/tags`
(`verdict`, `t_from`, `t_to`), `GET …/flights/{id}/video`, `POST …/flights` (multipart `file`; 200 at once from the
cache, else 202 and `flight_progress` events) and `POST …/flights/request` (`{by_role, area?, note?}`). The stream adds `ticket` and
`notification` events after every ticket write. With `STRATA_DEMO=1`: `POST …/demo/reset?until=<ISO>` (fresh DB,
plan, replay to `until`) and `POST …/demo/ingest/{name}` (a capture from `captures/demo/manifest.jsonl`).
