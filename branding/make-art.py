#!/usr/bin/env python3
"""Generate all DanteVera artwork (SVG sources + PNG renders).

Needs: rsvg-convert (librsvg2-bin) and the fonts "Archivo Black" / "Fira Sans"
(any heavy sans works as a fallback). Run from anywhere:

    python3 branding/make-art.py

Outputs go into branding/out/ and are copied into config/includes.chroot/.
"""
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"
INC = ROOT / "config" / "includes.chroot"

RED = "#E1261C"
DARK = "#0E0F12"
STEEL = "#3A3F4A"
LIGHT = "#C9CED6"
WHITE = "#F4F5F7"


def mark(cx, cy, s, glow=True, uid="m"):
    """The DanteVera 'lens' mark, centred on (cx, cy), scaled by s (1.0 = 512 px box).

    Shaded version: brushed-steel scope ring, glossy red bezel, recessed dark well
    and a glass lens core with a specular highlight and a warm bounce light.
    """
    circ = 2 * 3.14159265 * 220
    seg = circ / 4
    gap = 46
    rot = 45 + gap / circ * 180
    ticks = ""
    for a in (0, 90, 180, 270):
        ticks += (f'<rect x="-6" y="-200" width="12" height="30" rx="6" fill="url(#{uid}tick)" '
                  f'transform="rotate({a})"/>')
    glow_el = f'<circle r="160" fill="{RED}" opacity="0.5" filter="url(#{uid}blur)"/>' if glow else ""
    return f'''
  <defs>
    <linearGradient id="{uid}steel" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#7A818D"/><stop offset="0.35" stop-color="#454B56"/>
      <stop offset="0.7" stop-color="#2B2F36"/><stop offset="1" stop-color="#525965"/>
    </linearGradient>
    <linearGradient id="{uid}tick" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#9AA1AC"/><stop offset="0.5" stop-color="#EEF0F3"/><stop offset="1" stop-color="#9AA1AC"/>
    </linearGradient>
    <linearGradient id="{uid}bezel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#FF6A58"/><stop offset="0.45" stop-color="{RED}"/><stop offset="1" stop-color="#8A120B"/>
    </linearGradient>
    <radialGradient id="{uid}well" cx="0.5" cy="0.42" r="0.6">
      <stop offset="0" stop-color="#20242B"/><stop offset="0.75" stop-color="#101216"/><stop offset="1" stop-color="#060708"/>
    </radialGradient>
    <radialGradient id="{uid}core" cx="0.4" cy="0.36" r="0.72">
      <stop offset="0" stop-color="#FFD6CE"/><stop offset="0.22" stop-color="#FF5A44"/>
      <stop offset="0.6" stop-color="#CF1E14"/><stop offset="1" stop-color="#4E0703"/>
    </radialGradient>
    <linearGradient id="{uid}spec" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#FFFFFF" stop-opacity="0.95"/><stop offset="1" stop-color="#FFFFFF" stop-opacity="0"/>
    </linearGradient>
    <filter id="{uid}blur" x="-1" y="-1" width="3" height="3"><feGaussianBlur stdDeviation="38"/></filter>
    <filter id="{uid}soft" x="-0.5" y="-0.5" width="2" height="2"><feGaussianBlur stdDeviation="6"/></filter>
    <filter id="{uid}shadow" x="-0.3" y="-0.3" width="1.6" height="1.6">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.55"/>
    </filter>
  </defs>
  <g transform="translate({cx} {cy}) scale({s})">
    {glow_el}
    <g filter="url(#{uid}shadow)">
      <circle r="220" fill="none" stroke="url(#{uid}steel)" stroke-width="26"
              stroke-dasharray="{seg - gap:.1f} {gap}" transform="rotate({rot:.2f})"/>
      <circle r="232" fill="none" stroke="#FFFFFF" stroke-opacity="0.18" stroke-width="2"
              stroke-dasharray="{(seg - gap) * 232 / 220:.1f} {gap * 232 / 220:.1f}" transform="rotate({rot:.2f})"/>
      {ticks}
      <circle r="152" fill="url(#{uid}bezel)"/>
      <circle r="151" fill="none" stroke="#FFFFFF" stroke-opacity="0.25" stroke-width="2"/>
    </g>
    <circle r="139" fill="url(#{uid}well)"/>
    <circle r="139" fill="none" stroke="#000000" stroke-opacity="0.6" stroke-width="12" filter="url(#{uid}soft)"/>
    <circle r="84" fill="#000000" opacity="0.5" filter="url(#{uid}soft)" transform="translate(0 6)"/>
    <circle r="82" fill="url(#{uid}core)"/>
    <ellipse cx="6" cy="52" rx="48" ry="18" fill="#FF8A70" opacity="0.35" filter="url(#{uid}soft)"/>
    <circle r="81" fill="none" stroke="#3A0502" stroke-opacity="0.55" stroke-width="3"/>
    <ellipse cx="-24" cy="-34" rx="34" ry="20" fill="url(#{uid}spec)" transform="rotate(-30 -24 -34)"/>
    <circle cx="-44" cy="-14" r="5" fill="#FFFFFF" opacity="0.8"/>
  </g>'''


