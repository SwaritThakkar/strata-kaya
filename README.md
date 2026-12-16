# Strata

Strata is Amber's memory of the job site. It joins what the records say (orders, drawings, submittals, schedule), what the site shows (photos, delivery slips, voice notes, video) and what people decided out loud, and it reports where they disagree. Every answer comes with a source, a confidence score, and a hand-off to a person when Strata is not sure.

Example: the drawings, the submittal and the schedule all put chiller CH-4B on level 4. A site-walk recording says it was moved to level 3. Strata reports that the chiller is in the right place on site, that a spoken decision moved it, and that the records are out of date. It points to the recording moment and the order line.

- **Event:** Kaya AI Grand Challenge, Edition 2
- **Track:** 02, Contextual Intelligence
- **Challenge chosen:** join what the site shows with what the systems know, covering "is this the right thing in the right place", "what was decided" and "where is it"
- **Division:** Students
- **Team Strata:** Stavya Bangalore (IIT Roorkee, MnC) and Swarit Thakkar (IIT Roorkee, DSAI)

## Live links

| | URL |
|---|---|
| Web app | https://strata-kaya.vercel.app |
| REST API | https://strata-api-b59e.onrender.com |
| MCP server (streamable HTTP) | https://strata-mcp.onrender.com/mcp |

The API and MCP services run on a free tier and sleep when idle. The first request after a pause takes about 30 to 60 seconds.

## What the brief requires, and where Strata meets it

| Rule from the brief | Where Strata meets it |
|---|---|
| Structured output (JSON) | Every tool, route and answer is one `Envelope` (`strata/schema.py`). MCP tools publish its JSON Schema as `outputSchema`. |
| Callable by another agent over MCP | `strata/mcp_server.py`: 16 tools and 4 resources, over stdio and streamable HTTP. See [docs/MCP.md](docs/MCP.md) and the live URL above. |
| Sources for every answer | Each finding carries evidence records: file, sha256, and a locator (pixel box, page, row, audio seconds, video timestamp). An audit in the eval checks that none is missing or broken. Ask answers are checked sentence by sentence against tool results. |
| Confidence score, hand-off when unsure | Every envelope has a confidence. Below the threshold, or when two readings fit, the status is `needs_human` with a question and a draft message for a named role. Nothing is sent automatically. |
| Never makes things up | Entities and tags only come from the planned records or from what a capture shows. Ask removes any claim it cannot trace to a tool result. Eval: 0 invented entities, 0 evidence violations, Ask grounding 1.000 on both projects. |
| README and simple setup | This file. `uv sync`, then `uv run strata serve`. |
| Models, cost and response time | See "Models, cost, latency" below. |
| Track 02: no tracking of real people | Voices are synthetic text-to-speech. People appear only as role ids ("electrician"). No faces, no real device or driver IDs, no location of individuals. |
| Track 02: show where every answer came from | Order line, PO, drawing, submittal row, photo, and the moment in a recording are all cited as evidence, and the web app opens each one. |
| Track 02: flag, don't guess | Unmatched or ambiguous items become `AMBIGUOUS_IDENTITY` or `needs_human`. A reference like "the air handler" that fits several units gets a "which one?" question. |

## Quick start

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22, and `ffmpeg` (only for video).

```bash
uv sync
uv run strata serve        # REST API on :8000, MCP on :8001/mcp
uv run pytest -q           # tests
```

Web app, in a second terminal:

```bash
cd web
npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

Without `GEMINI_API_KEY`, Strata runs from the committed model-read cache and a rule-based planner. The demo projects work this way. To read new photos and voice clips, put `GEMINI_API_KEY=...` in a root `.env` file (it is gitignored).

Evaluation, from cache, no model calls:

```bash
uv run python -m eval.run --project alpha --provider cache
```

## Connect Amber or Claude Desktop over MCP

Local (stdio). Add to the client's MCP config, with the absolute path to this folder:

```json
{
  "mcpServers": {
    "strata": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/this/repo", "run", "strata-mcp"],
      "env": { "STRATA_PROJECT": "alpha" }
    }
  }
}
```

Remote (streamable HTTP): `https://strata-mcp.onrender.com/mcp`, or `http://127.0.0.1:8001/mcp` after `uv run strata serve`.

| Tool | What it does |
|---|---|
| `ingest_capture` | Read a photo, nameplate, slip, voice note or meeting and add it to the graph |
| `ingest_site_walk` | Same for a site-walk video or audio, with decisions heard in the narration |
| `verify_location` | Compare a room's contents with what was planned and decided |
| `where_is` | Find an item by tag, serial, PO or description, with its history |
| `what_was_decided` | Decisions made out loud, by topic, room or time |
| `get_changes` | New findings since a cursor (a feed for Amber) |
| `site_snapshot` | The site as it was known at any past time |
| `explain_finding` | Full detail and evidence for one finding |
| `resolve_finding` | Record a person's answer on a hand-off |
| `graph_context` | Ranked facts about an item or room, for answering open questions |
| `resolve_reference` | Turn "the big Trane unit" into a real tag, or ask which one |
| `ask_site` | Conversational question, by text, voice or photo, with cited answer |
| `tickets` | The work list: a doer, a proof, a verifier who is never the doer, a need-by time |
| `dependencies` | Ordered steps for an item, what blocks them, the look-ahead risks |
| `inbox` | A role's in-app messages (nothing is sent outside the app) |
| `changes` | What waits on the project manager: approve or reject a change, or pick between conflicting decisions |

