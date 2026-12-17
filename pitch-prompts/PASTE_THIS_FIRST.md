# Paste this into the chat

---

You're helping Team Strata (Swarit Thakkar and Stavya Bangalore, IIT Roorkee) prepare a 12-minute finale pitch for Kaya AI's leadership: the CEO, the CTO and the President/COO. You have access to our GitHub repo, `SwaritThakkar/strata-kaya`.

Your job is to make **two things**:
1. **A 12-minute pitch deck with a word-for-word, two-speaker script.**
2. **A 3:30–4:00 concept film** of our app, Strata, on an iPhone. It should look like a finished product demo, with natural voices, captions and music.

**You are not building the app or any backend.** This is a demo film and deck only. Most of the product already exists in the repo. The film shows it as a finished product, including one new feature that we're presenting as our vision: **Site Call**, where an on-device listening agent hears a decision on a call, catches that it breaks the plan, warns everyone during the call, pulls in the PM, updates the plan and briefs the crew.

All instructions are in the `pitch-prompts/` folder, which is attached or in the repo. Please:
1. Read `00_READ_ME_FIRST.md`, then every file in order, `01` to `14`. They're detailed on purpose. Treat lines marked **must** or **never** as hard rules; everything else is guidance you can improve on.
2. Study the real product in the repo before designing anything:
   - `web/src/design/tokens.css` and `DIRECTION.md` (the brand)
   - `web/src/ask/` (Ask)
   - `web/src/app/` (PM console)
   - `data/projects/alpha/truth/scenarios.md` (the project story)

   The film and deck must look like the same company made them.
3. Research where it helps:
   - verify every statistic you use and cite it in the speaker notes;
   - look at how great product launch films and YC demo-day pitches handle phone UI, pacing and captions.
4. Write `pitch/PLAN.md` first: the film timeline to the second, the deck outline, and your choices. Then build in passes: an animatic, the full build, all review passes in `13_REVIEW_PASSES.md`, then polish.
5. Return exactly what `14_WHAT_TO_RETURN.md` lists, in a `pitch/` folder on a branch called `pitch-finale`. Don't touch anything outside `pitch/`. Don't add any AI or tool attribution anywhere, including commit messages, credits or file metadata.

Take your time to think and curate. Quality matters more than speed. The bar is a pitch that a construction executive would believe and a CTO couldn't poke holes in. When you finish, report what you made, the measured lengths, anything you couldn't do, and the three riskiest live moments with a fallback for each.
