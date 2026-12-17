# 02: Brand bible (copied from the product's design system)

The source files are `web/src/design/tokens.css` and `web/src/design/DIRECTION.md` in the repo. Read both, and treat them as authoritative if they differ from this summary.

## Character

**Exact, unhurried, drafted.** The world it lives in is a drawing set on the plan table in a site trailer: hairline linework on vellum, graphite pencil, and the **red pencil** a checker uses for redlines. It is calm and confident, never alarmed or flashy.

## Colour: neutral chrome, hue only for meaning

The film and deck use the **dark theme** (better on a projector). The light theme is optional for the deck appendix.

| Role | Token | Dark | Light |
|---|---|---|---|
| Deepest | `--bg-deep` | `#0e0f10` | `rgb(236 232 222)` |
| Page | `--bg` | `#131415` | `rgb(245 241 233)` |
| Surface (card) | `--surface` | `#1a1b1d` | `rgb(251 249 244)` |
| Raised (active row) | `--raised` | `#242528` | `rgb(234 229 219)` |
| Primary text | `--ink` | `#ececea` | `rgb(38 36 32)` |
| Secondary text | `--ink-2` | `#a4a4a8` | `rgb(88 84 77)` |
| Muted | `--ink-3` | `#8a8a90` | `rgb(113 108 100)` |
| Hairline | `--line` | ink at 9% | ink at 10% |

The **only hues**, each with one meaning:
- **Planned, what the records say:** steel `#8ea3bb`, drawn as a hollow ring with a 1.5px stroke, never filled.
- **Observed, what the site shows:** ink `#ececea`, drawn as a solid disc.
- **Decision, said out loud:** amber `#e5b04e`, drawn as a small amber disc or a short amber underline. **This is the colour of the Site Call agent**: every "I heard a decision" moment uses amber.
- **Conflict, the redline:** red `#f2553f`. Use it for the warning on the call, the wrong-room marker, and counts. Keep it **well under 2% of any frame**, so the red earns attention.
- **Resolved or verified:** green `#4cc38a`, as text only, never a fill.

Never use gradients between hues, glows, coloured shadows, tinted panels, purple, neon, glassmorphism blobs or "AI sparkle" icons.

## Signature visual: the displacement leader

A thin **dashed line** runs from the hollow *planned* ghost to the solid *observed* mark, with a short tick at each end like a dimension line on a drawing. It appears wherever a location disagrees.

- In the film, it appears on the floor plan when the call agent says "the plan has CH-4B on level 4", and again in the site check.
- In the deck, use it once, on the problem slide.

## Type

- **IBM Plex Sans** at 400 and 500 for everything; 600 only for rare emphasis.
- **IBM Plex Mono** at 400 and 500 for tags (`CH-4B`), room ids (`L4-MECH-402`), times and counts, with tabular figures.
- Both are on Google Fonts. **No third family.** The deck and the film use exactly these two.
- Sizes: body 14–16, panel title 18, section 24, page title 32, display 48/64/88 with tracking −0.02em from 40px and −0.03em from 56px.
- **Sentence case everywhere.** No uppercase tracked labels, no italics.

## Space, shape, motion

- 4px grid. Radius 4 for tags, 8 for controls, 12 for cards, 16 for panels and sheets.
- Motion: one curve, `cubic-bezier(0.22, 1, 0.36, 1)`. Durations 140 / 200 / 360 / 640 ms. Elements rise 8px on enter; presses scale to 0.98. Stagger 50ms, at most 6 items.
- Animate opacity and transform only. Nothing loops unless it is live, such as a call timer or a waveform.

## Tone of voice (UI copy, captions, narration)

- Plain words a superintendent would use: "wrong room", "who fixes it, by when", "on hold", "verified". No "leverage", "seamless", "revolutionise" or "AI-powered".
- One idea per line. Short sentences.
- The agent is **helpful and brief, never bossy**. It says "Heads up: the plan has CH-4B on level 4. Level 3's slab is rated for 600 tons." It never says "ERROR" or "VIOLATION".
- Severity is shown by order and one word ("Critical"), not by many colours.

## Logo and wordmark

- The wordmark is "Strata" in IBM Plex Sans 500, in ink colour. If you need a mark, use a small solid ink disc next to a hollow steel ring: observed beside planned. Keep it minimal.
- Title card: dark `--bg`, the wordmark, and one line, "The memory of the job site."
