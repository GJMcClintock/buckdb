#!/usr/bin/env python3
"""Generates the bux logo: build/icon.svg + build/icon.png (and 512),
docs/images/logo.svg + logo.png, docs/images/banner.png.

Run from the repo root: python3 build/icon.py
"""
import math
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build")
DOCS_IMG = os.path.join(ROOT, "docs", "images")

PAPER = "#faf8f3"
PAPER_EDGE = "#e8e0d2"
BROWN = "#8a4b2a"
AMBER = "#c2874a"
DARK = "#5e3018"

# ---- geometry (1024 x 1024 canvas, symmetric about x=512) ------------------

# Right half of the head outline, top centre -> bottom centre.
HEAD_RIGHT = [
    (512, 344), (584, 358), (632, 436), (624, 520), (592, 598),
    (578, 664), (558, 726), (512, 752),
]
# Right ear (base near head, tip outward).
EAR_RIGHT = [(572, 430), (648, 408), (772, 380), (716, 480), (660, 556), (600, 512)]
EAR_INNER_RIGHT = [(614, 452), (660, 436), (724, 416), (690, 474), (654, 512)]

# Antler strokes on the right side: (points, stroke width). Mirror for left.
ANTLERS_RIGHT = [
    ([(574, 380), (632, 338), (680, 278), (706, 208), (714, 132), (696, 58)], 40),  # beam
    ([(622, 344), (710, 330), (798, 300)], 34),                                        # brow tine
    ([(664, 290), (750, 262), (826, 222)], 34),                                        # tine 2
    ([(698, 218), (774, 178), (838, 128)], 32),                                        # tine 3
    ([(710, 148), (764, 104), (798, 44)], 30),                                         # tine 4
]
EYE = (452, 512)
EYE_R = 18
NOSE = (512, 716)
NOSE_R = (32, 20)

# Each mark variant: body, ear tint, nose and eye ink. "mono" punches the ear
# tint, eyes and nose out of the silhouette instead of painting them.
PALETTES = {
    "light": {"body": BROWN, "ear": AMBER, "nose": DARK, "eye": PAPER},
    "dark": {"body": "#e3b98b", "ear": AMBER, "nose": "#16130f", "eye": "#16130f"},
    "mono": {"body": "currentColor"},
}
FONT_STACK = ("system-ui, -apple-system, 'Segoe UI', Roboto, 'DejaVu Sans', "
              "'Helvetica Neue', Arial, sans-serif")


def mirror(pts):
    return [(1024 - x, y) for x, y in pts]


def catmull_closed(points, samples=8):
    """Closed Catmull-Rom spline through points -> dense polygon."""
    n = len(points)
    out = []
    for i in range(n):
        p0 = points[(i - 1) % n]
        p1 = points[i]
        p2 = points[(i + 1) % n]
        p3 = points[(i + 2) % n]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    return out


def catmull_open(points, samples=10):
    """Open Catmull-Rom spline through points."""
    pts = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(points[-1])
    return out


def head_polygon(samples=8):
    # Right side top -> bottom, then the mirrored left side bottom -> top. Drop
    # the two centreline points so they are not repeated.
    left = list(reversed(mirror(HEAD_RIGHT)))[1:-1]
    poly = catmull_closed(HEAD_RIGHT + left, samples=samples)
    xs = [x for x, _ in poly]
    assert abs((min(xs) + max(xs)) / 2 - 512) < 0.01, "head must be symmetric about x=512"
    return poly


def ear_polygon(side, samples=8):
    pts = EAR_RIGHT if side == 1 else mirror(EAR_RIGHT)
    return catmull_closed(pts, samples=samples)


def ear_inner_polygon(side, samples=8):
    pts = EAR_INNER_RIGHT if side == 1 else mirror(EAR_INNER_RIGHT)
    return catmull_closed(pts, samples=samples)


def antler_strokes(side, samples=10):
    out = []
    for pts, w in ANTLERS_RIGHT:
        p = pts if side == 1 else mirror(pts)
        out.append((catmull_open(p, samples=samples), w))
    return out


