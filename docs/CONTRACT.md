# Strata: build contract

This is the single source of truth for everyone building Strata, people and agents. Read it fully before writing code. Types live in [`strata/schema.py`](../strata/schema.py). If you need to change that file, say so in your final report instead of editing it.

## 1. What Strata is

**Strata is Amber's living memory of the physical job site.** It's a bi-temporal, spatial, multimodal knowledge graph with two layers:
- the **planned** layer: what the systems say (POs, submittals, drawings, schedule)
- the **observed** layer: what the site shows (photos, nameplates, packing slips, voice notes, site-walk video)

A third layer holds **decisions** people made out loud. Strata links the layers by entity resolution and turns their *disagreements* into findings. Every finding is cited to a pixel box, an audio second, a CSV row or a drawing element.

Kaya AI Grand Challenge, Edition 2, **Track 02: Contextual Intelligence**, Students division.

### How it differs from "snap a photo → ask → get an answer"

Strata is **ambient and push-based**, not query-based. Captures stream in: site walks, gate deliveries, voice notes. The graph updates continuously, and Amber subscribes to the change feed (`get_changes`) instead of asking one question at a time. Questions are spatial and temporal: *what is in this room, where has this been, what was decided, what did the site look like on day 3*.

The killer case: a stateless checker flags an item as "wrong location" when a **spoken decision** moved it. Strata knows the decision, says the item is right on site, and raises `DECISION_NOT_IN_SYSTEM`, because the drawing, submittal and schedule are now stale and an RFI/change order must be drafted.

## 2. Competition rules every part must respect

These are mandatory and judged in both rounds:
- **Structured JSON output.** Every tool returns `Envelope`.
- **Callable as an MCP server.**
- **Cite sources for every answer.** Every `Finding` and `Claim` references `Evidence` ids, and every evidence id resolves to a real file plus a locator.
- **Confidence score on every answer.** Below threshold → `needs_human=true` with a concrete `human_question`. Never guess.
- **Never invent** vendors, products, model numbers, tags or sources. The engine only emits entity ids that exist in the graph. Extraction text that doesn't resolve → `UNMATCHED_ITEM`, never a fabricated match.
- **No built-in answers.** Nothing in `strata/` may hard-code scenario outcomes, tags or filenames of the demo data. Judges will run their own inputs. The engine must never read `truth/`.
- **Track 2 privacy.** No tracking or recording of real people. Voices are synthetic (macOS `say`), people appear only as synthetic role ids, and photos must not show identifiable faces.
- README, simple setup, and the models used with cost and latency per run (reported in `Telemetry`).
- Round 1 weights: **Accuracy 40%, Customer value 30%, Trustworthiness 20%, Build quality 10%.**

## 3. Repo layout and ownership

| Path | Owner | Contents |
|---|---|---|
| `strata/schema.py` | integrator | shared types (do not edit) |
| `strata/graph/`, `strata/extract/`, `strata/resolve/`, `strata/diff/`, `strata/service.py`, `strata/ingest/`, `eval/` | engine agent | the brain |
| `strata/mcp_server.py`, `strata/api.py`, `strata/cli.py` | interface agent | MCP, REST, CLI |
| `data/`, `scripts/data/` | data agent | project bundles, media, answer keys, generator |
| `web/` | UI agent | the app |
| `docs/`, `README.md`, deck, video script | integrator / docs agent | |

Python 3.12, managed with **uv** (`pyproject.toml` at the root). Node 22 for `web/`. ffmpeg is installed. No Homebrew, no Docker.

**Nobody runs `git commit` / `git push` except the integrator.** Never add any AI tool as an author, co-author or contributor anywhere (commits, READMEs, code comments, package metadata).

## 4. Project bundle format (`data/projects/<project_id>/`)

