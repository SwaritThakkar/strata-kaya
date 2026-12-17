# 12: Deck and speaker script (12 minutes, two speakers)

## Format

- **The main deliverable is a 16:9 deck** in the brand: a dark theme, IBM Plex Sans and Mono, hairlines, lots of empty space.
- Deliver it **both** as `.pptx` (so the team can edit it on site), with the fonts embedded or on a fallback list, **and** as a PDF. Also provide a self-contained HTML version if your toolchain makes that easy.
- The concept film is embedded on its own slide, which also holds a fallback still and a clear note in the speaker notes: "If the video fails, play `pitch/out/film/Strata_concept_film.mp4` from the desktop."
- **No paragraph slides.** At most ~12 words of on-screen text per slide, except the "real vs vision" slide. Numbers go in large Plex Mono.

## Speakers

- **Swarit Thakkar (S):** story, problems, the film intro and the close. Stage presence.
- **Stavya Bangalore (B):** "what it removes", the Kaya fit, proof and the honesty line. The CTO-friendly voice.
- Swap freely if a better split serves the room. Mark every line in the script with **S** or **B**.

## Slide plan (refine it; keep the times)

| # | Time | Slide | On screen | Speaker notes / lines (draft) |
|---|---|---|---|---|
| 1 | 0:00–0:30 | Cold open | Floor-plan linework. L4 planned ring, L3 observed mark, red displacement leader building in step with the story. | **S** tells the Thursday call story (see `04_PROBLEM_STORY.md`). No logo yet. |
| 2 | 0:30–1:10 | Problem 1 | "Decisions made on calls never reach the plan." Plus 3 one-line use cases. | **S** gives use cases from real site life. |
| 3 | 1:10–1:45 | Problem 2 | "Nobody can get a straight answer." | **S**: the owner's rep asking about Friday commissioning. |
| 4 | 1:45–2:25 | Problem 3 | "What's on site quietly disagrees with the records." Big number: **48%** of US rework from poor data and miscommunication (FMI/PlanGrid 2018). | **S**: wrong hall, short shipment, wrong nameplate. Cite the source in the notes. |
| 5 | 2:25–3:00 | Problem 4 | "The PM is the human router." Big number: **$177.5B** US labour cost on non-optimal work in 2018 (FMI/PlanGrid 2018). | **S**: who fixes it, by when, who checked. |
| 6 | 3:00–3:20 | The turn | "What if the site remembered?" Then the wordmark fades in. | **S**: one sentence on what Strata is. |
| 7 | 3:20–7:20 | Concept film | Full-bleed video. | **S** introduces it in one line: "Here's Strata as we're building it. Watch the call." Then both stay silent. |
| 8 | 7:20–8:20 | What it removes | 4 rows: pain → Strata → who it helps. (Call decisions → listening agent → supers + PM; no straight answers → Ask → owners, anyone; quiet mismatches → site check → crews, QA; PM as router → console → PM.) | **B** speaks in outcomes, not features. |
| 9 | 8:20–9:20 | Real today vs next | Two columns. **Runs today:** Ask, site check (photos, slips, drone video), tickets, holds, two-person sign-off, checklist, crew, PM console, 20 MCP tools. **Next:** live Site Call with the on-phone listening agent (today it already handles recorded meetings and voice notes, including catching contradicting decisions). | **B**: "Three of the four things you just saw run today. The call is the next step, and its hard parts (hearing decisions, catching conflicts, updating the plan) already work on recordings." |
| 10 | 9:20–10:30 | Fit with Kaya | Simple linework diagram: owner/supplier → **Amber** (procurement, delivery, gate) → site gate → **Strata** (right room, installed right, everyone told) → commissioning. One line: "Amber gets it to the gate. Strata gets it right after the gate." | **B**: Amber can call Strata's 20 MCP tools with the same rules as people. Safety gates stay human. |
| 11 | 10:30–11:15 | Proof | Large mono numbers: **0.67 → 0.95** (F1 on a project it had never seen, after general fixes), **0 made-up facts**, **every answer cites its proof**. | **B**: be honest. The project is fictional but built from real equipment, and the bad number is shown too. |
| 12 | 11:15–12:00 | Close and ask | "Strata. The site moved on. Now the records can too." Plus "Team Strata · IIT Roorkee" and a QR code to the repo or site if the team supplies one. | **S**: the ask. Pilot Strata on one Kaya data-centre project's site side, and build the Site Call with Kaya. End on the tagline. |
| A1–A4 | appendix | For Q&A only | (A1) How it works in one picture: models read, rules decide. (A2) Evaluation detail. (A3) Privacy: on-device listening, only decisions saved, opt-in per call. (A4) Roadmap. | Not presented unless asked. |

Pull every number and claim on slides 9–11 from `01_MASTER_BRIEF.md`. Don't add new ones.

## The script document

Write `pitch/SCRIPT.md`:
- **word for word**, with S/B marks;
- a running time stamp per line;
- **[click]** markers;
- target pace of ~140 words per minute;
- a total of about 1,350 spoken words outside the film.

Also:
- A **"lines to memorise"** box: the cold open, the turn, the film intro and the close.
- A **"if you're running long"** list: which lines to drop first.
- A **"if the video fails"** fallback: a 60-second spoken walkthrough using 4 stills from the film.

## Speaking style

- Talk like a builder, not a deck: "a cooling unit in the wrong hall", not "spatial non-conformance".
- One idea per breath.
- Say "we" for the team and "Strata" for the product. Never "our AI".
