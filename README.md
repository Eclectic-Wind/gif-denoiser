# GIF Denoiser

A small desktop tool for denoising animated GIFs with a **consistent palette across all frames**.

Built for the workflow:
> Animate 3D → Export cel-shaded maps → **Denoise** → Use banded maps as pixel art animation reference

---

## Features

- **Mode filter** (default) — snaps stray noise pixels to the dominant color band with zero blurring or anti-aliasing. Ideal for hard cel-shading.
- **Bilateral, median, gaussian** filters also available.
- **Temporal denoising** — motion-aware frame-blending that removes static flicker without smearing moving parts.
- **Unified global palette** — one median-cut palette derived from all frames, so colors never drift between frames.
- **Transparency preserved** — alpha channel is carried through all filter passes and written as a GIF transparency index.
- **Disposal=2** — each frame clears before drawing, preventing the GIF smear/onion-skin artifact.
- Viewport with play/pause, frame slider, and Original ↔ Denoised toggle.

---

## Requirements

```
pip install Pillow numpy
```

Optional (unlocks better filters):

```
pip install scipy opencv-python-headless
```

| Package | Unlocks |
|---|---|
| `scipy` | True median filter at large radii |
| `opencv-python-headless` | Bilateral filter (edge-preserving) |

---

## Usage

```
python gif_denoiser.py
```

1. **Open GIF** — load your cel-shaded render export.
2. Adjust settings (Mode filter + radius 3 is a good starting point).
3. **Process** — spatial and optional temporal denoise runs in a background thread.
4. Toggle **Original / Denoised** to compare.
5. **Save GIF** — exports with unified palette and correct transparency.

---

## Settings Reference

### Spatial Denoise

| Method | Description |
|---|---|
| `mode` | Most common color in neighborhood — no blur, snaps noise to band |
| `none` | Skip spatial filter, palette pass only |
| `bilateral` | Edge-preserving smooth (requires OpenCV) |
| `median` | True median filter (requires scipy) |
| `median (PIL)` | PIL median, no extra deps |
| `gaussian` | Blurry — avoid for cel-shading |

**Radius / Strength** — neighborhood size. 3 = 7×7 window for mode filter.

### Temporal Denoise

Disabled by default. When enabled, for each pixel a median is computed across nearby frames. Pixels that moved more than **Motion Threshold** are left untouched.

### Palette

- **Unified global palette** — recommended on. One palette for all frames.
- **Max Colors** — up to 255 (256th slot reserved for transparency).
- **No dithering** — recommended on for clean color banding.
