# 08: Scene 3, Site check (~45 s)

## The idea

The site posts photos as usual. Strata reads each one (tag, serial, room sign), compares it with the plan, classifies what it found, and notifies the right people **end to end**: a ticket, a hold for anyone who would build on the mistake, and a clear "who fixes it, by when".

This already runs in the product. The real example is **CRAH-101-03 found in Data Hall 102 when the drawing says Data Hall 101**. See `data/projects/alpha/truth/scenarios.md` (day 8) and the ticket logic in `strata/`. Use the same facts.

## Beats

### 3.1: a normal photo (0:00–0:10)
- Tom Becker's phone (mechanical foreman), Monday 8 March, 11:30 am. Camera view in the Strata app, framed on a cooling unit's nameplate with a room sign visible on the door behind.
  - **Image:** make a believable photo-like render: an equipment nameplate on a grey metal panel with engraved text `CRAH-101-03`, a serial, and a door sign "DATA HALL 102". Use a neutral industrial look, no real brand logos, slight lens softness and realistic light. Never use real people.
- Tap the shutter. "Sent to site record."
- **Narrator:** "Every photo from the site is checked against the plan."

### 3.2: Strata reads it (0:10–0:20)
- On the photo, thin ink boxes draw around what Strata read, each with a small mono label:
  - `CRAH-101-03` (on the nameplate)
  - `Serial 2412-CW-60409`
  - `Data Hall 102` (on the door sign)
- A clean result card below, with plain words first:
  - "This is CRAH-101-03, a cooling unit."
  - "It's in **Data Hall 102**. The drawing says **Data Hall 101**."
  - Classification label: **"Wrong room"**, with a small red ring, and "Critical" because connection starts Wednesday.
- A mini floor plan: the hollow steel ring in Hall 101 (planned), the solid mark in Hall 102 (observed), and the **dashed displacement leader** between them. **This is the brand's signature moment; give it 2.5 s.**

### 3.3: end-to-end notifications (0:20–0:38)
A quick sequence of three phones, cut on the beat, 4–5 s each:
1. **Rigging crew lead's phone:** "Ticket T-0412 · Move CRAH-101-03 to Data Hall 101 · Need by Wed 10 Mar, 7:00 am · Proof: one photo of it in place." Button "Accept".
2. **Mechanical and electrical foremen:** a hold banner, **"Do not connect CRAH-101-03"**, with the reason line "Unit is in the wrong room. Hold until moved and verified."
3. **PM (Dana):** "Needs a decision: approve the move?" Dana taps "Approve".

Optional fast-forward wipe, "Tuesday": the crew sends the fix photo and the boxes draw again, now reading "Data Hall 101". The result shows "Pre-check passed", then "Waiting for a second person to verify". The crew can't sign off their own work. The superintendent taps "Verify", and it turns green: **"Verified · holds lifted · 3 people told"**.

### 3.4: the land (0:38–0:45)
- **Narrator:** "Caught before anything was connected. The right people already know."

## Also show, as a 3-second montage between 3.2 and 3.3 (optional)

Quick glimpses of other things Strata classifies, one card each, ~0.7 s apiece:
- "Short shipment: 5 of 6 received" (from a delivery slip photo)
- "Spec mismatch: nameplate 2,500 kVA, order 3,000 kVA" (TX-2)
- "Record out of date: system says received, crate still at warehouse" (UPS-2B)
- "Can't tell PDU-2A from 2B: glare. Asked for a better photo."

This shows breadth without explanation. Every card **must** use these exact facts.

## Rules

- Strata never guesses. If identity is unclear, it asks for a better photo (the PDU card).
- Holds and tickets are **in-app** notifications. No SMS or email.
- Two-person sign-off is visible: the person who did the work can't be the person who verifies it.
