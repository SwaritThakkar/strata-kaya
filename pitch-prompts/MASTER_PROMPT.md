You're helping Team Strata (Swarit Thakkar and Stavya Bangalore, IIT Roorkee) win the Kaya AI Grand Challenge finale. We have 12 minutes in front of Kaya AI's leadership: the CEO, the CTO and the President/COO. You have access to our GitHub repo: https://github.com/SwaritThakkar/strata-kaya

THE TASK
Make two things. You are not building the app or any backend.
1. A 12-minute pitch deck (.pptx and .pdf), plus a word-for-word script for two speakers.
2. A 3:30–4:00 concept film of our app, Strata, running on an iPhone. It should look like a finished product demo, with natural voices, burned-in captions and quiet music.

WHAT STRATA IS
The memory of a construction site. It hears the decisions people make, reads the photos and paperwork the site already produces, notices when any of it disagrees with the plan, and gets the right person to fix it, with proof. Closing line (keep it): "The site moved on. Now the records can too."

THE FILM SHOWS FOUR FEATURES, IN THIS ORDER
1. Site Call (the hero, about 110 s; our newest idea and the product vision).
   - Two superintendents are on a call inside the app. They agree to set chiller CH-4B on level 3 instead of level 4.
   - An on-device listening agent hears the decision. It catches that the decision breaks the plan: the slab rating, the pipe risers and the crane booking.
   - It warns both of them during the call and offers to add the PM.
   - The PM joins and resolves it: keep CH-4B on level 4 and move the crane pick.
   - The PM confirms. The plan updates, and the rigging foreman gets an in-app task card saying exactly what changed and what to do.
2. Ask. A non-specialist (the owner's facilities manager) asks in plain words and gets today's answer, with proof one tap away.
3. Site check. A crew member posts a photo. Strata reads the tag and the room sign, catches that cooling unit CRAH-101-03 is in Data Hall 102 instead of 101, then opens a ticket, puts holds on the people who would build on it, and notifies everyone involved.
4. PM console. The desktop view of tickets, change checklists, who acknowledged, two-person sign-off, crew and notifications.

THE DETAILED BRIEFS ARE IN THE REPO. READ ALL OF THEM FIRST.
https://github.com/SwaritThakkar/strata-kaya/tree/main/pitch-prompts
Read 00_READ_ME_FIRST.md, then files 01 to 14 in order. They contain:
- the audience and the 12-minute arc;
- the brand (exact colours, fonts and motion);
- the fictional project's facts, cast and dates;
- the problem story with checked statistics;
- a shot-by-shot plan and dialogue for each scene;
- how to build realistic phone screens;
- voice casting (our existing narrator voice), music, mix and captions;
- the slide-by-slide deck plan;
- eight review passes;
- the exact deliverables.

Lines marked "must" or "never" are hard rules. Everything else is guidance you are free to improve.

Also study the real product before designing anything, so the film and deck look like the same company made them:
- web/src/design/tokens.css and DIRECTION.md (the brand)
- web/src/ask/ (Ask)
- web/src/app/ (PM console)
- data/projects/alpha/truth/scenarios.md (the project story)

HARD RULES (summary; the briefs have the full list)
- Match our brand exactly: dark theme, IBM Plex Sans and Mono only, neutral chrome. Colour only carries meaning: steel = planned, amber = a decision someone said out loud, red = conflict (under 2% of any frame), green = verified. No gradients, glows, emoji or "AI sparkle".
- Use the exact tags, rooms, names and dates in 03_WORLD_AND_CAST.md everywhere.
- Never show model names, code, JSON or graph diagrams in the film or the main deck. This is about what using Strata feels like, not how it works.
- The agent flags and proposes; people decide; a human always confirms plan changes and safety gates.
- Notifications are in-app only. Never SMS or email.
- Be honest in the deck. Ask, site check and the console run in our product today. Site Call is the next step. The film can look finished, but one spoken line and one slide say so.
- Never invent customers, quotes, results or statistics. Cite every number in the speaker notes. Only use our own numbers listed in 01_MASTER_BRIEF.md.
- No real brand logos except a neutral Kaya mention. No real faces, no cloned voices, no unlicensed music or images.
- No AI or tool attribution anywhere: files, credits, video or PPTX metadata, commit messages. Credits read "Team Strata, IIT Roorkee".
- Don't modify anything outside a new pitch/ folder. Work on a branch called pitch-finale. Never push to main.

HOW TO WORK
1. Think and research first. Verify statistics. Study how great product launch films and YC demo-day pitches handle phone UI, pacing and captions.
2. Write pitch/PLAN.md: the film timeline to the second, the deck outline and the choices you made.
3. Build in passes: an animatic to lock timing, then the full build, then every review pass in 13_REVIEW_PASSES.md, then polish. Deliver one excellent cut, not alternatives.
4. If you can run code (Node, Python, ffmpeg), render the final MP4s and the deck yourself. If you can't, return complete source files plus a one-command build (bash pitch/build.sh) we can run on a Mac.

RETURN (full list in 14_WHAT_TO_RETURN.md)
- pitch/deck/: Strata_finale_pitch.pptx, Strata_finale_pitch.pdf, and PNGs of every slide.
- pitch/out/film/: Strata_concept_film.mp4 (with captions), a no-captions version, the .srt file, each scene as its own MP4, and 8–12 key stills.
- pitch/SCRIPT.md: word for word, with S/B speaker marks, [click] markers, timings, and fallbacks for running long and for the video failing.
- pitch/PLAN.md, REVIEW.md, CREDITS.md (licences for every asset) and BUILD.md.

In your final message, report:
- what you made;
- the measured film and script lengths;
- anything you changed from the briefs, and why;
- anything you couldn't do, stated plainly;
- the three riskiest moments of the live pitch, with a fallback for each.

Take your time. Quality matters more than speed. The bar is a pitch a construction executive would believe and a CTO couldn't poke holes in.
