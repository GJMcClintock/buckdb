# BuckDB brand guide

Use the [BuckDB wordmark](wordmark-buckdb.svg) for the first appearance of the name.
Use the [round mark](logo-mark.svg) for avatars and compact layouts.
The right-facing buck has a forked antler, a single leaf-shaped ear and a circular eye.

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

The logo uses Buck Gold and Ink. The supporting palette follows the desktop UI.

| Token | Hex | RGB | CSS custom property | Use |
| --- | --- | --- | --- | --- |
| Buck Gold | `#FFAC32` | 255, 172, 50 | `--gold` | buck on Ink, disc on dark backgrounds |
| Warm Paper | `#FAF8F3` | 250, 248, 243 | `--paper` | page background, banner background |
| Surface | `#FFFFFF` | 255, 255, 255 | `--surface` | cards, tables, result grid |
| Sidebar | `#F5F1EA` | 245, 241, 234 | `--sidebar` | navigation rail, secondary panels |
| Hover | `#EFE9DE` | 239, 233, 222 | `--hover` | row and button hover on paper |
| Pressed | `#E8E0D3` | 232, 224, 211 | `--pressed` | pressed rows and buttons |
| Border | `#E6E0D6` | 230, 224, 214 | `--border` | dividers, input borders, card edges |
| Paper Edge | `#E8E0D2` | 232, 224, 210 | `--edge` | rules on paper |
| Ink | `#1D1B18` | 29, 27, 24 | `--ink` | body text, dark wordmark text, mono mark |
| Ink Muted | `#6B6459` | 107, 100, 89 | `--ink-muted` | secondary text, captions |
| Ink Subtle | `#9A9286` | 154, 146, 134 | `--ink-subtle` | placeholders, disabled text, axis labels |
| Buck Brown | `#8A4B2A` | 138, 75, 42 | `--brown` | primary accent, titles, links |
| Buck Brown Hover | `#7A4124` | 122, 65, 36 | `--brown-hover` | hover state of primary controls |
| Buck Brown Pressed | `#6C3A20` | 108, 58, 32 | `--brown-pressed` | pressed state of primary controls |
| Deep Brown | `#5E3018` | 94, 48, 24 | `--brown-deep` | darkest ink accent, shadows on brown |
| Antler Amber | `#C2874A` | 194, 135, 74 | `--amber` | secondary accent, rules |
| Amber Highlight | `#E0AE57` | 224, 174, 87 | `--amber-hi` | badges, focus rings, warning tint edge |
| Amber Tint | `#FBF3DF` | 251, 243, 223 | `--amber-tint` | info and warning backgrounds |
| Amber Ink | `#5C3A12` | 92, 58, 18 | `--amber-ink` | text on Amber Tint and Amber Highlight |
| Terminal Background | `#16130F` | 22, 19, 15 | `--term-bg` | terminal pane, dark cards, dark wordmark backing |
| Terminal Input | `#1F1B16` | 31, 27, 22 | `--term-input` | terminal input line, dark buttons |
| Terminal Border | `#3A332A` | 58, 51, 42 | `--term-border` | terminal dividers, dark card edges |
| Terminal Text | `#EDE6D8` | 237, 230, 216 | `--term-fg` | terminal output, text on dark |
| Terminal Prompt | `#E3B98B` | 227, 185, 139 | `--term-prompt` | terminal prompt |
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
platform UI face. The wordmarks use custom outlines. Keep the supplied lettering and spacing.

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

| Background or use | Artwork |
| --- | --- |
| Light | [Gold buck on Ink](logo-mark.svg) or [BuckDB](wordmark-buckdb.svg) |
| Dark | [Ink buck on Gold](logo-mark-dark.svg) or [BuckDB](wordmark-buckdb-dark.svg) |
| One ink | [Silhouette](logo-mark-mono.svg). Set `color` on the inline SVG. |
| App or favicon | [Rounded square](logo-icon.svg) |

Leave a quarter of the disc diameter clear around the artwork. At 96px, leave 24px.
Keep the buck facing right. Scale uniformly, with no extra outline, shadow or gradient.

Use the round mark at 32px or larger, the silhouette at 24px and the app icon down to 16px.
Allow at least 160px for the BuckDB wordmark and 100px for bux. Below those widths, use the symbol alone.

## Regenerating

Install librsvg for `rsvg-convert` (`brew install librsvg` on macOS).
Edit geometry in `build/icon.py`. The second command refreshes embedded images in the standalone HTML kit.

```sh
python3 build/icon.py
python3 brand/generate.py
```

## Asset manifest

### brand/

| File | Size | Notes |
| --- | --- | --- |
| `brand/BRAND.md` | this file | brand guide |
| `brand/brand-kit.html` | self-contained page | visual kit, embedded artwork, click-to-copy hex |
| `brand/generate.py` | script | writes the SVGs and banner below from `build/icon.py` |
| `brand/logo-mark.png` | 1024x1024 | raster copy for uploads |
| `brand/logo-mark.svg` | 1024x1024 | full colour mark, transparent |
| `brand/logo-mark-dark.svg` | 1024x1024 | light mark for dark backgrounds, transparent |
| `brand/logo-mark-mono.svg` | 1024x1024 | single ink, `currentColor`, cut-out eye |
| `brand/logo-icon.svg` | 1024x1024 | rounded Warm Paper tile with full-colour mark |
| `brand/wordmark-buckdb.svg` | 862x200 | mark + "BuckDB", light |
| `brand/wordmark-buckdb-dark.svg` | 862x200 | mark + "BuckDB", dark |
| `brand/wordmark-bux.svg` | 524x200 | mark + "bux", light |
| `brand/wordmark-bux-dark.svg` | 524x200 | mark + "bux", dark |
| `brand/banner-buckdb.png` | 1200x630 | GitHub social preview / README banner |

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
