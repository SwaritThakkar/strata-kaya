# Strata finale pitch: prompt pack

This folder is a set of briefs for one capable model (you) to build Team Strata's 12-minute pitch to Kaya AI's leadership. Kaya's CEO, CTO and COO/President will be in the room. Team Strata is Swarit Thakkar and Stavya Bangalore from IIT Roorkee, competing in the Kaya AI Grand Challenge, Edition 2, Track 02.

You have read access to the team's GitHub repo (`SwaritThakkar/strata-kaya`). The repo holds the working product: the Python engine in `strata/` and the React web app in `web/`. Some team folders are not published, including `internal/`, `video/` and `web/screenshots/`. Everything you need from them is copied into these briefs.

## What you are making

1. **A 12-minute pitch deck with a word-for-word speaker script for two people.**
   - About 3 minutes on the problem: a story plus many use cases.
   - About 5 minutes on the solution, including a concept film.
   - About 2 minutes on the pain points it removes, the business case, and fit with Kaya.
   - About 1–2 minutes for the close and the ask.
2. **A 3:30–4:00 concept film** of the Strata app on an iPhone. It should look like a finished product demo, with voices, captions and music. It shows four features in this order:
   1. **Site Call**, the headline and newest idea. Two superintendents are on a call inside the app. An on-device listening agent notices that what they just agreed breaks the project plan. It warns both of them during the call, offers to add the project manager, and lets them resolve it on the call. It then updates the plan and tells the crew lead exactly what changed and what to do.
   2. **Ask**. Anyone, including a non-specialist, asks a plain question and gets an up-to-date answer with proof.
   3. **Site check**. People post photos. Strata reads them, classifies what's wrong, and notifies the right people end to end.
   4. **PM console**. The project manager's desktop view: tickets, notifications, checklists, who is doing what. These are the non-call features.

**This is a product vision piece, not a technical defence.** Do not explain models, graphs or code on screen. Show what using Strata feels like.

## Files in this pack (read in order)

| File | What it covers |
|---|---|
| `01_MASTER_BRIEF.md` | Goals, audience, the arc, hard rules. Read it fully before anything else. |
| `02_BRAND_BIBLE.md` | Colours, type, motion, tone of voice, the signature visual. Everything must match it. |
| `03_WORLD_AND_CAST.md` | The fictional project, equipment tags, rooms, people and names. Use these exact facts everywhere. |
| `04_PROBLEM_STORY.md` | The first 3 minutes: the story, 3–4 problems, use cases, sourced statistics. |
| `05_FILM_OVERVIEW.md` | The concept film: structure, timing, rules for every scene. |
| `06_SCENE_1_SITE_CALL.md` | Shot list, dialogue and UI states for the call scene (the hero). |
| `07_SCENE_2_ASK.md` | Shot list for Ask. |
| `08_SCENE_3_SITE_CHECK.md` | Shot list for photo discrepancies. |
| `09_SCENE_4_PM_CONSOLE.md` | Shot list for the console. |
| `10_IPHONE_SCREENS_BUILD.md` | How to build the phone screens and record them so they look real. |
| `11_VOICES_MUSIC_CAPTIONS.md` | Voice casting, call audio, music, mix levels, caption style. |
| `12_DECK_AND_SCRIPT.md` | Slide by slide for 12 minutes, with speaker lines and who says them. |
| `13_REVIEW_PASSES.md` | Self-review: CEO, CTO and COO lenses, honesty checks, polish checks. |
| `14_WHAT_TO_RETURN.md` | Exact deliverables, folder layout and naming, and what **not** to return. |

## How to work

- **Think first, then build.** Before making anything, write `pitch/PLAN.md`: your reading of the brief, the film timeline to the second, the deck outline, and any choices you made where the brief leaves room. The team reviews it quickly. If you can't wait for a reply, proceed with your plan.
- **Curate.** These briefs are detailed but not sacred, except where a line says **must** or **never**. If a better line, shot or slide order serves the goal, use it and note why in `PLAN.md`.
- **Research where it helps.** Check every statistic you put on a slide against its source and cite it in the speaker notes. `04_PROBLEM_STORY.md` lists checked starting points. Also study good product films and look at how they handle phone UI, pacing and captions, for example Apple keynote feature demos, Linear and Arc launch films, and YC Demo Day pitches. Note what you borrowed in `PLAN.md`.
- **Work in passes:**
  1. a rough animatic (still frames plus voice) to lock timing;
  2. a full build;
  3. the review passes in `13_REVIEW_PASSES.md`;
  4. a final polish.

  Don't polish frames that might be cut.
- **If you can run code** (Node, Python, ffmpeg, Playwright), render the finished MP4s and the deck yourself. If you can't, return complete source files plus one `BUILD.md` that the team can run with a single command. See `14_WHAT_TO_RETURN.md`.
