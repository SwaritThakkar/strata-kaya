# 06: Scene 1, Site Call (the hero, ~110 s)

## The idea, in the team's own words

Two superintendents talk on a call inside the Strata app. A listening agent runs **on each of their phones**, turning speech into text and checking it against the project's memory of the plan, the drawings, the schedule and past decisions. When they agree on a change that breaks the plan, the agent:
1. notifies **both of them right on the call**;
2. offers to **add the PM**;
3. once they resolve it, **updates the plan**;
4. **tells the person responsible** for the work what changed and exactly what they have to do.

## Beats, shot list and dialogue

Times are relative to the scene start. Refine the wording so it sounds like real site talk: contractions, a little informality, no jargon dumps. Keep each line short.

### Beat 1.1: the call starts (0:00–0:12)
- **Shot:** Marcus's phone. The Strata app shows the "Calls" tab: a list with "Level 4 chiller set: Priya Nair". Tap. The call connects.
- **Call screen layout** (see below). The top bar shows "Strata is listening" with an amber dot, and a small "Runs on this phone" note under it.
- **Narrator:** "Most site decisions are made on a call. Strata can be on that call."
- Transition: Priya's phone slides in beside Marcus's. Same call, her view.

### Beat 1.2: the decision (0:12–0:35)
A live transcript scrolls in the lower half of both phones, words appearing as spoken in `--ink-2`, with the current line in `--ink`.

- **Marcus:** "Priya, the dunnage on level four still isn't released. RFI one-four-seven is just sitting there."
- **Priya:** "And the crane's booked for Friday. We can't lose that pick."
- **Marcus:** "So let's set four B on level three. Mech three-oh-two. It's open, and we'll move it later."
- **Priya:** "Fine by me. Three-oh-two, Friday morning."

As "set four B on level three" is said, the words **"CH-4B → L3-MECH-302"** get a short amber underline in the transcript. A small amber card appears on both phones: **"Heard a decision: set CH-4B in L3-MECH-302, Fri 5 Mar"**, with the time and "Marcus, agreed by Priya".

Strata understands nicknames: "four B" means `CH-4B`. Show this with a tiny mono tag chip next to the spoken word.

### Beat 1.3: the catch (0:35–0:55), the key moment
- About 1.5 s after the agreement, a soft two-note chime plays on **both phones at the same instant**. Hold a split frame here.
- A card rises from the bottom on both phones. Use the redline only on its left edge and the icon:
  - **Title:** "Heads up: this breaks the plan"
  - Line 1: "Level 3, room 302 is rated for 250 psf (drawing S-301). CH-4B needs more."
  - Line 2: "Chilled-water risers are designed to level 4 (M-401)."
  - Line 3: "Crane pick is booked to level 4, Fri 6:00 am."
  - Mini plan: a small floor-plan strip with the **hollow steel ring on L4-MECH-402** (planned), a ghost mark on L3-MECH-302 (proposed), and the **dashed displacement leader** between them.
  - Buttons: **"Add Dana (PM)"** (primary), "Keep talking", "Show sources".
- Optional voice: the agent speaks once, quietly, only to both supers: "Heads up: the plan has CH-4B on level four. Three-oh-two isn't rated for it." If spoken voice feels intrusive, keep it as a silent card plus chime. **Pick one; don't do both at full length.**
- **Marcus:** "...huh. Okay, it caught that."
- **Priya:** "Pull Dana in."

### Beat 1.4: the PM joins (0:55–1:20)
- Tap "Add Dana (PM)". Dana's phone receives a call invite with context: **"Marcus and Priya: CH-4B placement. Strata flagged a conflict."** The same card is attached, so she joins already briefed.
- A third tile appears: DW. The layout becomes a three-person grid, or the third phone slides in.
- **Dana:** "I see it. We're not setting a thousand tons on a slab that's not rated for it. Keep four B on level four."
- **Dana:** "I'll get structural to release the dunnage by tomorrow, five p.m. Move the pick to Monday, six a.m."
- **Priya:** "Works for me."
- **Marcus:** "Done. Monday."
- Each agreement lights an amber underline in the transcript. The decision card updates live:
  - ~~Set CH-4B in L3-MECH-302~~, struck through in `--ink-3` and labelled "Replaced";
  - **Keep CH-4B in L4-MECH-402**;
  - **Dunnage release: need by Fri 5 Mar, 5:00 pm (structural)**;
  - **Crane pick: Mon 8 Mar, 6:00 am**.

### Beat 1.5: confirm and update the plan (1:20–1:35)
- The card offers **"Confirm 3 changes"**. Only the PM can confirm. Show "Dana confirms" with a small lock or role label; a human always makes the final tap.
- Dana taps. A short, satisfying motion: the three lines tick to green "Plan updated".
- A line appears: "Old decision kept as history." The past is never deleted.
- **Cut** to a quick 2-second glimpse of the schedule strip. The crane pick block slides from Fri to Mon with the brand easing, and the dunnage task gets a new due chip.

### Beat 1.6: the crew is told (1:35–1:50)
- **Shot:** Luis Ortega's phone (rigging foreman), locked screen. A Strata notification arrives, **in-app style, never SMS**:
  - **"Plan change: CH-4B crane pick moved to Mon 8 Mar, 6:00 am"**
- Tap, and the app opens to a short task card:
  - "What changed: CH-4B stays on level 4 (L4-MECH-402). Do not stage on level 3."
  - "What you need to do":
    1. Rebook the crew for Mon 6:00 am.
    2. Confirm the dunnage release before the pick.
    3. Send one photo of CH-4B set on the dunnage.
  - "Decided by Dana Whitfield, on a call with Marcus and Priya, Thu 4:12 pm. [Play the 8 seconds]"
  - Button: **"Got it"**. Luis taps it, and the acknowledgement flows back. Show a tiny "Luis acknowledged" toast on Dana's phone.
- **Narrator (land):** "The decision was caught before the crane ever moved. The plan is updated, and the crew knows exactly what to do."

## The call screen (spec)

- **Top bar:** call title "Level 4 chiller set", a timer in mono, participant avatars (initials), and the "Strata is listening" chip (amber dot) with "Runs on this phone. Only decisions are saved." in 12px `--ink-3`.
- **Middle:** big initials avatars for the participants. The active speaker gets a thin ink ring that pulses only while they speak; the call is live, so this is allowed.
- **Lower half:** the live transcript, 3–4 lines visible. Spoken nicknames get tag chips (`CH-4B`). Decision phrases get an amber underline.
- **Bottom controls:** mute, speaker, add person, end. Use simple line icons such as Lucide or Phosphor at 1.5px stroke, in `--ink-2`, with a red end button that is the only filled red on the screen.
- Cards slide up over the transcript at `--dur-3` (360 ms) with the brand easing.

## What not to do in this scene

- Don't show the agent "deciding". It **flags** and **proposes**; people decide; the PM confirms.
- Don't use the word "AI", and no robot or sparkle icons.
- Don't let the warning feel like an alarm: no full-screen red, no shaking, no siren sound.
- Don't put more than 3 lines in any card.