```
project.json                 id, name, site_address (fictional), timezone, sim_start, sim_end, levels[{id,name,drawing}]
planned/
  rooms.csv                  room_id, level_id, name, kind(room|yard|laydown|warehouse|gate), drawing_sheet, svg_element_id, x, y
  equipment.csv              tag, type, manufacturer, model, attributes_json, room_id, submittal_id, po_number, po_line, activity_id
  po_lines.csv               po_number, line, vendor, description, manufacturer, model, qty, uom, tags (semicolon list), required_on_site, status
  submittals.csv             submittal_id, tag, rev, status(approved|approved_as_noted|revise_resubmit|pending), date, attributes_json
  schedule.csv               activity_id, name, room_id, start, finish, predecessors (semicolon), status(not_started|in_progress|complete)
  deliveries.csv             delivery_id, po_number, expected_date, gate, status(expected|received|partial)
  drawings/<sheet>.svg       floor plans; each room is an element with id = svg_element_id and data-room=<room_id>; equipment symbols have data-tag=<tag>
captures/
  manifest.jsonl             one line per capture, in sim-time order:
                             {capture_id, sim_time (ISO, project tz), kind (CaptureKind), file, device_id (synthetic),
                              location_hint (room_id | null), hint_source ("qr_door_tag"|"ble_beacon"|"user"|null), note (free text | null)}
  <files>                    .jpg/.png, .wav/.m4a, .mp4, .pdf
truth/                       ANSWER KEYS. Read ONLY by eval/. Never by strata/.
  expected_findings.jsonl    {capture_id, code, subject_tag | null, location_room_id | null, notes}
  expected_links.jsonl       {capture_id, mention, entity_tag | null}   (null = should be UNMATCHED)
  expected_queries.jsonl     {query_tool, args, expected}               (where_is / what_was_decided / as_of checks)
SOURCES.md                   provenance and license of every real-world asset, and how synthetic data was built
```

`location_hint` mimics door-tag QR codes / BLE beacons that many sites use. It can be missing or wrong. The engine must also use signage, narration and drawing references, and report location confidence.

## 5. Engine: service facade (`strata/service.py`)

The interface agent codes against exactly this. Every method returns `Envelope`.

```python
class Strata:
    def __init__(self, project_dir: str | Path, db_path: str | Path | None = None, provider: str = "auto"): ...
    def load_planned(self) -> Envelope                        # idempotent; builds planned layer from planned/
    def ingest_capture(self, file: str, kind: CaptureKind | None = None, sim_time: datetime | None = None,
                       device_id: str | None = None, location_hint: str | None = None, note: str | None = None) -> Envelope
    def ingest_site_walk(self, video_or_audio: str, started_at: datetime, device_id: str | None = None) -> Envelope
    def replay(self, until: datetime | None = None) -> Envelope           # ingest manifest captures in order up to `until`
    def verify_location(self, room_id: str, as_of: datetime | None = None) -> Envelope
    def where_is(self, query: str, as_of: datetime | None = None) -> Envelope   # tag, serial, or description
    def what_was_decided(self, topic: str | None = None, room_id: str | None = None,
                         since: datetime | None = None, until: datetime | None = None) -> Envelope
    def get_changes(self, cursor: str | None = None, limit: int = 50) -> Envelope
    def site_snapshot(self, as_of: datetime, room_id: str | None = None, layer: Layer | None = None) -> Envelope
    def explain_finding(self, finding_id: str) -> Envelope
    def resolve_finding(self, finding_id: str, resolution: str, by_role: str) -> Envelope   # idempotent
    def timeline(self) -> list[dict]   # every graph change with sim time, for the UI time slider
    def evidence_file(self, evidence_id: str) -> Path
```

Sim time: the "now" of the project is the latest ingested capture's `sim_time`. All `as_of` queries are bi-temporal: valid at time t *and* recorded by time t.

## 6. Extraction (multimodal)

- Provider: **Gemini** through the `google-genai` SDK, with model ids from the env vars `STRATA_VISION_MODEL` / `STRATA_AUDIO_MODEL`. Check the current model names in Google's docs. Default to a Flash-Lite class model, since free-tier quotas are tiny.
- Gemini returns JSON through `response_schema`. Each extracted field carries its own locator (normalized bbox for images/frames, `t_start`/`t_end` for audio) and a confidence.
- **Cache** every model call in `.cache/extract/<sha256(file)+prompt_version>.json`. Provider `auto` = cache first, then Gemini if `GEMINI_API_KEY` is set, otherwise the local fallback. The cache is committed for the demo bundle so judges can run with no key, and new files need a key or the fallback. The cache holds extractions (what the model read), never findings or answers.
- Local fallback, best effort: `rapidocr-onnxruntime` for text in images, and `mlx-whisper` for audio if it installs cleanly on Apple Silicon. It must work fully offline. This is also the "private deployment" story.
- Video / site walk: ffmpeg → keyframes (scene change, or 1 fps capped at 20) plus the audio track. Each frame is a sub-capture with `frame_ts`. Narration segments are aligned to frames by timestamp, so "this one goes to 401" links to the frame on screen.
- Audio and meetings: transcript segments with timestamps → `Decision` candidates (who = role id, what, entity mentions, location mentions, temporal words like "instead", "move", "hold", "cancel").

