# Strata design direction

Shared by the console (`/app`), the story (`/`) and ask (`/ask`). Values live in
`tokens.css` (CSS variables) and `tokens.ts` (the same values for canvas, WebGL and GSAP).
Tailwind exposes them as `bg-bg`, `text-ink`, `text-ink-2`, `border-line`, `text-conflict` etc.

## The five lines

- **Product.** Strata keeps the job site's memory: it lines up what the plans say, what the site shows and what people decided out loud, so a project engineer sees the disagreements first.
- **Character.** Exact, unhurried, drafted.
- **World.** A drawing set on the plan table in the site trailer: hairline linework on vellum, graphite pencil, and the red pencil a checker uses for redlines.
- **Moments.** (1) The plan sheet itself, with the site graph drawn on it: hollow ghosts where things were planned, solid marks where they were seen, one redline where they disagree. (2) The evidence: the photo with its box, the waveform with the cited second.
- **Signature.** The displacement leader: a thin dashed line from the hollow planned ghost to the solid observed mark, with a short tick at each end like a dimension line. It appears wherever a location disagrees (graph, finding detail, story) and nowhere else.

## Colour

Chrome is neutral graphite. Colour only means a layer. Nothing else gets a hue.

| Role | Token | Dark | Light |
| --- | --- | --- | --- |
| Deepest (sidebar, sheet margin) | `--bg-deep` | `#0e0f10` | `#efefec` |
| Page | `--bg` | `#131415` | `#f7f7f5` |
| Surface (panel, card) | `--surface` | `#1a1b1d` | `#ffffff` |
| Raised (active row, input) | `--raised` | `#242528` | `#ebebe8` |
| Hairline | `--line` | text at 9% | text at 10% |
| Strong hairline | `--line-strong` | text at 16% | text at 18% |
| Primary text | `--ink` | `#ececea` | `#171717` |
| Secondary text | `--ink-2` | `#a4a4a8` | `#4f4f52` |
| Muted text, icons | `--ink-3` | `#8a8a90` | `#6b6b70` |
| Drawing linework | `--draft` | text at 26% | text at 30% |

### Layers (the only hues)

| Layer | Token | Dark | Light | How it is drawn |
| --- | --- | --- | --- | --- |
| Planned (what the records say) | `--planned` | `#8ea3bb` steel | `#47627f` | hollow ring, 1.5px stroke, never filled |
| Observed (what the site shows) | `--observed` | `#ececea` ink | `#171717` | solid disc |
| Decision ("Amber", said out loud) | `--decision` | `#e5b04e` amber | `#94600a` | small solid amber disc beside the item it changed (one per item), or a short amber underline in text |
| Conflict (redline) | `--conflict` | `#f2553f` redline | `#c8361f` | the displacement leader, a 2px ring around the subject, a count |
| Resolved / verified | `--positive` | `#4cc38a` | `#17803d` | text only, never a fill |

Rules: conflict red covers well under 2% of any screen. Severity is shown by order and one word ("Critical"), not by four colours. No gradients from one hue to another, no glows, no coloured shadows, no tinted panels.

## Type

- Interface: **IBM Plex Sans** 400 / 500, 600 only for rare emphasis. Drafting heritage, calm at small sizes.
- Partner: **IBM Plex Mono** 400 / 500 for tags (`CH-4B`), room ids (`L4-MECH-401`), times, counts, JSON. Tabular figures.
- Loaded from Google Fonts in `index.html`. No third family.

| Use | Size / line | Weight |
| --- | --- | --- |
| Meta, counts, ids (mono) | 12 / 16 | 400 |
| Caption, secondary | 13 / 20 | 400 |
| Body, list rows | 14 / 20 | 400–500 |
| Reading body (finding explanation, story copy) | 16 / 24 | 400 |
| Panel title | 18 / 24 | 500 |
| Section title | 24 / 30 | 500 |
| Page title / figure | 32 / 36 | 400–500 |
| Display (story only) | 48 / 52, 64 / 66, 88 / 88 | 400–500, tracking -0.02em from 40px, -0.03em from 56px |

Sentence case everywhere. No uppercase tracked labels. No italic. Letter-spacing 0 below 16px.

## Space, size, radius