Arguments and return fields are in [docs/MCP.md](docs/MCP.md).

## Accuracy

Two synthetic projects, each with a hidden answer key the engine never reads. **Alpha** is a data center building (35 captures). The rules were tuned on it, so its scores are a tuning-set result. **Bravo** is a hospital central plant with different vendors and tag naming, built separately and held out. The "untuned" column was frozen before any fix. After that, five general fixes were made, each with its own synthetic test and no bravo-specific strings.

| Measure | Alpha (tuned) | Bravo untuned | Bravo after general fixes |
|---|---|---|---|
| Findings F1 (precision and recall of reported findings) | 1.000 | 0.667 | 0.947 |
| Items linked to the right record | 46/51 | 8/18 | 16/18 |
| Questions answered correctly (where is it, what was decided, state at a past time) | 15/18 | 6/8 | 6/8 |
| Evidence violations (missing or broken source) | 0 | 0 | 0 |
| Ask: picks the right item | 0.978 | 0.500 | 0.750 |
| Ask: every claim grounded | 1.000 | 1.000 | 1.000 |
| Ask: hands off when it should | 1.000 | 1.000 | 1.000 |

How to read this: the realistic first-contact number on data Strata has not seen is bravo untuned, 0.667. The 0.947 came after fixes made in response to bravo's errors, so it is partly fitted to bravo too. What carried over unchanged is the trust behavior: no invented items, no ungrounded claims, uncertain cases go to a person, and higher confidence was right more often. Full tables and error lists are in [eval/reports/SUMMARY.md](eval/reports/SUMMARY.md).

## Models, cost, latency

- **Gemini Flash-Lite** (3.1 generation) reads photos, slips and audio, plans Ask's tool calls and phrases answers. Ask uses it through the same MCP tools any other agent would call.
- **Cost:** about $0.0014 per Ask turn at paid list prices (95 live calls, $0.081 for the 58-item Alpha set). Reading a capture costs about $0.0025 (20 calls, $0.051 for the first Alpha batch). The free tier was used during development.
- **Latency:** a live Ask turn takes about 7 s median, 14 s at p95. A cached or repeated turn is about 30 ms. Replaying all 35 Alpha captures from cache takes about 1.3 s. Bravo's uncached run hit free-tier rate limits (11.6 s median, 91.6 s p95).
- **Offline fallback:** rapidocr and a local Whisper model read images and audio with no API. A deterministic rule planner answers Ask without a model. Answers stay grounded but read more bluntly.
- The model never makes the final call on a finding. Matching and the diff rules are deterministic code.

## Data

No confidential client data. Everything is public or synthetic.

- The projects (Alpha, Bravo): fictional owners, sites, PO numbers, tags, schedules and people. Equipment makes and models are real products, checked against manufacturer pages.
- Photos: real equipment photos from Wikimedia Commons under their own licences, with attributions listed per file.
- Voices: synthetic text-to-speech. Video and drawings are rendered by scripts in `scripts/data/`.
- Provenance, licences and how each asset was built: [data/projects/alpha/SOURCES.md](data/projects/alpha/SOURCES.md), [data/projects/bravo/SOURCES.md](data/projects/bravo/SOURCES.md) and `data/sources/`.

## Repo layout

```
strata/          engine: schema, ingest, extract (model reads), resolve, diff rules, graph store
strata/mcp_server.py   the 16 MCP tools
strata/api.py    REST + SSE API for the web app
strata/ask.py    conversational Ask with the grounding check
web/             React web app (Vercel)
data/projects/   alpha and bravo: planned records, captures, hidden answer keys
data/sources/    public photo sources
eval/            evaluation runners and reports
tests/           pytest suite
scripts/data/    scripts that build the synthetic projects
docs/            MCP reference, deploy guide, design notes
```

## Known limits

- Recall depends on how well the model reads a photo or slip. Bravo lost a tag when a spelled-out tag was garbled in transcription.
- Recordings do not say who is speaking, so Strata leaves a decision's speaker role empty instead of guessing. Questions that ask for a role fail.
- On bravo, 16 of 18 links and 6 of 8 queries are right. Two Ask items are still wrong.
- Ask hands off more than needed on some questions (abstention precision 0.4 to 0.5). This is the cautious side of the trade.
- The demo data is small and synthetic. Real sites will need more tuning.
- The hosted services use a free tier: slow cold starts, a small model quota, and storage that resets on redeploy.

## License

MIT. See [LICENSE](LICENSE).
