# 11: Voices, music and captions

## Voices

The team's existing films use **Kokoro-82M** (open-weights TTS, Apache-2.0; `pip install kokoro soundfile`, model `hexgrad/Kokoro-82M`) at 24 kHz. Match that sound so the new film feels like the same product. If you have access to a clearly better, properly licensed voice system, you may use it. It must sound natural, and you must note the licence in `pitch/CREDITS.md`. Never clone a real person's voice.

**The narrator and Strata's voice: keep it identical to the team's current voice.**

```python
from kokoro import KPipeline
p = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
VOICE = 0.8 * p.load_voice("af_heart") + 0.2 * p.load_voice("af_bella")
# speed=1.0, 0.35 s silence between sentences, 24 kHz
```

Pronunciation hints (Kokoro inline phoneme syntax) the team already uses:
- `[Strata](/stɹˈɑtə/)` ("STRAH-tuh")
- `[Kaya](/kˈaɪə/)`
- `[Amber](/ˈæmbəɹ/)`
- `[MCP](/ˌɛmsˌipˈi/)`

Write tags as speech in the script. For example, say "four B" or "C H four B", "three-oh-two" and "Data Hall one oh two". Then map them back to written form (`CH-4B`, `302`, `Data Hall 102`) in the captions.

**Characters.** Audition several Kokoro voices and pick the most natural and the most distinct from each other and from the narrator. Starting candidates:
- **Marcus Reyes:** `am_michael`, `am_eric`, `am_liam`, or a blend like `0.7*am_michael + 0.3*am_eric`. Warm and slightly lower; speed 0.98.
- **Priya Nair:** `af_nicole`, `af_sarah`, `af_jessica`. Brisk and clear; speed 1.03.
- **Dana Whitfield:** `af_kore`, `af_nova`, `bf_emma`. Calm and decisive; speed 1.0.
- **Hannah Cole:** `af_sky`, `af_river`, `af_aoede`. Friendly and curious; speed 1.0.

Write the dialogue naturally:
- Short lines, contractions, the occasional "okay", "yeah" or "huh".
- Generate each line separately so you can control timing and overlaps. Natural call rhythm has 150–300 ms gaps and an occasional tiny overlap on "yeah".

**Call sound:** apply to the character dialogue only, never to the narrator.
- High-pass at 200 Hz, low-pass at 4.5 kHz, and light compression (ffmpeg: `highpass=f=200,lowpass=f=4500,acompressor=threshold=-18dB:ratio=3`).
- Add a very faint room tone at -45 dB.
- Keep it intelligible; it should feel like a good call, not a bad one.

## Music

- One calm, warm, modern ambient or electronic bed at roughly 80–100 bpm, with soft keys or pads. No vocals, no epic trailer drums.
- It **must** be properly licensed for public presentation (for example the YouTube Audio Library, Pixabay Music, or another source with a clear licence). Put the track, artist and licence in `pitch/CREDITS.md`.
- Mix: music at about **-28 LUFS short-term under voice**, ducked a further 6 dB while anyone speaks (sidechain or volume automation), and a 2 s fade in and 3 s fade out. Final loudness of the whole film is about **-16 LUFS integrated** (ffmpeg `loudnorm=I=-16:TP=-1.5:LRA=11`).
- Optional: one small musical lift at the "Plan updated" moment in scene 1. Keep it tasteful.

## UI sounds (subtle; quieter than the voices)

- Tap: a soft tick at about -30 dB.
- "Heard a decision": a single soft high note.
- **"Heads up"** on the call: a gentle two-note chime, the same on both phones and in exact sync.
- "Plan updated" or "Verified": a warm lower note.
- No alarms, buzzers or whooshes on every transition.

## Captions (burned in)

- Every spoken line is captioned, both dialogue and narration. Prefix the character's name, for example "Marcus: …", with the name in `--ink-3`.
- Style, matched to the team's existing films:
  - IBM Plex Sans (or Helvetica Neue as a fallback) at about 34 px for 1080p;
  - text `#ECECEC` on a translucent dark box (black at ~56%);
  - bottom margin of about 68 px; at most 2 lines and 42 characters per line.
- Timing: from each line's audio start to its end plus 150 ms. No caption under 1.2 s.
- Convert spoken forms to written forms: "C H four B" to `CH-4B`, "three-oh-two" to `L3-MECH-302` or "302", "seven A M" to "7 am", "twenty-five hundred K V A" to "2,500 kVA".
- Never cover the key UI. When a card is on the lower half of the phone, move captions to the side of the phone or the top of the frame.
