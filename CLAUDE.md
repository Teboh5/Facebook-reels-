# Ricardo FX daily Reel pipeline

This repo makes ~60-second faceless forex education Reels for the **Ricardo FX** Facebook Page, **three per day**, one per slot:

| Slot | Post time (UTC) | New York (EST) | South Africa |
|---|---|---|---|
| `morning` | 13:00 | 08:00 | 15:00 |
| `midday` | 17:30 | 12:30 | 19:30 |
| `evening` | 22:00 | 17:00 | 00:00 |

Each scheduled run is told its slot and makes exactly one Reel for it. Audience: US retail traders. Style reference: black background, glowing teal/red candles, small section title at top, word-by-word captions, orange circles + dashed levels, small grey callouts with arrows, big punchline ("IT'S A SELL"), CTA ending.

## Daily run, step by step

1. **Pick the topic**: the first unchecked line in `topics.md`. If the posted log already has a line for this slot whose post time is the next occurrence of the slot time, stop (already done). Log lines look like `- <post time UTC> [<slot>]: reels/NNN-slug.mp4 — "title" (FB video <id>)`.
2. **Make the episode folder**: `episodes/NNN-slug/` (NNN = next number after the highest in `reels/`). Copy `template/render.py` and `template/script.json` into it. The template is the finished liquidity-sweep episode; read it fully first, it is the quality bar.
3. **Write `script.json`**: list of `[section_code, spoken_text, caption_text_or_null]`.
   - 190-215 words total, which gives 58-66 s at voice speed 1.05. Phrases of 5-16 words.
   - Hook in the first phrase (a pain point or a bold question), "Let me explain." early, 4-6 sections, a clear punchline, a 2-3 point "how to trade it", and the last phrase is the CTA: `Follow Ricardo F X for more, and comment <WORD> if you want part two!` with caption text using `Ricardo FX`.
   - Hyped but natural American tone, short punchy sentences, no financial promises. Spoken text must spell letters for the voice (e.g. "F V G" in spoken, "FVG" in the caption column).
4. **Adapt `render.py`** to the new topic. Keep fonts, colours, layout, glow, captions engine, title/emphasis/how-to/CTA components. Change:
   - the candle data (one or two charts that clearly show the concept),
   - `candle_times` / annotation timings, tied to phrase indices via `S(i, frac)` / `E(i)` so visuals land on the words,
   - annotation labels (circles, dashed levels, zones as translucent boxes if needed, callouts),
   - `SEC` section titles, the `emph(...)` punchlines, the how-to items, and the CTA pill word.
   - **Safe zone:** Facebook covers the top ~14% and the bottom third of a Reel with its own UI. All text, labels and chart content must sit between y=270 and y=1290 (captions at `CAP_Y`=1225). Nothing important below 1290.
5. **Voice + preview**: `cd episodes/NNN-slug && WORK=$PWD MODELS=/home/claude/tts python3 ../../template/tts.py 1.05` (run `template/build.sh` once first if the voice model isn't downloaded, or download it as build.sh does). Then `WORK=$PWD python3 render.py preview t1 t2 ...` at 8-10 busy moments, combine into one contact sheet and **look at it**. Fix overlaps, off-screen labels, text running into candles, and timing that doesn't match the words. Repeat until clean.
6. **Build**: `WORK=$PWD bash ../../template/build.sh ../../reels/NNN-slug.mp4`. Check the duration (55-70 s) and pull a contact sheet from the final mp4 to confirm.
7. **Commit and push**: only `reels/NNN-slug.mp4`, `episodes/NNN-slug/script.json`, `episodes/NNN-slug/render.py`, and `topics.md` (tick the topic, add the log line). Push to `main` with `git -c push.negotiate=true push origin HEAD`.
8. **Schedule on Facebook** with the Composio Facebook connector (call COMPOSIO_SEARCH_TOOLS first for a session):
   - tool `FACEBOOK_PUBLISH_PAGE_REEL`, account `facebook_dutch-okra`, `page_id` `1278168425384934` (Ricardo FX)
   - `file_url`: `https://raw.githubusercontent.com/Teboh5/Facebook-reels-/main/reels/NNN-slug.mp4`
   - `video_state`: `SCHEDULED`, `scheduled_publish_time`: Unix time of the next occurrence of this run's slot time (table above) that is at least 30 minutes away
   - `title`: catchy, under 70 chars; `description`: hook line + one-line value + `Comment "<WORD>" for part 2 🔥` + 10 hashtags aimed at US traders: #usa #forexusa #daytradingusa #forextrading #daytrading #smartmoneyconcepts #XAUUSD #tradingtips #newyorksession + one topic tag + `Educational content, not financial advice.`
   - `is_ai_generated`: true (required: Meta's rules say a Reel narrated by a realistic AI voice must be labelled; an unlabelled one risks penalties)
   - Put the returned video_id in the topics.md log line, commit and push again.
9. **If anything fails** (render, push, or Facebook), do not post a broken or half-finished video. Add a log line starting `FAILED:` with the reason, push it, and stop.

## Facts
- Voice: Kokoro `am_fenrir`, speed 1.05 (free, Apache-2.0). Models are downloaded from GitHub releases by `template/build.sh`.
- Fonts: Inter at `/usr/share/fonts/opentype/inter/` (`InterDisplay-Black/ExtraBold/Bold.otf`, `Inter-Medium.otf`). If missing, download the Inter 4.1 zip from github.com/rsms/inter releases and set `FONTS=` to a folder with the same file names.
- Video: 1080x1920, 30 fps, H.264 CRF 18, AAC voice at -14 LUFS. No music (the owner adds none; that's fine).
- Never commit `.wav`, chunk files, previews, or model files (see .gitignore).
