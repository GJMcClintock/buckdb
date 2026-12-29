#!/usr/bin/env python3
"""BuckDB artwork. Run with Python 3 and librsvg's rsvg-convert."""
from pathlib import Path
from subprocess import run

BUILD = Path(__file__).resolve().parent
DOCS = BUILD.parent / 'docs/images'
INK, GOLD, PAPER = '#1D1B18', '#FFAC32', '#FAF8F3'

# The eye is a knockout, including in single-colour reproductions.
BUCK = '''<path fill-rule="evenodd" d="M32 83V61A19 19 0 0 1 13 42H23Q33 42 38 49L45 42H57L85 70A12 12 0 0 1 68 78L57 72V83Z
M61 57a4 4 0 1 1-8 0a4 4 0 1 1 8 0"/>
<path fill="none" stroke="currentColor" stroke-width="8" stroke-linecap="round" d="M51 45Q49 33 35 30Q26 28 20 21M38 31Q32 24 34 14M47 36Q58 27 55 12"/>'''


def mark(variant='light'):
    if variant == 'mono':
        return f'<g fill="currentColor" transform="translate(-12 -8) scale(1.26)">{BUCK}</g>'
    disc, buck = (GOLD, INK) if variant == 'dark' else (INK, GOLD)
    return f'<circle cx="50" cy="50" r="50" fill="{disc}"/><g color="{buck}" fill="{buck}">{BUCK}</g>'


def canvas(w, h, label, content, width=None):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'width="{width or w}" height="{width or h}" role="img" aria-label="{label}">\n'
            f'{content}\n</svg>\n')


def svg(backdrop, size=1024, variant='light', label='bux'):
    art = mark(variant)
    if backdrop:
        art = f'<rect width="100" height="100" rx="22" fill="{INK}"/><g fill="{GOLD}" color="{GOLD}">{BUCK}</g>'
    return canvas(100, 100, label, art, size)


# Fixed outlines keep the spacing identical on every platform.
B = 'M0 0H33C67 0 69 30 54 38C74 46 68 80 35 80H0ZM17 15V32H33C47 32 47 15 33 15ZM17 46V65H35C51 65 51 46 35 46Z'
U = 'M0 20H16V54C16 71 41 71 41 52V20H57V80H41V73C28 88 0 83 0 56Z'
LETTERS = {
    'BuckDB': [(0, B), (73, U), (139, 'M58 36L44 43A16 16 0 1 0 44 57L58 64A31 31 0 1 1 58 36Z'),
               (205, 'M0 0H16V45L38 20H58L35 46L60 80H40L24 58L16 66V80H0Z'),
               (273, 'M0 0H30C86 0 86 80 30 80H0ZM17 16V64H30C63 64 63 16 30 16Z'), (354, B)],
    'bux': [(0, 'M0 0H16V27C34 9 64 22 64 50S34 91 16 73V80H0ZM48 50A16 16 0 1 0 16 50A16 16 0 1 0 48 50Z'),
            (73, U), (136, 'M0 20H19L32 38L45 20H64L42 50L64 80H45L32 62L19 80H0L22 50Z')],
}


def wordmark(name, dark=False):
    title = 'BuckDB' if name == 'buckdb' else 'bux'
    letters = ''.join(f'<path transform="translate({x})" d="{d}"/>' for x, d in LETTERS[title])
    return canvas(862 if title == 'BuckDB' else 524, 200, title,
                  f'<g transform="translate(4 4) scale(1.92)">{mark("dark" if dark else "light")}</g>\n'
                  f'<g transform="translate({228 if title == "BuckDB" else 220} 40) scale(1.5)" fill="{PAPER if dark else INK}" fill-rule="evenodd">{letters}</g>')


def png(path, art):
    run(['rsvg-convert', '-o', path], input=art.encode(), check=True)


def banner(title='bux', tagline='BuckDB User eXperience', blurb='Look at and analyse your own data locally.'):
    logo = wordmark(title.lower()).replace('<svg ', '<svg x="0" y="137" ', 1)
    return canvas(1200, 630, title, f'''<rect width="1200" height="630" fill="{PAPER}"/>
<g transform="translate({169 if title == 'BuckDB' else 338})">{logo}</g>
<g font-family="sans-serif" text-anchor="middle" fill="{INK}">
<text x="600" y="427" font-size="42" font-weight="bold">{tagline}</text>
<text x="600" y="478" font-size="30">{blurb}</text></g>''')


if __name__ == '__main__':
    (BUILD / 'icon.svg').write_text(svg(True))
    (DOCS / 'logo.svg').write_text(svg(False))
    png(BUILD / 'icon.png', svg(True))
    png(BUILD / 'icon-512.png', svg(True, 512))
    png(DOCS / 'logo.png', svg(False, 512))
    png(DOCS / 'banner.png', banner())
    preview = '<rect width="768" height="296" fill="white"/>'
    x = 32
    for size in (16, 32, 48, 64, 128):
        preview += svg(True, size * 2).replace('<svg ', f'<svg x="{x}" y="20" ')
        x += 2 * size + 32
    png(BUILD / 'icon-preview.png', canvas(768, 296, 'Icon sizes', preview))