def wordmark(x, y, size, anchor="middle"):
    return (f'<text x="{x}" y="{y}" font-family="Archivo Black, Fira Sans ExtraBold, DejaVu Sans" '
            f'font-weight="900" font-size="{size}" letter-spacing="{size * 0.12:.1f}" text-anchor="{anchor}">'
            f'<tspan fill="{WHITE}">DANTE</tspan><tspan fill="{RED}">VERA</tspan></text>')


def svg(w, h, body, bg=None):
    bg_el = bg or ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'{bg_el}{body}</svg>')


def dark_bg(w, h, grid=True, uid="bg"):
    step = max(40, w // 48)
    grid_el = ""
    if grid:
        grid_el = (f'<defs><pattern id="{uid}grid" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
                   f'<path d="M {step} 0 L 0 0 0 {step}" fill="none" stroke="#FFFFFF" stroke-opacity="0.035" '
                   f'stroke-width="{max(1, w // 1920)}"/></pattern></defs>'
                   f'<rect width="{w}" height="{h}" fill="url(#{uid}grid)"/>')
    return (f'<defs><radialGradient id="{uid}g" cx="0.5" cy="0.45" r="0.75">'
            f'<stop offset="0" stop-color="#1C1F26"/><stop offset="1" stop-color="#08090B"/>'
            f'</radialGradient></defs><rect width="{w}" height="{h}" fill="url(#{uid}g)"/>{grid_el}')


def render(name, content, w=None, h=None):
    OUT.mkdir(exist_ok=True)
    src = OUT / f"{name}.svg"
    src.write_text(content)
    png = OUT / f"{name}.png"
    cmd = ["rsvg-convert", str(src), "-o", str(png)]
    if w:
        cmd += ["-w", str(w)]
    if h:
        cmd += ["-h", str(h)]
    subprocess.run(cmd, check=True)
    return png


def wallpaper(w, h):
    s = h / 1300
    body = mark(w / 2, h * 0.44, s, uid="wp")
    body += wordmark(w / 2, h * 0.44 + 330 * s, 64 * s * 1.6)
    return svg(w, h, body, dark_bg(w, h))


def place(src, rel):
    dst = INC / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def main():
    # Mark (icon) and full logo
    mark_svg = svg(512, 512, mark(256, 256, 1.0, uid="ic"))
    (OUT.mkdir(exist_ok=True))
    (OUT / "dantevera-mark.svg").write_text(mark_svg)
    for size in (48, 64, 128, 256):
        p = render(f"mark-{size}", mark_svg, size, size)
        place(p, f"usr/share/icons/hicolor/{size}x{size}/apps/dantevera.png")
    place(OUT / "dantevera-mark.svg", "usr/share/icons/hicolor/scalable/apps/dantevera.svg")

    # Wallpapers
    wp_dir = "usr/share/wallpapers/DanteVera/contents/images"
    for w, h in ((3840, 2160), (2560, 1440), (1920, 1080)):
        p = render(f"wallpaper-{w}x{h}", wallpaper(w, h))
        place(p, f"{wp_dir}/{w}x{h}.png")
    place(OUT / "wallpaper-1920x1080.png", "usr/share/wallpapers/DanteVera/contents/screenshot.png")
    place(OUT / "wallpaper-1920x1080.png", "usr/share/dantevera/grub-background.png")

    # Boot-menu splash for the live ISO (isolinux needs exactly 640x480)
    sp = svg(640, 480, mark(320, 205, 0.5, uid="sp") + wordmark(320, 395, 40), dark_bg(640, 480, uid="spbg"))
    render("splash", sp)

    # Plymouth boot animation pieces
    p = render("plymouth-logo", svg(512, 512, mark(256, 256, 1.0, glow=False, uid="pl")), 220, 220)
    place(p, "usr/share/plymouth/themes/dantevera/logo.png")
    glow = svg(400, 400, f'<defs><filter id="b" x="-1" y="-1" width="3" height="3"><feGaussianBlur stdDeviation="40"/>'
                         f'</filter></defs><circle cx="200" cy="200" r="95" fill="{RED}" filter="url(#b)"/>')
    p = render("plymouth-glow", glow)
    place(p, "usr/share/plymouth/themes/dantevera/glow.png")
    p = render("plymouth-word", svg(640, 90, wordmark(320, 64, 44)))
    place(p, "usr/share/plymouth/themes/dantevera/wordmark.png")
    for name, color in (("bar-track", STEEL), ("bar-fill", RED)):
        p = render(name, svg(8, 8, f'<rect width="8" height="8" fill="{color}"/>'))
        place(p, f"usr/share/plymouth/themes/dantevera/{name}.png")

    # Installer (Calamares) images
    p = render("calamares-logo", mark_svg, 256, 256)
    place(p, "usr/share/dantevera/calamares/logo.png")
    welcome = svg(900, 300, mark(150, 150, 0.5, uid="wl") + wordmark(300, 178, 68, anchor="start"),
                  f'<rect width="900" height="300" rx="28" fill="{DARK}"/>')
    p = render("calamares-welcome", welcome)
    place(p, "usr/share/dantevera/calamares/welcome.png")

    print("Artwork written to", OUT)


if __name__ == "__main__":
    main()
