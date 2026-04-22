"""
Generates icon.ico for the GIF Denoiser app.
Run once before building: python create_icon.py
Requires: Pillow
"""
from PIL import Image, ImageDraw, ImageFont
import os

SIZES = [256, 128, 64, 48, 32, 16]

def make_frame(size: int) -> Image.Image:
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad  = max(2, size // 12)
    r    = max(4, size // 8)

    # Background rounded rect
    draw.rounded_rectangle([pad, pad, size - pad, size - pad],
                            radius=r, fill=(26, 26, 46, 255))

    # Film-strip side notches
    notch_w = max(2, size // 14)
    notch_h = max(2, size // 10)
    notch_x = pad + notch_w // 2
    gap      = (size - pad * 2) // 5
    for k in range(1, 5):
        y = pad + k * gap - notch_h // 2
        draw.rectangle([pad, y, pad + notch_w, y + notch_h],
                        fill=(233, 69, 96, 255))
        draw.rectangle([size - pad - notch_w, y, size - pad, y + notch_h],
                        fill=(233, 69, 96, 255))

    # Centre "GIF" label (only large enough sizes)
    inner_x0 = pad + notch_w + max(1, size // 16)
    inner_x1 = size - pad - notch_w - max(1, size // 16)
    inner_y0 = pad + max(1, size // 16)
    inner_y1 = size - pad - max(1, size // 16)
    draw.rectangle([inner_x0, inner_y0, inner_x1, inner_y1],
                   fill=(15, 52, 96, 255))

    if size >= 48:
        font_size = max(6, size // 4)
        try:
            font = ImageFont.truetype("consolab.ttf", font_size)
        except Exception:
            try:
                font = ImageFont.truetype("arial.ttf", font_size)
            except Exception:
                font = ImageFont.load_default()

        text  = "GIF"
        bbox  = draw.textbbox((0, 0), text, font=font)
        tw    = bbox[2] - bbox[0]
        th    = bbox[3] - bbox[1]
        cx    = (inner_x0 + inner_x1) // 2
        cy    = (inner_y0 + inner_y1) // 2
        draw.text((cx - tw // 2, cy - th // 2), text,
                  font=font, fill=(233, 69, 96, 255))

    return img


def main() -> None:
    out = os.path.join(os.path.dirname(__file__), "icon.ico")
    frames = [make_frame(s) for s in SIZES]
    frames[0].save(out, format="ICO", sizes=[(s, s) for s in SIZES],
                   append_images=frames[1:])
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
