# 13: Review passes (do all of them before returning)

Write the result of each pass in `pitch/REVIEW.md`: what you checked, what you changed, and anything left open.

## Pass 1: the sound-off test
- Watch the film muted. Is each scene's single idea clear from the screens and captions alone? Fix anything that isn't.

## Pass 2: the CEO lens (Ojonimi Bako: 50+ construction projects)
- Would a real superintendent talk like this? Cut anything a builder would roll their eyes at.
- Is the chiller story believable (dunnage, RFI, crane pick, slab rating)? Is the resolution what a real PM would do?
- Is the problem told in money, schedule and rework terms?

## Pass 3: the CTO lens (Mukesh Jain: Amazon Rufus, knowledge graphs at 10B+ entities)
- Every claim on a slide can be defended. Nothing in the deck says the Site Call exists today.
- Nothing claims accuracy beyond the numbers in `01_MASTER_BRIEF.md`.
- The agent never decides on its own. A human confirms every plan change and every safety gate.
- Privacy is addressed in one honest line: on-device, only decisions saved.

## Pass 4: the COO/President lens (Nick Selz: adoption and scale)
- Is it obvious who uses each feature and why they'd open the app tomorrow?
- Is the Kaya fit crisp: Amber off-site, Strata on-site, the same tools?
- Does the close end with a clear ask?

## Pass 5: consistency
- Every tag, room, date, time and name matches `03_WORLD_AND_CAST.md` across the film, deck and script. Do a literal search for each tag.
- Times agree:
  - call Thu 4 Mar 4:12 pm;
  - Ask scene Fri 5 Mar 9:00 am;
  - dunnage need-by Fri 5 Mar 5:00 pm;
  - pick Mon 8 Mar 6:00 am;
  - CRAH photo Mon 8 Mar 11:30 am;
  - CRAH need-by Wed 10 Mar 7:00 am;
  - console Mon 8 Mar 2:00 pm;
  - commissioning Wed 10 Mar.
- Days of the week are correct for 2027.
- Spoken forms are mapped to written forms in every caption.

## Pass 6: the brand
- Only Plex Sans and Plex Mono. Only the five meaning colours. Red under 2% of any frame. No gradients, glows, emoji, uppercase tracked labels or "AI" sparkles.
- Motion uses the brand curve. Nothing loops except live elements.
- Projector check: view key frames at 50% brightness and lower contrast. Is everything still readable?

## Pass 7: honesty and rules
- No AI attribution anywhere, including metadata (check MP4 and PPTX metadata fields and remove tool names).
- No real logos except a neutral Kaya mention. No real faces. No invented quotes or customers.
- Every statistic has a source in the speaker notes, and US vs global figures are correctly labelled.
- Every music, image and voice asset has a licence line in `pitch/CREDITS.md`.

## Pass 8: timing
- The film runs 3:30–4:00, with scene 1 the longest.
- A spoken read-through of the script at 140 wpm plus the film lands at 11:15–11:45. Record the measured timing in `REVIEW.md`.
