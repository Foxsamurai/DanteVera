#!/usr/bin/env python3
"""Boot art in the Lab Instrument look: Plymouth splash pieces, the GRUB/ISOLINUX splash and
the installer pictures. Needs python3-pil and the IBM Plex fonts (fonts-ibm-plex).
Run from the kit folder:  python3 branding/make-instrument-art.py"""
from pathlib import Path
import glob
from PIL import Image, ImageDraw, ImageFont

KIT = Path(__file__).resolve().parent.parent
PLY = KIT / "config/includes.chroot/usr/share/plymouth/themes/dantevera"
CAL = KIT / "config/includes.chroot/usr/share/dantevera/calamares"
OUT = KIT / "branding/out"

G0, G1, LINE, ENGR, INK, RED = (0x11, 0x13, 0x15), (0x18, 0x1A, 0x1D), (0x34, 0x39, 0x3F), (0x9A, 0xA0, 0xA8), (0xE8, 0xE8, 0xE3), (0xE0, 0x30, 0x1E)


def font(kind, size):
    pats = {"cond": "*PlexSansCondensed*Bold*", "mono": "*PlexMono-Regular*", "sans": "*PlexSans-Regular*"}
    for d in ["/usr/share/fonts", str(Path.home() / ".local/share/fonts")]:
        hits = sorted(glob.glob(f"{d}/**/{pats[kind]}.[ot]tf", recursive=True))
        hits = [h for h in hits if "Italic" not in h]
        if hits:
            return ImageFont.truetype(hits[0], size)
    raise SystemExit("IBM Plex fonts not found: sudo apt install fonts-ibm-plex")


def spaced(draw, xy, text, f, fill, spacing, anchor_center=False):
    widths = [draw.textlength(ch, font=f) for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x, y = xy
    if anchor_center:
        x -= total / 2
    for ch, w in zip(text, widths):
        draw.text((x, y), ch, font=f, fill=fill)
        x += w + spacing
    return total


def lens(draw, cx, cy, r, w=2):
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=ENGR, width=w)
    t = r * 0.25
    for a, b in [((cx, cy - r - t), (cx, cy - r + t)), ((cx, cy + r - t), (cx, cy + r + t)),
                 ((cx - r - t, cy), (cx - r + t, cy)), ((cx + r - t, cy), (cx + r + t, cy))]:
        draw.line([a, b], fill=ENGR, width=w)
    ri = r * 0.55
    draw.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=G0, outline=RED, width=w)
    rc = r * 0.26
    draw.ellipse([cx - rc, cy - rc, cx + rc, cy + rc], fill=RED)


# ---- Plymouth pieces (transparent PNGs) ----
logo = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
lens(ImageDraw.Draw(logo), 110, 110, 80, 4)
logo.save(PLY / "logo.png")

word = Image.new("RGBA", (640, 90), (0, 0, 0, 0))
spaced(ImageDraw.Draw(word), (320, 22), "DANTEVERA", font("cond", 40), INK + (255,), 14, anchor_center=True)
word.save(PLY / "wordmark.png")

# "glow" becomes a small status LED that blinks while booting
led = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
d = ImageDraw.Draw(led)
d.ellipse([194, 194, 206, 206], fill=RED + (255,))
led.save(PLY / "glow.png")

Image.new("RGBA", (8, 8), LINE + (255,)).save(PLY / "bar-track.png")
Image.new("RGBA", (8, 8), INK + (255,)).save(PLY / "bar-fill.png")

# ---- GRUB / ISOLINUX splash (640x480) ----
# Everything stays in the top half: the menu is drawn over the picture from the middle down.
sp = Image.new("RGB", (640, 480), G0)
d = ImageDraw.Draw(sp)
for x in range(0, 640, 32):
    d.line([(x, 0), (x, 480)], fill=G1)
for y in range(0, 480, 32):
    d.line([(0, y), (640, y)], fill=G1)
lens(d, 320, 78, 42, 3)
spaced(d, (320, 142), "DANTEVERA", font("cond", 26), INK, 9, anchor_center=True)
for i, x in enumerate(range(200, 441, 8)):
    d.line([(x, 186), (x, 190 if i % 5 else 194)], fill=LINE)
spaced(d, (320, 204), "TRIXIE · LAB INSTRUMENT", font("mono", 12), ENGR, 1, anchor_center=True)
OUT.mkdir(parents=True, exist_ok=True)
sp.save(OUT / "splash.png")

# ---- Installer pictures ----
cl = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
lens(ImageDraw.Draw(cl), 128, 128, 92, 5)
cl.save(CAL / "logo.png")

wl = Image.new("RGB", (900, 300), G0)
d = ImageDraw.Draw(wl)
for x in range(0, 900, 30):
    d.line([(x, 0), (x, 300)], fill=G1)
for y in range(0, 300, 30):
    d.line([(0, y), (900, y)], fill=G1)
lens(d, 150, 150, 70, 4)
spaced(d, (270, 96), "DANTEVERA", font("cond", 56), INK, 16)
spaced(d, (272, 176), "INSTALL · BTRFS SNAPSHOTS ON", font("mono", 16), ENGR, 2)
wl.save(CAL / "welcome.png")
print("boot and installer art written")