## 7. Resolution and diff (deterministic, testable)

- Entity resolution scores mentions against planned entities on tag (exact or OCR-confusable: 0/O, 1/I, 8/B, 5/S), serial, manufacturer+model, attributes (kVA, tonnage, voltage), and location prior. rapidfuzz is fine. Output a ranked `Candidate` list with `reasons`.
  - top score ≥ 0.85 and margin ≥ 0.15 → link
  - two or more candidates above 0.6 within the margin → `AMBIGUOUS_IDENTITY`
  - nothing ≥ 0.6 → `UNMATCHED_ITEM`
  - All thresholds go in one config file.
- Diff rules emit `Finding`s, one rule per `FindingCode`, each a small pure function over the graph as of t. Decisions *supersede* planned edges via bi-temporal invalidation; they don't delete them.
- Finding ids are stable (hash of code + subject + key evidence), so replays are idempotent and `get_changes` never shows a duplicate.

## 8. MCP server (`strata/mcp_server.py`)

Use the official `mcp` Python SDK (FastMCP), stdio plus streamable HTTP. Tools return `Envelope` as **structured content with an output schema**, plus a short text summary.

Tools:
- `ingest_capture`, `ingest_site_walk`
- `verify_location`, `where_is`, `what_was_decided`
- `get_changes`, `site_snapshot`
- `explain_finding`, `resolve_finding`

Resources:
- `strata://projects`
- `strata://project/{id}/graph`
- `strata://finding/{id}`
- `strata://evidence/{id}`

Every tool docstring says what it takes, what it returns, and when to use it, written for another agent (Amber) to read.

## 9. REST API (`strata/api.py`, FastAPI, port 8000)

```
GET  /api/projects
POST /api/projects/{pid}/load
POST /api/projects/{pid}/replay?until=ISO
POST /api/projects/{pid}/captures          (multipart upload: file + kind + sim_time + location_hint)
GET  /api/projects/{pid}/snapshot?as_of=ISO&room_id=&layer=
GET  /api/projects/{pid}/timeline
GET  /api/projects/{pid}/changes?cursor=
GET  /api/projects/{pid}/rooms/{room_id}/verify?as_of=
GET  /api/projects/{pid}/where?q=&as_of=
GET  /api/projects/{pid}/decisions?topic=&room_id=
GET  /api/projects/{pid}/findings/{fid}
POST /api/projects/{pid}/findings/{fid}/resolve
GET  /api/projects/{pid}/evidence/{eid}          (JSON Evidence)
GET  /api/projects/{pid}/evidence/{eid}/file     (raw media, with Range support for audio/video)
GET  /api/projects/{pid}/drawings/{sheet}.svg
GET  /api/projects/{pid}/stream                  (SSE: findings and graph deltas as they happen during replay)
```

CORS is open for localhost:5173. Every JSON response except raw files is an `Envelope`.

## 10. UI (`web/`): see the UI brief in the agent prompt

## 11. Evaluation (`eval/`)

`uv run python -m eval.run --project data/projects/<id>` does the following:
1. Fresh DB, replay all captures.
2. Compare findings with `truth/expected_findings.jsonl`: precision, recall and F1 per code.
3. Compare entity links with `truth/expected_links.jsonl`.
4. Check `expected_queries.jsonl`.
5. **Hallucination audit:** every entity id in every output exists in the graph, and every evidence id resolves to a file with a valid locator. This must be 0 violations.
6. Write `eval/reports/<id>.md` and `.json` with cost and latency.

There are two projects:
- **alpha**, the demo
- **bravo**, held out with different equipment, rooms and wording. Tune on alpha only and report bravo honestly.
