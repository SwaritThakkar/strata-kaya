# 07: Scene 2, Ask (~40 s)

## The idea

Someone who isn't a construction specialist (an owner's rep, someone from finance, an inspector, a new engineer) opens Ask and asks in plain words. The answer reflects **today's** state, including the change agreed on the call in scene 1. It is short and readable, with proof one tap away.

This already exists in the product at `/ask` (see `web/src/ask/` in the repo). Study its real layout, copy and states, and make the phone version faithful to it but more finished. The real app has these modes: Speak, Photo and Type. It shows a short answer with "proof" chips, then an expandable details view.

## Beats

### 2.1: who's asking (0:00–0:06)
- It is **Friday 5 March, 9:00 am**, the morning after the call.
- Hannah Cole's phone: **owner's facilities manager**. A one-line caption on screen: "Hannah Cole · owner's facilities manager · not a construction specialist".
- **Narrator:** "Anyone on the project can just ask."

### 2.2: she asks by voice (0:06–0:16)
- Ask screen, "Speak" mode. Hold to talk; a waveform draws live.
- **Hannah:** "Is the big chiller on level four still on track for commissioning next week?"
- The words land as text, and "the big chiller on level four" gets a small tag chip, `CH-4B`, showing Strata understood the plain description.

### 2.3: the answer (0:16–0:30)
A short pause with a calm "Checking the site record…" state, under 1.5 s, then the answer streams in 3 short lines:

> "Yes, with one change. CH-4B stays on level 4. Its crane pick moved to Monday 8 March, 6:00 am, because the steel frame it sits on is being released today. Commissioning is still Wednesday 10 March."

Under the answer sit proof chips in mono:
- `Call · Thu 4:12 pm` (amber dot, a decision)
- `Schedule · crane pick`
- `RFI-0147`

Tap the call chip and a sheet slides up: the 8-second call excerpt with a waveform and the cited second highlighted, the transcript line, and "Decided by Dana Whitfield".

### 2.4: a follow-up in plain words (0:30–0:40)
- Type mode: "What's still blocking it?"
- Answer: "One thing: the structural release for the level 4 frame, due today, 5:00 pm. Owner: structural engineer. Strata will tell you if it slips."
- Button: **"Tell me when it changes"**, a follow. Hannah taps it, and a green "Following" confirmation appears.
- **Narrator (land):** "A plain answer, from today's records, with the proof one tap away."

## Rules

- Answers are **short**: at most 3 sentences, with plain words first and tags in mono second.
- Every answer shows where it came from. Never show an answer without proof chips.
- Show one "I don't know" moment only if it fits naturally. For example, if asked about something with no record: "I don't have a record of that yet. Want me to ask Marcus?" It signals honesty. It's optional; skip it if time is tight.
- The answers in this scene **must match** scene 1's outcome and the dates in `03_WORLD_AND_CAST.md`.
