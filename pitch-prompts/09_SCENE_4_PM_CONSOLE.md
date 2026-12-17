# 09: Scene 4, PM console (~30 s)

## The idea

Close on the project manager's desk. Everything from scenes 1–3 has already landed in one calm place. These are the **non-call features**: tickets, notifications, change checklists, who acknowledged, who's late, and two-person sign-off.

The real console is `/app` in the repo (`web/src/app/`). Its tabs are **Today, Decide, Records, Checklist, Crew, Steps and Site Fly**. Recreate its look faithfully, as a polished, slightly "future" version, at a laptop size of 1440×900 inside a minimal browser frame. Don't invent a different design language. Read the real components and match their layout, density and copy.

## Beats (fast; this is a tour, not a lesson)

### 4.1: Today (0:00–0:08)
- Dana's console, **Monday 8 March, 2:00 pm** (after the CRAH photo). The **Today** list is ranked:
  1. "Needs a decision" (one item)
  2. "On you" (two)
  3. "What's wrong" (three)
- The CH-4B change from the call sits at the top, already done: "Plan change confirmed on call · Thu 4:12 pm" with an amber dot.
- **Narrator:** "And for the project manager, everything in one place."

### 4.2: Checklist, the change cascade (0:08–0:16)
- Open "Checklist" on the CH-4B change. Everyone it affects is listed with a status: structural **done, Fri 3:40 pm**, rigging (Luis) **done, CH-4B set on L4, photo verified**, controls **acknowledged**, commissioning **can't yet, reason "waiting on CRAH-101-03 move"**.
- A roll-up line: "4 people · 2 done · 1 acknowledged · 1 blocked · 0 late".

### 4.3: Tickets and the step ribbon (0:16–0:23)
- The T-0412 ticket for CRAH-101-03: doer, accountable, need-by, proof, and a **step ribbon** showing the chain of work it unblocks (move, then verify, then connect, then commission).
- Show the two-person rule as text: "Done by rigging · Verified by superintendent".

### 4.4: Crew and notifications (0:23–0:30)
- A glimpse of the Crew tab: points from real events only (on time, first-pass proof). Keep it humble, with no leaderboard hype.
- The notification bell opens a short list: "Luis acknowledged the CH-4B change", "CRAH-101-03 verified, holds lifted", "TX-2 energising is waiting for a human sign-off".
- **Narrator (land):** "Who decided, who's fixing it, and who checked it."

## Close card (after the scene, 10 s)

A dark `--bg` card with the wordmark "Strata", then the line "The site moved on. Now the records can too.", then a small "Team Strata · IIT Roorkee" in `--ink-3`. Fade out over 1 s. No URL unless the team provides one.

## Rules

- Don't show raw graphs, code or JSON.
- Keep red under 2% of the frame. The console is calm.
- Optional, if it fits in a 2-second beat: one tiny "Amber" moment in the notification list, "Amber asked Strata: what's blocking UPS-2B?", showing that Kaya's agent uses the same tools. Keep it subtle. The deck covers the Kaya fit in more depth.
