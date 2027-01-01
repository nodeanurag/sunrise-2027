# Sunrise 2027

A self-contained procedural animation and video generator in Python (`numpy`, `Pillow`, and `imageio-ffmpeg`) that renders an **11-second seamless loop** (`1080×1350` 4:5 or `1080×1920` 9:16 at 30 fps) with synthesized stereo ambient audio—using **zero external images, video clips, or audio files**.

Every frame is computed mathematically from the timestamp `t` (`0.0s → 11.0s`): stylized monospace ASCII art at sunset and starlit night transitions radially out from the rising sun into a volumetric-cloud and ocean sunrise overlaid with text, then sweeps back into sunset to loop cleanly.

---

## Showcase

### Video Output
- **[sunrise-reel.mp4](sunrise-reel.mp4)** — Full `1080×1920` (`9:16`, `30 fps`, `11.0 s`, H.264 + AAC 44.1 kHz stereo audio, ~12.1 MB) rendered with the `reel` palette.

<video src="sunrise-reel.mp4" controls width="360">
  Watch the rendered video: <a href="sunrise-reel.mp4">sunrise-reel.mp4</a>
</video>

### 6-Stage Timeline Contact Sheet
![6-panel timestamped contact sheet from 0.5s to 9.6s](sunrise-sheet.png)

### Full-Resolution Stills (`6.0s`)
| `reel` (Default Dawn) | `aurora` (`--palette aurora --message "hello 2027"`) |
| :---: | :---: |
| ![Full-res 6s still in reel palette](sunrise-6s.png) | ![Full-res 6s still in aurora palette](sunrise-aurora-6s.png) |

---

## How the 11-Second Loop Works

| Window | Phase | Visuals & Audio |
| :--- | :--- | :--- |
| `0.0s – 1.8s` | **Sunset (ASCII)** | Warm sunset sky and water rendered in monospace glyphs; `2026` sinks beneath the horizon as the sun dips. |
| `1.8s – 2.9s` | **Night (ASCII)** | Starlit indigo sky with twinkling ASCII stars; `2027` rises in the dark while ocean surf and breeze play softly. |
| `2.75s – 4.2s` | **Color Wipe** | A ragged, warm-gold frontier expands radially from the sun disc, revealing volumetric clouds, god-rays, water reflections, and headline text (`happy new year`), accompanied by a crystalline shimmer swell and sunrise chord pad. |
| `4.2s – 9.0s` | **Morning (Full Color)** | The leaning couple silhouette on swaying hill grass, a 5-bird flock crossing the sky (`4.9s – 8.6s`) with distant bird calls, soft halation bloom, horizon mist, and sun-path glitter on the sea. |
| `9.0s – 11.0s` | **Return to Sunset** | Color recedes back into the sun, the couple straightens, and the frame returns seamlessly to `0.0s`. |

---

## Quick Start

### 1. Install Dependencies
```bash
pip install numpy pillow imageio-ffmpeg
```
*(Note: `--still` and `--sheet` work without `imageio-ffmpeg`; MP4 rendering uses either `imageio-ffmpeg` or a system `ffmpeg` on `PATH`.)*

### 2. Render
```bash
# Default full 4:5 MP4 (1080x1350, 30 fps, with ambient stereo audio)
python sunrise.py

# Vertical 9:16 Reels/Shorts MP4 (1080x1920)
python sunrise.py --palette reel --ratio 9:16 --out sunrise-reel.mp4

# Quick half-size 15 fps draft MP4
python sunrise.py --draft

# Fast 6-panel timestamped preview sheet
python sunrise.py --sheet

# Single frame at second 6 (~11s in-process)
python sunrise.py --still 6
```

---

## CLI Reference

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--still SEC` | — | Render a single PNG frame at second `SEC` |
| `--sheet` | — | Render a 6-panel timestamped contact sheet (`0.5s`, `1.5s`, `2.3s`, `3.4s`, `6s`, `9.6s`) |
| `--draft` | `False` | Render a half-resolution (`540×676` / `540×960`) `15 fps` draft MP4 |
| `--palette` | `reel` | Color preset: `reel`, `aurora`, `rose`, or `mint` |
| `--from YEAR` | `2026` | Outgoing year (must match `--to` length and `0` index) |
| `--to YEAR` | `2027` | Incoming year (the sun occupies the `0` slot) |
| `--message TEXT` | `happy new year` | Headline text in the morning sky (auto-fitted to the year's width) |
| `--ratio` | `4:5` | Output aspect ratio: `4:5` (`1080×1350`) or `9:16` (`1080×1920`) |
| `--pace FLOAT` | `1.0` | Playback speed multiplier (`0.8` slower, `1.25` faster) |
| `--no-people` | `False` | Hide the silhouette couple on the hill |
| `--no-birds` | `False` | Hide the crossing bird flock (and bird audio calls) |
| `--no-audio` | `False` | Omit the synthesized stereo soundtrack |
| `--out PATH` | auto | Custom output file path |

---

## Customization (`Look` & `PALETTES`)

All visual, timing, and atmospheric settings live in Section 1 of [sunrise.py](sunrise.py) inside `PALETTES` and the `Look` dataclass:

- **Palettes:** `reel` (warm amber/coral/azure), `aurora` (teal-violet dusk to mint-peach dawn), `rose` (pink/violet dawn), `mint` (emerald/gold dawn).
- **Atmosphere & Lighting:** `sun_halo` (`0.28`), `bloom` (`0.24`), `mist` (`0.11`), `glitter_bloom` (`0.30`), `vignette` (`0.14`), `wipe_tint` (`#ffd28a`).
- **Motion & Overlay:** `wind_sway` (`1.0`, 36-step loop-synced grass breeze), `cols` (`160` ASCII columns), `fill` (`0.80`), `hold` (`0.30` anti-flicker hysteresis).

---

## Procedural Audio Pipeline

When writing an MP4 (unless `--no-audio` is set), `render_audio()` synthesizes a seamless 44.1 kHz stereo WAV track in pure NumPy and muxes it as AAC (`192 kbps`):

1. **Ocean Surf:** Overlapping stereo band-filtered pink-ish noise swells with high-frequency foam shimmer.
2. **Dawn Breeze:** Subtle panning wind layer.
3. **Sunrise Chord Pad:** Detuned major-9th harmonic bed (`C3, G3, B3, D4, E4`) rising with morning light.
4. **Transition Shimmer:** Filtered high-frequency chime sweep synchronized to `color_from → PLACE`.
5. **Distant Birds:** Soft frequency-swept calls panning right-to-left during the flock crossing.

---

## Project Files

| File | Description |
| :--- | :--- |
| [sunrise.py](sunrise.py) | Main procedural renderer, audio synthesizer, embedded monospace font, and CLI |
| [sunrise-reel.mp4](sunrise-reel.mp4) | Rendered `1080×1920` 30 fps video with stereo audio (`reel` palette) |
| [sunrise-sheet.png](sunrise-sheet.png) | 6-panel timestamped preview sheet |
| [sunrise-6s.png](sunrise-6s.png) | Full-res `6.0s` still (`reel` palette) |
| [sunrise-aurora-6s.png](sunrise-aurora-6s.png) | Full-res `6.0s` still (`aurora` palette) |
