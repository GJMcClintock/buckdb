# BuckDB brand guide

One mark, one palette. The buck head stands for the whole project: the BuckDB
SQL engine, the `buckdb` CLI and the `bux` desktop app. Warm paper surfaces,
saddle brown and antler amber are part of the identity and are already used by
the app (`bux/draw.blood`) and the icons.

Everything here is generated. Edit `build/icon.py` for the mark geometry and
`brand/generate.py` for the brand files, then re-run both (see
[Regenerating](#regenerating)). Do not hand-edit SVGs or PNGs.

## Naming and casing

| Name | Casing | Means | Examples |
| --- | --- | --- | --- |
| BuckDB | capital B, capital DB | the project and the SQL engine | "BuckDB reads Parquet", the BuckDB wordmark, release titles |
| buckdb | all lowercase | the CLI binary and the repository | `buckdb -c "SELECT 1"`, `github.com/GJMcClintock/buckdb` |
| bux | all lowercase | the desktop app | "bux opens a window", the bux wordmark, `bux-macos-arm64.zip` |
| BuckDB User eXperience | title case, spelled out once | the long form behind the name `bux` | "bux is the BuckDB User eXperience" |

Rules:

- BuckDB is the engine and the project. `buckdb` is only the command or the repo.
- `bux` stays lowercase everywhere, including in headings and app names.
- Never write "Buck DB", "Buckdb", "Buck Db", "BUX" or "Bux".
- The deer is original work. Do not call it a duck, and do not pair it with the
  DuckDB name or logo. DuckDB is a separate project; BuckDB reads DuckDB's file
  format and SQL, nothing more.

## Color tokens

These all appear in `bux/draw.blood` (`fn pal()`). Use the CSS custom properties from
`brand/brand-kit.html`; prefer tokens over raw hex in code.

| Token | Hex | RGB | CSS custom property | Use |
| --- | --- | --- | --- | --- |
| Warm Paper | `#FAF8F3` | 250, 248, 243 | `--paper` | page background, icon tile fill, banner background |
| Surface | `#FFFFFF` | 255, 255, 255 | `--surface` | cards, tables, result grid |
| Sidebar | `#F5F1EA` | 245, 241, 234 | `--sidebar` | navigation rail, secondary panels |
| Hover | `#EFE9DE` | 239, 233, 222 | `--hover` | row and button hover on paper |
| Pressed | `#E8E0D3` | 232, 224, 211 | `--pressed` | pressed rows and buttons |
| Border | `#E6E0D6` | 230, 224, 214 | `--border` | dividers, input borders, card edges |
| Paper Edge | `#E8E0D2` | 232, 224, 210 | `--edge` | edge of the rounded app icon tile |
| Ink | `#1D1B18` | 29, 27, 24 | `--ink` | body text, dark wordmark text, mono mark |
| Ink Muted | `#6B6459` | 107, 100, 89 | `--ink-muted` | secondary text, captions, banner blurb |
| Ink Subtle | `#9A9286` | 154, 146, 134 | `--ink-subtle` | placeholders, disabled text, axis labels |
| Buck Brown | `#8A4B2A` | 138, 75, 42 | `--brown` | primary accent, mark body on light, titles, links |
| Buck Brown Hover | `#7A4124` | 122, 65, 36 | `--brown-hover` | hover state of primary controls |
| Buck Brown Pressed | `#6C3A20` | 108, 58, 32 | `--brown-pressed` | pressed state of primary controls |
| Deep Brown | `#5E3018` | 94, 48, 24 | `--brown-deep` | nose, darkest ink accent, shadows on brown |
| Antler Amber | `#C2874A` | 194, 135, 74 | `--amber` | secondary accent, inner ears, rules |
| Amber Highlight | `#E0AE57` | 224, 174, 87 | `--amber-hi` | badges, focus rings, warning tint edge |
| Amber Tint | `#FBF3DF` | 251, 243, 223 | `--amber-tint` | info and warning backgrounds |
| Amber Ink | `#5C3A12` | 92, 58, 18 | `--amber-ink` | text on Amber Tint and Amber Highlight |
| Terminal Background | `#16130F` | 22, 19, 15 | `--term-bg` | terminal pane, dark cards, dark wordmark backing |
| Terminal Input | `#1F1B16` | 31, 27, 22 | `--term-input` | terminal input line, dark buttons |
| Terminal Border | `#3A332A` | 58, 51, 42 | `--term-border` | terminal dividers, dark card edges |
| Terminal Text | `#EDE6D8` | 237, 230, 216 | `--term-fg` | terminal output, text on dark |
| Terminal Prompt | `#E3B98B` | 227, 185, 139 | `--term-prompt` | prompt, light mark body on dark |
| Error | `#B3261E` | 179, 38, 30 | `--error` | errors and destructive actions on light |
| Error Dark | `#F08A80` | 240, 138, 128 | `--error-dark` | errors on dark and in the terminal |

Pairing rules:

- Brown text on Warm Paper or Surface only. White on Buck Brown is the button
  pairing (`on_accent`); do not set body copy in white on amber.
- Amber is an accent, not a text colour on paper. Use Amber Ink for text on
  amber fills.
- Contrast: Ink on Warm Paper and Warm Paper on Terminal Background both pass
  WCAG AA. Ink Subtle on Surface is for non-essential labels only.
- Errors are red-only. Do not use Buck Brown for failures; brown means accent.

## Typography

- **UI and headings:** `system-ui, -apple-system, "Segoe UI", Roboto, "DejaVu Sans", "Helvetica Neue", Arial, sans-serif`
- **SQL, CLI, data and code:** `ui-monospace, "SFMono-Regular", "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace`

The project ships no web fonts. `bux` uses Blood's `pkg/ui` toolkit and the
platform UI face. Wordmark SVGs use the UI stack at weight 700, with live text
(width fixed with `textLength` so the lockup stays on its canvas). Where the
exact glyph shapes matter, such as a social card or README image, use the PNG
banner: it is rendered with DejaVu Sans Bold and Regular.

Scale:

| Role | Size | Weight | Notes |
| --- | --- | --- | --- |
| Display / banner title | 64 to 168px | 700 | only in banner and hero art |
| Heading 1 | 32px | 600 | sentence case |
| Heading 2 | 24px | 600 | sentence case |
| Heading 3 | 18px | 600 | sentence case |
| Body | 15px, 1.5 line height | 400 | Ink, max 72 characters per line |
| Small | 13px | 400 | Ink Muted |
| Caption / label | 12px | 500 | sentence case, Ink Muted; uppercase only for tiny eyebrows with 0.06em tracking |
| Code / SQL | 13 to 14px | 400 | mono, tabular figures, Terminal Text on Terminal Background |

Rules: sentence case for headings, buttons and labels. Mono only for things the
computer reads back (SQL, identifiers, paths, numbers in tables). Long numbers
in tables use tabular figures. No italics for emphasis in UI copy.

## Logo

### Variants

| File | What it is | Use it on |
| --- | --- | --- |
| `logo-mark.svg` | full colour, transparent backdrop: body `#8A4B2A`, inner ears `#C2874A`, eyes Warm Paper, nose `#5E3018` | Warm Paper, Surface, Sidebar, or the `logo-icon.svg` tile |
| `logo-mark-dark.svg` | light variant: body `#E3B98B`, inner ears `#C2874A`, eyes and nose `#16130F` | Terminal Background and other dark surfaces (`#16130F` to `#3A332A`) |
| `logo-mark-mono.svg` | one ink, `fill="currentColor"`, default `#1D1B18`; inner ears, eyes and nose are cut out | single-colour print, stamps, watermarks, any place that needs CSS recolouring |
| `logo-icon.svg` | rounded Warm Paper tile, Paper Edge border, full-colour mark | app icon, favicon, avatars, README badges |
| `wordmark-buckdb.svg` / `wordmark-buckdb-dark.svg` | mark + "BuckDB" lockup, 862x200 | headers, slides, docs |
| `wordmark-bux.svg` / `wordmark-bux-dark.svg` | mark + "bux" lockup, 524x200 | app splash, README top, release notes |

The `-dark` suffix always means "for dark backgrounds", never "dark ink".

### Clear space

Keep at least **one quarter of the mark's visible height** free on every side.
The mark sits on a 1024 canvas with the drawing occupying x 170 to 854 and
y 29 to 752, so at a 96px tall frame the clear space is about 17px. For
wordmarks, measure clear space from the taller of the mark and the capitals.
Nothing enters this zone: no text, no border, no other logo.

### Minimum sizes

| Asset | Minimum | Below that |
| --- | --- | --- |
| mark (any variant) | 32px tall on screen, 8mm in print | use `logo-icon.svg` at 16px, or the mono mark at 24px |
| `logo-icon.svg` | 16x16px | do not go smaller; the eyes and nose close up |
| `wordmark-buckdb` | 160px wide | use the mark alone |
| `wordmark-bux` | 100px wide | use the mark alone |
| `banner-buckdb.png` | 1200x630; 600px wide when scaled | use the wordmark instead |

Small sizes: the antlers survive, the eyes are the first thing to go. Check
16px and 24px before shipping any new context.

### Do

- Pick the variant by background: `logo-mark.svg` on paper and light surfaces,
  `logo-mark-dark.svg` on Terminal Background, `logo-mark-mono.svg` for one ink.
- Keep the mark's aspect ratio. Scale uniformly.
- Keep the whole head: both antlers, both ears, both eyes, centred nose.
- On photos or mid-tone fills, place the mark inside the `logo-icon.svg` tile.
- Prefer SVG. Use PNG only where SVG is not accepted (some social cards, app
  stores, old mail clients).
- Give the mark the clear space above.

### Don't

- Do not recolour the mark outside the tokens above, and do not invent a
  duck or a different deer.
- Do not place the full-colour (brown) mark on Terminal Background, or the
  light `-dark` mark on Warm Paper, Surface or Buck Brown.
- Do not rotate, skew, stretch, crop, outline, add drop shadows, glows or
  gradients.
- Do not separate the antlers, ears or face, and do not remove the eyes or nose.
- Do not put the mark on a busy photo without the paper tile.
- Do not set the wordmark in a different font or weight, and do not re-type
  "BuckDB" or "bux" next to the mark at a different optical size.
- Do not use the mark as a bullet, a loading spinner or a decorative pattern.
- Do not combine it with other logos or put it in a "featured in" row.

## Regenerating

```sh
python3 build/icon.py      # build/icon.* and docs/images/*
python3 brand/generate.py  # brand assets plus bux/mark.blood
```

`brand/generate.py` also writes `bux/mark.blood`, the 32x32 canvas painter the
bux toolbar uses for the mark. It is generated from `build/icon.py` geometry;
do not edit it.

Both scripts need Pillow and the DejaVu fonts under `/usr/share/fonts/truetype/dejavu/`.
`build/icon.py` holds all geometry: the head is built from a right half and its
mirror about x=512, with an assert that keeps it symmetric.

## Asset manifest

### brand/

| File | Size | Notes |
| --- | --- | --- |
| `brand/BRAND.md` | this file | brand guide |
| `brand/brand-kit.html` | self-contained page | visual kit, relative SVG links, click-to-copy hex |
| `brand/generate.py` | script | writes the SVGs, banner and `bux/mark.blood` from `build/icon.py` |
| `brand/logo-mark.svg` | 1024x1024 | full colour mark, transparent |
| `brand/logo-mark-dark.svg` | 1024x1024 | light mark for dark backgrounds, transparent |
| `brand/logo-mark-mono.svg` | 1024x1024 | single ink, `currentColor`, cut-out features |
| `brand/logo-icon.svg` | 1024x1024 | rounded Warm Paper tile with full-colour mark |
| `brand/wordmark-buckdb.svg` | 862x200 | mark + "BuckDB", light |
| `brand/wordmark-buckdb-dark.svg` | 862x200 | mark + "BuckDB", dark |
| `brand/wordmark-bux.svg` | 524x200 | mark + "bux", light |
| `brand/wordmark-bux-dark.svg` | 524x200 | mark + "bux", dark |
| `brand/banner-buckdb.png` | 1200x630 | GitHub social preview / README banner |

### bux/

| File | Size | Notes |
| --- | --- | --- |
| `bux/mark.blood` | generated | 32x32 canvas painter for the toolbar mark; generated by `brand/generate.py`, do not edit |

### build/

| File | Size | Notes |
| --- | --- | --- |
| `build/icon.py` | script | mark geometry and generator for build/ and docs/images/ |
| `build/icon.svg` | 1024x1024 | app icon, rounded tile, source of `icon.png` |
| `build/icon.png` | 1024x1024 | app icon |
| `build/icon-512.png` | 512x512 | app icon, store/avatar size |
| `build/icon-preview.png` | 768x296 | size check, 16 to 128px at 2x |

### docs/images/

Published copies used by the README. Do not edit separately.

| File | Size | Notes |
| --- | --- | --- |
| `docs/images/logo.svg` | 1024x1024 | transparent mark, full colour |
| `docs/images/logo.png` | 512x512 | transparent mark, full colour |
| `docs/images/banner.png` | 1200x630 | bux README banner |
