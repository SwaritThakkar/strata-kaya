# 10: Building the phone screens so they look real

## Approach (recommended; use a better one if you have it)

Build the film as **code-driven motion**: real HTML/CSS screens animated on a timeline, rendered frame-accurately to video. This keeps the UI crisp, editable and on-brand, and it's how the team built the existing demo video.

**Option A, preferred: Remotion** (React to MP4).
- Each scene is a React composition. Phone screens are React components styled with the repo's tokens: copy `web/src/design/tokens.css` and use the IBM Plex fonts.
- Use the voice-over WAV durations to drive timing; generate a JSON of sentence start times and drive the animations from it.
- Render with `npx remotion render`.

**Option B: Playwright plus ffmpeg**, the team's current toolchain.
- Build one static HTML page per scene with a timeline driven by GSAP (`gsap.timeline()`, `ease: "power3.out"` as the brand-curve fallback, or a CSS cubic-bezier).
- Record it with Playwright's video capture at 1920×1080, then compose and mix in ffmpeg.
- A deterministic clock is required: drive the timeline from a `?t=` parameter, or step frames, so renders are repeatable.

Whichever you choose:
- **No backend calls.** All data is scripted: the screens show fixed states from `03_WORLD_AND_CAST.md`.
- **Reuse the real product's components where you can.** Read `web/src/ask/` (Ask UI), `web/src/app/` (console: Today, tickets, checklist, crew) and `web/src/story/` (landing and linework). Port styles and copy faithfully so the film's UI and the live app look like one product. Don't import the live app wholesale with its API dependencies; copy the presentational parts.
- **The phone frame:** a generic modern phone.
  - Outer radius ~55 px at 393×852 screen points; bezel 12 px in `#0b0b0c` with a 1px `#2a2a2d` edge highlight.
  - A pill-shaped camera cutout 126×37 at the top centre, and a status bar (9:41, signal, battery) in `--ink`.
  - Draw it in SVG or CSS. **Do not use Apple's official device images or marks.**
  - Render the screen at 3× for crispness, then scale.
- **Stage:** dark `--bg-deep` with a very faint drafting grid (lines at 4% ink, 48 px) and the occasional floor-plan linework far in the background at 6% opacity. No gradients or glows. A soft, neutral shadow under the phone is allowed.
- **Touch indicator:** a 44 px circle, white at 25%, that scales from 0.9 to 1.0 and fades out over 300 ms.

## Screen inventory to build

| Screen | Scene | States |
|---|---|---|
| Calls list | 1 | idle, then tap |
| Call, 2 people | 1 | connecting, live transcript, "Heard a decision" card, "Heads up" card, add-person sheet |
| Incoming invite with context | 1 | Dana's phone |
| Call, 3 people | 1 | live, decision card updating, "Confirm 3 changes", confirmed (green) |
| Schedule strip | 1 | Fri to Mon move |
| Lock-screen notification, then task card | 1 | Luis: arrive, open, "Got it", acknowledgement toast |
| Ask: speak, answer, proof sheet, type follow-up, follow | 2 | as in `07_SCENE_2_ASK.md` |
| Camera, then read overlay, then result card, then mini plan | 3 | as in `08_SCENE_3_SITE_CHECK.md` |
| Ticket, hold banner, approve | 3 | three phones |
| Fix photo, verify | 3 | optional |
| Console: Today, Checklist, Ticket with step ribbon, Crew, notifications | 4 | desktop 1440×900 |

## Images

- Nameplate and room-sign photos: build them as believable renders. One option is a CC-licensed photo of generic equipment (credit it in `pitch/CREDITS.md`) with a nameplate composited on, perspective-warped with slight blur, noise and JPEG texture. Another is a fully rendered image.
  - **No real people.** **No real brand logos** on equipment; use plain engraved plates.
- Floor-plan minis: draw them as SVG linework in the drafting style (hairlines at 26% ink) with the planned ring, the observed disc and the displacement leader.

## Quality bar (check every frame)

- Text is crisp at 1080p and readable from the back of a room: minimum 28 px rendered for any line the viewer must read. Phone UI is enlarged on stage, so the phone screen should fill about 70% of the frame height.
- Nothing jitters. Positions are whole or sub-pixel-smooth, and fonts are loaded before the first frame.
- Same status-bar time across a scene, unless time passing is the point.
- Mono for every tag, room id, time and count.
- No lorem ipsum, no "John Doe", no placeholder icons.
