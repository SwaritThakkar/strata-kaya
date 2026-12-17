# 14: What to return, and what not to

## Where

Put everything in a new top-level folder, **`pitch/`**, on a new branch named **`pitch-finale`**. Open a pull request into `main` or return a zip of the folder, whichever your access allows.
- **Don't push to `main` directly.**
- Commit messages are plain and descriptive, with **no AI or tool attribution lines** (no "Co-Authored-By" for any AI, no "Generated with…").

## Return this

```
pitch/
  PLAN.md                  your reading of the brief, film timeline to the second, choices made
  SCRIPT.md                12-minute word-for-word script, S/B marks, [click]s, timings, fallbacks
  REVIEW.md                results of all 8 review passes, measured timings, open issues
  CREDITS.md               every third-party asset (music, images, fonts, voices) with licence
  BUILD.md                 one-command rebuild of film + deck from source, plus prerequisites
  deck/
    Strata_finale_pitch.pptx
    Strata_finale_pitch.pdf
    (optional) index.html  self-contained HTML deck
    slides/                PNG export of every slide at 1920x1080
  film/
    src/                   all source: scenes, components, styles, timeline, assets
    voice/                 TTS script (.py), per-line WAVs, timings JSON, captions .srt
    audio/                 music file (licensed), UI sounds
  out/
    film/
      Strata_concept_film.mp4          3:30-4:00, 1920x1080, captions burned in
      Strata_concept_film_nocaps.mp4   same, without captions
      Strata_concept_film.srt          captions file
      scenes/                          each scene as its own MP4 (for Q&A replays)
      stills/                          8-12 key frames as PNG (for the deck and as backup)
    vertical/
      Strata_site_call_9x16.mp4        optional: scene 1 only, 1080x1920
```

If you **can't render**, return all of `src/`, `voice/`, `audio/`, the deck, the script, and a `BUILD.md` that produces `out/` with one command, such as `bash pitch/build.sh`. List the exact tool versions. The team has macOS with Node 20+, Python 3.11+ and ffmpeg.

## In your final message, report

- What you made, the film length, and the measured script length.
- Any place you departed from the briefs, and why.
- Anything you couldn't do, stated plainly. Don't paper over gaps.
- The 3 riskiest moments for the live pitch, and the fallback for each.

## Do not return or do

- **Don't modify anything outside `pitch/`.** In particular, never edit `strata/`, `web/`, `data/` (especially `data/**/truth/`), `tests/`, `eval/`, `scripts/` or the root READMEs.
- Don't build the actual Site Call feature, a backend, or anything that calls an API. This is a **demo film and deck only**.
- Don't include API keys, `.env` values or any personal data.
- Don't add unlicensed music, images or fonts, real brand logos (except a neutral Kaya mention), or real people's faces or voices.
- Don't use AI attribution or "made with" credits anywhere.
- Don't add stats without sources or claims beyond `01_MASTER_BRIEF.md`.
- Don't return multiple alternative versions of the film. Make the choice, deliver one excellent cut, and note the alternatives you considered in `PLAN.md`.
- Don't put files over 100 MB in git. If the MP4 exceeds that, use Git LFS or attach it to the PR or a release instead, and say so.