def stroke_polygons(pts, w, samples=14):
    """Round-capped stroke as a polygon (for flat silhouette rendering)."""
    r = w / 2.0
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        if i == 0:
            dx, dy = pts[1][0] - x, pts[1][1] - y
        elif i == len(pts) - 1:
            dx, dy = x - pts[i - 1][0], y - pts[i - 1][1]
        else:
            ax, ay = x - pts[i - 1][0], y - pts[i - 1][1]
            bx, by = pts[i + 1][0] - x, pts[i + 1][1] - y
            la = math.hypot(ax, ay) or 1
            lb = math.hypot(bx, by) or 1
            dx, dy = ax / la + bx / lb, ay / la + by / lb
        d = math.hypot(dx, dy) or 1
        nx, ny = -dy / d * r, dx / d * r
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    poly = left[:]
    # end cap
    ex, ey = pts[-1]
    dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
    a = math.atan2(dy, dx)
    for k in range(1, 6):
        ang = a + math.pi / 2 - math.pi * k / 6
        poly.append((ex + r * math.cos(ang), ey + r * math.sin(ang)))
    poly.extend(reversed(right))
    # start cap
    sx, sy = pts[0]
    dx, dy = pts[0][0] - pts[1][0], pts[0][1] - pts[1][1]
    a = math.atan2(dy, dx)
    for k in range(1, 6):
        ang = a + math.pi / 2 - math.pi * k / 6
        poly.append((sx + r * math.cos(ang), sy + r * math.sin(ang)))
    return poly


def bitmap(size, backdrop, margin=0):
    """1-bit mask? No: full RGBA render at `size` px."""
    scale = size / 1024.0
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def S(pts):
        return [(x * scale, y * scale) for x, y in pts]

    def fill(pts, color):
        if len(pts) >= 3:
            d.polygon(S(pts), fill=color)

    if backdrop:
        r = 190 * scale
        d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r,
                            fill=PAPER, outline=PAPER_EDGE,
                            width=max(1, int(12 * scale)))

    for side in (1, -1):
        fill(ear_polygon(side), BROWN)
        fill(ear_inner_polygon(side), AMBER)
        for pts, w in antler_strokes(side):
            fill(stroke_polygons(pts, w), BROWN)

    fill(head_polygon(), BROWN)

    # eyes
    for ex in (EYE[0], 1024 - EYE[0]):
        d.ellipse([
            (ex - EYE_R) * scale, (EYE[1] - EYE_R * 1.25) * scale,
            (ex + EYE_R) * scale, (EYE[1] + EYE_R * 1.25) * scale,
        ], fill=PAPER)
    # nose
    nx, ny = NOSE
    d.ellipse([
        (nx - 32) * scale, (ny - 20) * scale,
        (nx + 32) * scale, (ny + 20) * scale,
    ], fill=DARK)
    return img


def fmt(pts):
    return " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)