- 4px grid: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128.
- Rows: 32 compact, 36 default, 44 touch (ask uses 44+). Toolbar 48. Panels pad 16–20.
- Radius: 4 keycap / tag, 8 control and row, 12 card, 16 panel and sheet. Nested: inner = outer − padding (min 4).
- Depth: dark = surface steps + hairline, active rows get `inset 0 1px 0 rgb(255 255 255 / .06)`. Light = `0 1px 2px rgb(0 0 0 / .05)`; floating = `0 8px 24px rgb(0 0 0 / .08)`.

## Motion

- One curve: `--ease: cubic-bezier(0.22, 1, 0.36, 1)`. GSAP: `CustomEase` not needed, use `"power3.out"` only as a fallback.
- Durations: `--dur-1` 140ms (hover, press, toggles), `--dur-2` 200ms (menus, tooltips), `--dur-3` 360ms (panels, layout, graph moves), `--dur-4` 640ms (story scenes, time scrub tweens). Stagger 50ms, max 6 items.
- Rise on enter 8px, press scale 0.98. Animate opacity and transform only.
- Graph and time changes tween (positions, opacity), never jump. Nothing loops unless it is live (the replay playhead).
- `prefers-reduced-motion: reduce` → durations become 0 except opacity fades ≤ 140ms. Lenis and ScrollTrigger scrub turn off; content renders in its final state.

## Do

- Open on what needs attention now. One primary thing per screen, everything else recedes to `--ink-3`.
- Use the sheet as the canvas. Linework is a hairline at `--draft`; rooms have no fill unless hovered.
- Name things the way the site does: tags and room ids in mono, verbs in plain words ("Moved to L3-MECH-302 on day 4 after the coordination call").
- Visible focus: 2px `--focus` ring (`--ink` at 70%) with 2px offset on every control.
- Keycaps for shortcuts (`⌘K`, `←`, `→`, `Space`, `J`).
- Projector check: body text ≥ 13px, nothing important in `--ink-3`.

## Don't

- No eyebrows, no 01/02/03 numbering, no badges or pills without real state, no status dots unless live, no decorative icons, no edge stripes.
- No equal-weight stat-card rows, no content-card grids, no legends where a direct label works.
- No emoji, no exclamation marks, no em dashes in UI copy, no "AI-powered".
- No glass, grain, neon, glow, blobs, or bento.
- No `transition-all`, no bouncy springs, no hover scale on cards.
- Don't colour severity four ways; don't colour panels by layer.

## Integration (for the story and ask agents)

- Routes (in `src/main.tsx`, owned by the console agent): `/` → `src/story/Story.tsx`, `/app` → `src/app/Console.tsx`, `/ask` → `src/ask/Ask.tsx`. Each is lazy-loaded and must `export default` a component. Placeholders exist; overwrite them.
- `src/index.css` already imports `design/tokens.css` and sets body font, background and focus ring. Don't redefine tokens; add page-local CSS in your own folder.
- In TS (canvas, WebGL, GSAP) import from `src/design/tokens.ts`: `readColors()` returns resolved hex for the current theme, `EASE`, `DUR`, `prefersReducedMotion()`.
- Shared primitives in `src/design/primitives.tsx`: `Button`, `IconButton`, `Keycap`, `Mono`, `Tag`, `Segmented`.
- API client: `src/api/client.ts` (`api.*`, `API_URL`, `evidenceFileUrl`, `drawingUrl`). Types: `src/types.ts` (mirrors `strata/schema.py`, including `AskAnswer`).
- Theme: follows the system; `setTheme('light' | 'dark' | 'system')` from `src/design/theme.ts` sets `data-theme` on `<html>`.

## Shared navigation and the Details pattern

- **Top nav:** `src/design/TopNav.tsx`. `<TopNav>{page controls}</TopNav>` renders the Strata mark (links to `/`) and the two equal primary destinations, **Console** (`/app`) and **Ask** (`/ask`), as tabs. It fits 360px. Ask should mount it at the top of `/ask`, with its own controls as children.
- **Console places:** a left rail with Today (`/app`), Site (`/app/site`), Graph (`/app/graph`), Timeline (`/app/timeline`) and Records (`/app/records`). Keys 1–5 switch between them. The Ask button (`/` or ⌘J) opens `AskPanel` in a right drawer. ⌘K searches.
- **Details:** every finding and fact shows a plain one-line summary. Codes, ids, confidence, sources and raw JSON sit behind one `<Details>` disclosure (`src/design/primitives.tsx`). Use it, and nothing else, for technical detail.
- **Cold start:** `waitForApi()` in `src/api/client.ts` retries `/api/health` for up to 60 s against a hosted API and shows "Waking up…". It falls back to the offline copy only after that.
