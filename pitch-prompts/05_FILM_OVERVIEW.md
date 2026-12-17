# 05: The concept film, overview

## Format

- **Length: 3:30–4:00.** Aim for 3:45. 1920×1080, 30 fps, H.264, AAC stereo at 48 kHz.
- Also export a **vertical 1080×1920 cut** of scene 1 only, for social use. This one is optional; do it last.
- **Phone-first.** Scenes 1–3 are iPhone screens. Each sits in a clean, generic modern phone outline: thin dark bezel, rounded corners and a small pill-shaped camera cutout. Do not copy Apple's product renders or use Apple marks. The phone is centred or offset on a dark `--bg-deep` stage.
- Scene 4 is a laptop-sized browser view of the console, shown flat with a subtle window frame.
- **Two phones on screen at once** during the call (Marcus and Priya). This is the key visual: the same warning lands on both phones at the same moment. When Dana joins, a third phone slides in, or the layout switches to one phone showing three tiles.
- No live-action footage and no faces. Optionally, add brief texture between scenes: a slow pan over a line-drawn floor plan in the brand's drafting style. Keep it under 2 seconds each.

## Structure and timing (target)

| # | Scene | Time | Duration | One idea the viewer must leave with |
|---|---|---|---|---|
| 0 | Title | 0:00–0:05 | 5 s | "Strata: the memory of the job site." |
| 1 | **Site Call** | 0:05–1:55 | ~110 s | The agent hears a decision on a live call, catches that it breaks the plan, warns both people, pulls in the PM, fixes the plan and briefs the crew. |
| 2 | **Ask** | 1:55–2:35 | ~40 s | Anyone can ask in plain words and get today's answer, with proof. |
| 3 | **Site check** | 2:35–3:20 | ~45 s | A photo is read on its own; the wrong room is caught, and the right people get a ticket and a hold. |
| 4 | **PM console** | 3:20–3:50 | ~30 s | One place for the PM: decisions, tickets, who acknowledged, who's late, two-person sign-off. |
| 5 | Close | 3:50–4:00 | 10 s | "The site moved on. Now the records can too." |

Scene 1 must be the longest and most polished. If time is tight, shorten scenes 2–4 and never scene 1.

## Rules for every scene

1. **Every UI state is a real-looking app screen**, not a slide with phone clip art. Build actual HTML/React screens (see `10_IPHONE_SCREENS_BUILD.md`) and animate the real UI: taps, slides, typing, waveforms.
2. **Show the tap.** A soft circular touch indicator (white at 25%, 44 px) appears wherever a finger would tap. It is the only "fake" element.
3. **Captions on everything spoken**, both dialogue and narration. Speaker names appear in the caption ("Marcus:"), in `--ink-3`.
4. **The narrator speaks sparingly**: a line to open each scene and a line to land it. The characters and the UI carry the rest.
5. **Use the colours for meaning:**
   - amber whenever Strata heard a decision;
   - red only on the conflict;
   - green on "Verified" and "Plan updated".
6. **Pace:** hold every important screen for at least 2.5 s after its last change, so people can read it on a projector. Use one camera move per beat, either a slow push-in (scale 1.00 to 1.04) or a gentle pan, with the brand easing.
7. **Never** show model names, "AI", sparkles, code, JSON or a graph diagram. Strata is simply a calm colleague that notices things.
8. Every screen uses the exact facts in `03_WORLD_AND_CAST.md`.

## Narration (draft; refine it, keep it short)

- Title: "This is Strata. The memory of the job site."
- Scene 1 open: "Most site decisions are made on a call. Strata can be on that call."
- Scene 1 land: "The decision was caught before the crane ever moved. The plan is updated, and the crew knows exactly what to do."
- Scene 2 open: "Anyone on the project can just ask."
- Scene 2 land: "A plain answer, from today's records, with the proof one tap away."
- Scene 3 open: "Every photo from the site is checked against the plan."
- Scene 3 land: "Caught before anything was connected. The right people already know."
- Scene 4 open: "And for the project manager, everything in one place."
- Scene 4 land: "Who decided, who's fixing it, and who checked it."
- Close: "Strata. The site moved on. Now the records can too."

## Sound design (see `11_VOICES_MUSIC_CAPTIONS.md` for detail)

- Quiet, warm ambient music under everything, ducked under every voice.
- Call audio is lightly band-limited, to sound like a phone call but stay clear.
- UI sounds are minimal: a soft tick on taps, a gentle two-note chime when Strata raises something on the call, and a lower single note for "Plan updated". No alarms.
