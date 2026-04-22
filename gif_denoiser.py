#!/usr/bin/env python3
"""
GIF Denoiser
Denoise animated GIFs with a consistent palette across all frames.
Designed for: 3D cel-shaded render → denoise → pixel art reference workflow.

Requirements:
    pip install Pillow numpy
Optional (better filters):
    pip install scipy opencv-python-headless
"""
from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np
from PIL import Image, ImageFilter, ImageTk

# ── Optional heavy deps ──────────────────────────────────────────────────────
try:
    from scipy.ndimage import median_filter as _scipy_median
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

# ── Pillow enum/constant compat (≥9.0 uses Image.Dither.*, older uses ints) ──
_DITHER_NONE = getattr(getattr(Image, "Dither",   None), "NONE",            0)
_DITHER_FS   = getattr(getattr(Image, "Dither",   None), "FLOYDSTEINBERG",  1)
_QUANT_MC    = getattr(getattr(Image, "Quantize", None), "MEDIANCUT",       0)


class GIFDenoiserApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("GIF Denoiser")
        self.root.configure(bg="#1a1a2e")
        self.root.minsize(760, 520)

        self.filepath: str | None          = None
        self.frames_original: list[np.ndarray] = []
        self.frames_denoised: list[np.ndarray] = []
        self.frame_durations: list[int]        = []
        self.current_frame:   int              = 0

        self.playing:          bool = False
        self._play_after_id          = None
        self._photo_ref              = None  # prevents PhotoImage GC

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_toolbar()
        content = tk.Frame(self.root, bg="#1a1a2e")
        content.pack(fill=tk.BOTH, expand=True)
        self._build_viewport(content)
        self._build_settings(content)

    def _build_toolbar(self) -> None:
        bar = tk.Frame(self.root, bg="#16213e", pady=5)
        bar.pack(side=tk.TOP, fill=tk.X)

        btn = dict(
            bg="#0f3460", fg="white", relief=tk.FLAT,
            activebackground="#1a5090", activeforeground="white",
            padx=10, pady=4, font=("Segoe UI", 9),
        )
        tk.Button(bar, text="Open GIF", command=self.open_file,     **btn).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="Process",  command=self.process_async,  **btn).pack(side=tk.LEFT, padx=2)
        tk.Button(bar, text="Save GIF", command=self.save_file,      **btn).pack(side=tk.LEFT, padx=4)

        self.play_btn = tk.Button(bar, text="▶ Play", command=self.toggle_play, **btn)
        self.play_btn.pack(side=tk.LEFT, padx=8)

        self.view_var = tk.StringVar(value="original")
        r_cfg = dict(
            bg="#16213e", fg="#cccccc", selectcolor="#0f3460",
            activebackground="#16213e", activeforeground="white",
            font=("Segoe UI", 9), variable=self.view_var,
            command=self.show_current_frame,
        )
        tk.Radiobutton(bar, text="Original", value="original", **r_cfg).pack(side=tk.LEFT, padx=2)
        tk.Radiobutton(bar, text="Denoised", value="denoised", **r_cfg).pack(side=tk.LEFT, padx=2)

        self.status_var = tk.StringVar(value="Open a GIF to begin.")
        tk.Label(bar, textvariable=self.status_var, bg="#16213e", fg="#888888",
                 font=("Consolas", 9)).pack(side=tk.RIGHT, padx=12)

    def _build_viewport(self, parent: tk.Frame) -> None:
        left = tk.Frame(parent, bg="#1a1a2e")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=8, pady=8)

        cv_wrap = tk.Frame(left, bg="#0a0a15", bd=1, relief=tk.SUNKEN)
        cv_wrap.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(
            cv_wrap, bg="#0a0a15", bd=0,
            highlightthickness=0, width=910, height=512,
        )
        vsb = ttk.Scrollbar(cv_wrap, orient=tk.VERTICAL,   command=self.canvas.yview)
        hsb = ttk.Scrollbar(cv_wrap, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side=tk.RIGHT,  fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        nav = tk.Frame(left, bg="#1a1a2e")
        nav.pack(fill=tk.X, pady=(4, 0))

        self.frame_info = tk.Label(
            nav, text="— / —", bg="#1a1a2e",
            fg="#666666", font=("Consolas", 9), width=14,
        )
        self.frame_info.pack(side=tk.LEFT, padx=4)

        self.frame_slider = ttk.Scale(
            nav, from_=0, to=0,
            orient=tk.HORIZONTAL, command=self._on_slider,
        )
        self.frame_slider.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill=tk.X, pady=(4, 0))

    def _build_settings(self, parent: tk.Frame) -> None:
        panel = tk.Frame(parent, bg="#16213e", width=244)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=8)
        panel.pack_propagate(False)

        def sep(title: str) -> None:
            tk.Label(panel, text=title, bg="#16213e", fg="#e94560",
                     font=("Consolas", 9, "bold")).pack(anchor=tk.W, padx=10, pady=(12, 0))
            tk.Frame(panel, bg="#2d2d5a", height=1).pack(fill=tk.X, padx=10, pady=(2, 6))

        def slider_row(label: str, var: tk.IntVar, lo: int, hi: int) -> None:
            row = tk.Frame(panel, bg="#16213e")
            row.pack(fill=tk.X, padx=10, pady=1)
            tk.Label(row, text=label, bg="#16213e", fg="#bbbbbb",
                     font=("Consolas", 8), anchor=tk.W).pack(side=tk.LEFT, fill=tk.X, expand=True)
            val_lbl = tk.Label(row, bg="#16213e", fg="#888888",
                                font=("Consolas", 8), width=4, anchor=tk.E)
            val_lbl.pack(side=tk.RIGHT)

            def _update(*_: object) -> None:
                val_lbl.config(text=str(int(var.get())))

            ttk.Scale(panel, from_=lo, to=hi, variable=var,
                      orient=tk.HORIZONTAL, command=_update).pack(fill=tk.X, padx=10, pady=(0, 2))
            _update()

        def chk(label: str, var: tk.BooleanVar, default: bool = False) -> None:
            var.set(default)
            tk.Checkbutton(
                panel, text=label, variable=var,
                bg="#16213e", fg="#bbbbbb", selectcolor="#0f3460",
                activebackground="#16213e", activeforeground="white",
                font=("Consolas", 8),
            ).pack(anchor=tk.W, padx=10, pady=2)

        # ── Spatial ──────────────────────────────────────────────────────────
        sep("SPATIAL DENOISE")

        _methods: list[str] = ["mode", "none"]
        if HAS_CV2:
            _methods.insert(1, "bilateral")
        if HAS_SCIPY:
            _methods.insert(1, "median")
        _methods += ["median (PIL)", "gaussian"]

        self.method_var = tk.StringVar(value="mode")
        tk.Label(panel, text="Method", bg="#16213e", fg="#bbbbbb",
                 font=("Consolas", 8)).pack(anchor=tk.W, padx=10)
        ttk.Combobox(panel, textvariable=self.method_var, values=_methods,
                     state="readonly", width=22).pack(padx=10, pady=(0, 4), fill=tk.X)

        tk.Label(panel, text="mode  → snaps noise to dominant band color\nnone  → palette pass only, no spatial filter",
                 bg="#16213e", fg="#555577", font=("Consolas", 7),
                 wraplength=220, justify=tk.LEFT).pack(anchor=tk.W, padx=10)

        self.spatial_var   = tk.IntVar(value=3)
        self.bil_color_var = tk.IntVar(value=40)
        slider_row("Radius / Strength",  self.spatial_var,   1,   15)
        slider_row("Bilateral Color σ",  self.bil_color_var, 5,  150)

        # ── Temporal ─────────────────────────────────────────────────────────
        sep("TEMPORAL DENOISE")
        self.temporal_var  = tk.BooleanVar()
        chk("Enable temporal filter", self.temporal_var, default=False)

        self.t_radius_var = tk.IntVar(value=1)
        self.t_thresh_var = tk.IntVar(value=25)
        slider_row("Frame Radius",      self.t_radius_var, 1,   5)
        slider_row("Motion Threshold",  self.t_thresh_var, 5, 100)

        tk.Label(panel, text="(high = blend more; low = preserve motion)",
                 bg="#16213e", fg="#555577", font=("Consolas", 7),
                 wraplength=220, justify=tk.LEFT).pack(anchor=tk.W, padx=10)

        # ── Palette ───────────────────────────────────────────────────────────
        sep("PALETTE")
        self.unified_pal_var = tk.BooleanVar()
        self.no_dither_var   = tk.BooleanVar()
        chk("Unified global palette",       self.unified_pal_var, default=True)

        self.pal_colors_var = tk.IntVar(value=256)
        slider_row("Max Colors", self.pal_colors_var, 8, 256)

        chk("No dithering  (clean banding)", self.no_dither_var,   default=True)

    # ── File I/O ──────────────────────────────────────────────────────────────

    def open_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Open GIF",
            filetypes=[("GIF files", "*.gif"), ("All files", "*.*")],
        )
        if not path:
            return
        self.stop_playback()
        self.status_var.set("Loading…")
        self.root.update_idletasks()

        frames, durations = self._load_gif(path)
        if not frames:
            messagebox.showerror("Error", "Could not load GIF.")
            return

        self.filepath        = path
        self.frames_original = frames
        self.frames_denoised = []
        self.frame_durations = durations
        self.current_frame   = 0

        n = len(frames)
        self.frame_slider.configure(to=max(0, n - 1))
        self.frame_slider.set(0)
        self.view_var.set("original")

        h, w = frames[0].shape[:2]
        self.status_var.set(f"{os.path.basename(path)}  |  {n} frames  |  {w}×{h}")
        self.show_current_frame()

    @staticmethod
    def _load_gif(filepath: str) -> tuple[list[np.ndarray], list[int]]:
        frames: list[np.ndarray] = []
        durations: list[int]     = []
        try:
            img = Image.open(filepath)
            while True:
                frames.append(np.array(img.convert("RGBA"), dtype=np.uint8))
                durations.append(img.info.get("duration", 100))
                img.seek(img.tell() + 1)
        except EOFError:
            pass
        return frames, durations

    def save_file(self) -> None:
        if not self.frames_denoised:
            messagebox.showwarning("Nothing to save", "Run Process first.")
            return
        stem = os.path.splitext(os.path.basename(self.filepath or "output"))[0]
        path = filedialog.asksaveasfilename(
            title="Save denoised GIF",
            defaultextension=".gif",
            initialfile=f"{stem}_denoised.gif",
            filetypes=[("GIF files", "*.gif")],
        )
        if not path:
            return
        self.status_var.set("Saving…")
        self.root.update_idletasks()
        try:
            self._save_gif(
                path,
                self.frames_denoised,
                self.frame_durations,
                unified=self.unified_pal_var.get(),
                n_colors=int(self.pal_colors_var.get()),
                dither=not self.no_dither_var.get(),
            )
            self.status_var.set(f"Saved → {os.path.basename(path)}")
        except Exception as exc:
            messagebox.showerror("Save error", str(exc))
            self.status_var.set("Save failed.")

    def _save_gif(
        self,
        path: str,
        frames: list[np.ndarray],
        durations: list[int],
        *,
        unified: bool = True,
        n_colors: int = 256,
        dither: bool  = False,
    ) -> None:
        has_alpha   = frames[0].shape[2] == 4
        real_colors = (n_colors - 1) if has_alpha else n_colors
        trans_idx   = real_colors  # reserved slot; only meaningful if has_alpha
        d           = _DITHER_FS if dither else _DITHER_NONE

        if unified:
            palette    = self._build_global_palette(frames, real_colors)
            pil_frames = [
                self._apply_palette(f, palette, dither, trans_idx if has_alpha else None)
                for f in frames
            ]
        else:
            pil_frames = []
            for f in frames:
                if has_alpha:
                    rgb        = f[:, :, :3]
                    trans_mask = f[:, :, 3] < 128
                    p_img      = Image.fromarray(rgb).quantize(colors=real_colors, dither=d)
                    if trans_mask.any():
                        pix = np.array(p_img)
                        pix[trans_mask] = trans_idx
                        p_new = Image.fromarray(pix.astype(np.uint8), mode="P")
                        p_new.putpalette(p_img.getpalette())
                        pil_frames.append(p_new)
                    else:
                        pil_frames.append(p_img)
                else:
                    pil_frames.append(
                        Image.fromarray(f).quantize(colors=n_colors, dither=d)
                    )

        save_kwargs: dict = dict(
            save_all=True,
            append_images=pil_frames[1:],
            optimize=False,
            duration=durations,
            loop=0,
            disposal=2,  # restore to background before each frame — prevents smearing
        )
        if has_alpha:
            save_kwargs["transparency"] = trans_idx

        pil_frames[0].save(path, **save_kwargs)

    # ── Processing ────────────────────────────────────────────────────────────

    def process_async(self) -> None:
        if not self.frames_original:
            messagebox.showwarning("No file", "Open a GIF first.")
            return
        self.stop_playback()
        self.progress["value"] = 0
        threading.Thread(target=self._run_process, daemon=True).start()

    def _run_process(self) -> None:
        src    = [f.copy() for f in self.frames_original]
        n      = len(src)
        method = self.method_var.get()
        radius = int(self.spatial_var.get())
        bil_c  = int(self.bil_color_var.get())
        do_tmp = self.temporal_var.get()
        t_rad  = int(self.t_radius_var.get())
        t_thr  = int(self.t_thresh_var.get())

        def _tick(i: int, msg: str) -> None:
            pct = round(i / n * 100)
            self.root.after(0, lambda p=pct, m=msg: (
                self.progress.configure(value=p),
                self.status_var.set(m),
            ))

        # 1 — Spatial pass
        denoised: list[np.ndarray] = []
        for i, frame in enumerate(src):
            denoised.append(self._spatial_denoise(frame, method, radius, bil_c))
            _tick(i + 1, f"Spatial  {i + 1} / {n}")

        # 2 — Temporal pass
        if do_tmp:
            self.root.after(0, lambda: self.status_var.set("Temporal denoising…"))
            denoised = self._temporal_denoise(denoised, t_rad, t_thr)

        self.frames_denoised = denoised
        self.root.after(0, self._process_done)

    def _process_done(self) -> None:
        self.progress["value"] = 100
        self.view_var.set("denoised")
        self.show_current_frame()
        self.status_var.set(f"Done — {len(self.frames_denoised)} frames processed.")

    # ── Denoising algorithms ──────────────────────────────────────────────────

    def _spatial_denoise(
        self,
        frame: np.ndarray,
        method: str,
        radius: int,
        bil_color: int,
    ) -> np.ndarray:
        # Strip alpha before processing; reattach unchanged afterwards
        has_alpha = frame.ndim == 3 and frame.shape[2] == 4
        if has_alpha:
            alpha = frame[:, :, 3:]
            frame = frame[:, :, :3]

        # ── No-op ──────────────────────────────────────────────────────────
        if method == "none":
            result = frame

        # ── Mode filter (best for cel-shading) ─────────────────────────────
        elif method == "mode":
            ksize = max(3, 2 * radius + 1)
            if ksize % 2 == 0:
                ksize += 1
            pil    = Image.fromarray(frame)
            result = np.array(pil.filter(ImageFilter.ModeFilter(size=ksize)))

        # ── Bilateral (edge-preserving, slight softness) ────────────────────
        elif method == "bilateral" and HAS_CV2:
            d      = max(3, 2 * radius + 1)
            result = cv2.bilateralFilter(
                frame, d=d,
                sigmaColor=float(bil_color),
                sigmaSpace=float(radius * 2),
            )

        # ── True median (scipy) ─────────────────────────────────────────────
        elif method == "median" and HAS_SCIPY:
            size   = 2 * radius + 1
            result = np.stack(
                [_scipy_median(frame[:, :, c], size=size) for c in range(3)],
                axis=-1,
            ).astype(np.uint8)

        # ── Median PIL ──────────────────────────────────────────────────────
        elif method in ("median (PIL)", "median"):
            pil   = Image.fromarray(frame)
            ksize = min(9, 2 * radius + 1)
            if ksize % 2 == 0:
                ksize += 1
            for _ in range(max(1, radius // 3 + 1)):
                pil = pil.filter(ImageFilter.MedianFilter(size=ksize))
            result = np.array(pil)

        # ── Gaussian (last resort, blurry) ──────────────────────────────────
        else:
            pil    = Image.fromarray(frame)
            result = np.array(pil.filter(ImageFilter.GaussianBlur(radius=radius * 0.6)))

        if has_alpha:
            return np.concatenate([result, alpha], axis=-1)
        return result

    @staticmethod
    def _temporal_denoise(
        frames: list[np.ndarray],
        radius: int,
        threshold: int,
    ) -> list[np.ndarray]:
        """
        Motion-aware temporal median filter.

        For each pixel, compute the median over the surrounding `radius`
        frames.  The median is only applied where the per-channel max-diff
        is within `threshold`; pixels that changed more (moving objects)
        are left untouched.  This removes static flicker / render noise
        without blurring motion.
        """
        has_alpha = frames[0].ndim == 3 and frames[0].shape[2] == 4
        n         = len(frames)
        result: list[np.ndarray] = []
        for i in range(n):
            window = frames[max(0, i - radius): i + radius + 1]
            if has_alpha:
                stack_rgb = np.stack(window, axis=0)[:, :, :, :3].astype(np.float32)
                center    = frames[i][:, :, :3].astype(np.float32)
                alpha     = frames[i][:, :, 3:]
            else:
                stack_rgb = np.stack(window, axis=0).astype(np.float32)
                center    = frames[i].astype(np.float32)
                alpha     = None
            median_rgb = np.median(stack_rgb, axis=0)
            diff       = np.abs(median_rgb - center).max(axis=-1)
            mask       = (diff <= threshold)[..., np.newaxis]
            out_rgb    = np.where(mask, median_rgb, center).clip(0, 255).astype(np.uint8)
            if alpha is not None:
                result.append(np.concatenate([out_rgb, alpha], axis=-1))
            else:
                result.append(out_rgb)
        return result

    # ── Palette utilities ─────────────────────────────────────────────────────

    @staticmethod
    def _build_global_palette(
        frames: list[np.ndarray],
        n_colors: int = 256,
    ) -> list[int]:
        """
        Sample up to 64 evenly-spaced frames and derive a single median-cut
        palette.  For RGBA frames only opaque pixels are sampled so that the
        transparent colour does not pollute the palette.
        """
        step      = max(1, len(frames) // 64)
        sampled   = frames[::step]
        has_alpha = sampled[0].shape[2] == 4

        if has_alpha:
            parts = [f[f[:, :, 3] >= 128, :3] for f in sampled]
            parts = [p for p in parts if len(p) > 0]
            if not parts:
                return [0] * (n_colors * 3)
            combined = np.concatenate(parts, axis=0)          # (N, 3)
            pil      = Image.fromarray(combined.reshape(1, -1, 3).astype(np.uint8))
        else:
            composite = np.concatenate(sampled, axis=0)
            pil       = Image.fromarray(composite.astype(np.uint8))

        q = pil.quantize(colors=n_colors, method=_QUANT_MC, dither=0)
        return q.getpalette()[: n_colors * 3]

    @staticmethod
    def _apply_palette(
        frame: np.ndarray,
        palette: list[int],
        dither: bool      = False,
        trans_idx: int | None = None,
    ) -> Image.Image:
        """Remap a single RGBA/RGB frame to the pre-built global palette."""
        has_alpha = frame.shape[2] == 4
        rgb       = frame[:, :, :3] if has_alpha else frame

        ref  = Image.new("P", (1, 1))
        full = (palette + [0] * max(0, 768 - len(palette)))[:768]
        ref.putpalette(full)
        d     = _DITHER_FS if dither else _DITHER_NONE
        p_img = Image.fromarray(rgb).quantize(palette=ref, dither=d)

        if has_alpha and trans_idx is not None:
            trans_mask = frame[:, :, 3] < 128
            if trans_mask.any():
                pix   = np.array(p_img)
                pix[trans_mask] = trans_idx
                p_new = Image.fromarray(pix.astype(np.uint8), mode="P")
                p_new.putpalette(full)
                return p_new

        return p_img

    # ── Viewport ──────────────────────────────────────────────────────────────

    _slider_updating: bool = False

    def show_current_frame(self) -> None:
        src = (
            self.frames_denoised
            if self.view_var.get() == "denoised" and self.frames_denoised
            else self.frames_original
        )
        if not src:
            return

        i = min(self.current_frame, len(src) - 1)
        self.current_frame = i

        pil = Image.fromarray(src[i])
        self._photo_ref = ImageTk.PhotoImage(pil)
        self.canvas.delete("all")
        self.canvas.configure(scrollregion=(0, 0, pil.width, pil.height))
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self._photo_ref)

        self.frame_info.config(text=f"Frame  {i + 1} / {len(src)}")
        self.frame_slider.configure(to=max(0, len(src) - 1))
        self._slider_updating = True
        self.frame_slider.set(i)
        self._slider_updating = False

    def _on_slider(self, val: str) -> None:
        if self._slider_updating:
            return
        if self.frames_original:
            self.current_frame = int(float(val))
            self.show_current_frame()

    # ── Playback ──────────────────────────────────────────────────────────────

    def toggle_play(self) -> None:
        if self.playing:
            self.stop_playback()
        else:
            self.start_playback()

    def start_playback(self) -> None:
        if not self.frames_original:
            return
        self.playing = True
        self.play_btn.config(text="⏸ Pause")
        self._play_tick()

    def stop_playback(self) -> None:
        self.playing = False
        self.play_btn.config(text="▶ Play")
        if self._play_after_id is not None:
            self.root.after_cancel(self._play_after_id)
            self._play_after_id = None

    def _play_tick(self) -> None:
        if not self.playing:
            return
        src = (
            self.frames_denoised
            if self.view_var.get() == "denoised" and self.frames_denoised
            else self.frames_original
        )
        if not src:
            self.stop_playback()
            return

        self.show_current_frame()
        n = len(src)
        self.current_frame = (self.current_frame + 1) % n
        delay = max(20, self.frame_durations[self.current_frame] if self.frame_durations else 100)
        self._play_after_id = self.root.after(delay, self._play_tick)

    def _on_close(self) -> None:
        self.stop_playback()
        self.root.destroy()


# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    root = tk.Tk()
    GIFDenoiserApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