def ellipse_poly(cx, cy, rx, ry, n=48):
    return [(cx + rx * math.cos(2 * math.pi * i / n),
             cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def eye_polys():
    return [ellipse_poly(ex, EYE[1], EYE_R, EYE_R * 1.25)
            for ex in (EYE[0], 1024 - EYE[0])]


def mark_bbox():
    pts = []
    for side in (1, -1):
        pts.extend(ear_polygon(side))
        pts.extend(ear_inner_polygon(side))
        for p, w in antler_strokes(side):
            pts.extend(stroke_polygons(p, w))
    pts.extend(head_polygon())
    pts.extend(ellipse_poly(NOSE[0], NOSE[1], *NOSE_R))
    xs, ys = zip(*pts)
    return min(xs), min(ys), max(xs), max(ys)


def mark_elements(variant="light"):
    """The mark itself (no <svg> wrapper), 1024 canvas."""
    p = PALETTES[variant]
    out = []
    if variant == "mono":
        # One ink: ear tint, eyes and nose are cut out with fill-rule="evenodd".
        for side in (1, -1):
            out.append(f'<path d="M{fmt(ear_polygon(side))}Z M{fmt(ear_inner_polygon(side))}Z" '
                       f'fill-rule="evenodd" fill="{p["body"]}"/>')
            for pts, w in antler_strokes(side):
                out.append(f'<polygon points="{fmt(stroke_polygons(pts, w))}" fill="{p["body"]}"/>')
        d = f"M{fmt(head_polygon())}Z"
        d += "".join(f" M{fmt(h)}Z" for h in eye_polys())
        d += f" M{fmt(ellipse_poly(NOSE[0], NOSE[1], *NOSE_R))}Z"
        out.append(f'<path d="{d}" fill-rule="evenodd" fill="{p["body"]}"/>')
        return out

    for side in (1, -1):
        out.append(f'<polygon points="{fmt(ear_polygon(side))}" fill="{p["body"]}"/>')
        out.append(f'<polygon points="{fmt(ear_inner_polygon(side))}" fill="{p["ear"]}"/>')
        for pts, w in antler_strokes(side):
            out.append(f'<polygon points="{fmt(stroke_polygons(pts, w))}" fill="{p["body"]}"/>')
    out.append(f'<polygon points="{fmt(head_polygon())}" fill="{p["body"]}"/>')
    for ex in (EYE[0], 1024 - EYE[0]):
        out.append(f'<ellipse cx="{ex}" cy="{EYE[1]}" rx="{EYE_R}" ry="{EYE_R * 1.25:.1f}" '
                   f'fill="{p["eye"]}"/>')
    out.append(f'<ellipse cx="{NOSE[0]}" cy="{NOSE[1]}" rx="{NOSE_R[0]}" ry="{NOSE_R[1]}" '
               f'fill="{p["nose"]}"/>')
    return out


def svg(backdrop, size=1024, variant="light", label="bux"):
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" '
        f'width="{size}" height="{size}" role="img" aria-label="{label}"'
        + (' color="#1d1b18"' if variant == "mono" else '') + '>',
        f"<title>{label}</title>",
    ]
    if backdrop:
        parts.append(f'<rect x="0" y="0" width="1024" height="1024" rx="190" '
                     f'fill="{PAPER}" stroke="{PAPER_EDGE}" stroke-width="12"/>')
    parts.extend(mark_elements(variant))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def wordmark(name, dark=False):
    """Horizontal lockup: mark + live text, 200 tall. Names: buckdb | bux."""
    text = "BuckDB" if name == "buckdb" else "bux"
    ink = "#faf8f3" if dark else "#1d1b18"
    font = ImageFont.truetype(BOLD, 150)
    tw = font.getlength(text)
    w = int(206 + tw + 8)
    x0, y0, x1, y1 = mark_bbox()
    assert 3 + (x1 - x0) * 0.25 < 206 and 3 + (y1 - y0) * 0.25 <= 200, "mark overruns lockup"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 200" '
        f'width="{w}" height="200" role="img" aria-label="{text}">',
        f"<title>{text}</title>",
        # Crop the 1024 canvas to the mark bbox and park it at (3, 3).
        f'<g transform="translate({3 - x0 * 0.25:.1f},{3 - y0 * 0.25:.1f}) scale(0.25)">',
        *mark_elements("dark" if dark else "light"),
        "</g>",
        f'<text x="206" y="148" font-family="{FONT_STACK}" font-size="150" '
        f'font-weight="700" textLength="{tw:.0f}" lengthAdjust="spacing" '
        f'fill="{ink}">{text}</text>',
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def banner(title="bux", tagline="BuckDB User eXperience",
           blurb="Look at and analyse your own data locally."):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 14, W, H], fill=AMBER)

    logo = bitmap(1024, backdrop=False).resize((340, 340), Image.LANCZOS)
    img.paste(logo, (96, (H - 340) // 2 - 8), logo)

    x = 500

    def fitted(text, path, size):
        while d.textlength(text, font=ImageFont.truetype(path, size)) > W - x - 56 and size > 22:
            size -= 4
        return ImageFont.truetype(path, size)

    title_font = fitted(title, BOLD, 168)
    tag_font = fitted(tagline, REG, 46)
    sub_font = fitted(blurb, REG, 30)

    d.text((x, 170), title, font=title_font, fill=BROWN)
    d.text((x + 6, 372), tagline, font=tag_font, fill=BROWN)
    d.line([(x + 6, 446), (x + 430, 446)], fill=AMBER, width=4)
    d.text((x + 6, 474), blurb, font=sub_font, fill="#6b5a4b")
    return img


def main():
    os.makedirs(BUILD, exist_ok=True)
    os.makedirs(DOCS_IMG, exist_ok=True)

    with open(os.path.join(BUILD, "icon.svg"), "w") as f:
        f.write(svg(backdrop=True))
    with open(os.path.join(DOCS_IMG, "logo.svg"), "w") as f:
        f.write(svg(backdrop=False))

    icon = bitmap(1024, backdrop=True)
    icon.save(os.path.join(BUILD, "icon.png"))
    icon.resize((512, 512), Image.LANCZOS).save(os.path.join(BUILD, "icon-512.png"))
    logo = bitmap(512, backdrop=False)
    logo.save(os.path.join(DOCS_IMG, "logo.png"))
    banner().save(os.path.join(DOCS_IMG, "banner.png"))

    # small-size readability preview
    sheet = Image.new("RGB", (16 + 32 + 48 + 64 + 128 + 6 * 16, 148), "#ffffff")
    x = 16
    for s in (16, 32, 48, 64, 128):
        thumb = icon.resize((s, s), Image.LANCZOS)
        sheet.paste(thumb, (x, 10), thumb)
        x += s + 16
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(
        os.path.join(BUILD, "icon-preview.png"))
    print("wrote icons")


if __name__ == "__main__":
    main()
