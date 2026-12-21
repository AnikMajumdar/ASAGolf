# ASA Golf: Dashboard Design System

The dashboard (`frontend/`) is dark-first, restrained and data-led: it should look like a modern sports analytics product, not an admin template. The tokens live in `frontend/src/app/globals.css` (Tailwind CSS v4 `@theme`); the components are in `frontend/src/components/`.

Screenshots of the running dashboard, on the Neon data, are in `docs/screenshots/`.

## Principles

1. **The data is the design.** Numbers are large, labels are small and quiet, and there is no decoration that competes with a chart.
2. **Honesty is visible:**
   - Every statistic shows its sample, and an interval appears only when the API's `status` is `ok`.
   - Otherwise a "Limited sample" badge says why there is no interval.
   - Missing seasons are drawn as missing, never as zero.
   - Documented data-quality notes sit next to the data they affect.
3. **Restraint:**
   - One accent (UC Davis Aggie Gold), used for UC Davis and focus only.
   - Green and clay mean better and worse.
   - Everything else is neutral.

## Colour

| Token | Value | Use |
|---|---|---|
| `ink-950` | `#05080f` | Page background, with a faint Aggie Blue glow at the top left |
| `ink-900` … `ink-700` | `#090e19` … `#1a253d` | Raised surfaces, tooltips |
| `line`, `line-strong` | white at 7% and 12% | Hairline borders and dividers |
| `text`, `text-dim`, `text-faint` | `#e9eef7`, `#a4b0c3`, `#6d7b92` | Primary, secondary and tertiary text (all pass WCAG AA on `ink-950` at their sizes) |
| `gold-300` … `gold-600` | Aggie Gold `#ffbf00` family | UC Davis series in charts, the active navigation item, focus ring, the UC Davis row in tables |
| `aggie-700`, `aggie-800` | Aggie Blue `#022851` family | Depth only (the background glow, the brand mark) |
| `fairway-300` … `fairway-500` | `#4fdc98` family | Better: under par, ahead of the field |
| `clay-300`, `clay-400` | `#f2876b` family | Worse: over par, behind the field |
| `sky-300`, `sky-400` | `#7cb3ff` family | Hole-by-hole dataset marker |
| `amber-300` | `#fcd581` | Notes and limited samples (never an error) |

- **Colour is never the only signal:**
  - Values carry a sign (`+6.1`, `−2.3`, `E`).
  - Datasets carry a text badge.
  - Hole-by-hole points are filled; round-total points are hollow.

## Typography

- **Geist Sans** for text. Geist Mono with tabular figures (the `num` utility) for figures in tables, KPI values and dates, so columns align.
- **Prose numbers:** numbers inside prose use `tabular-nums` in the sans face, because monospace commas read badly ("5 , 993").
- **Scale:**
  - page title 26–30 px semibold, tight tracking;
  - card title 15 px medium;
  - body 13–14 px;
  - labels (`eyebrow` utility) 11 px, upper case, 0.14em tracking;
  - KPI values 28 px.
- **Signs:** a true minus sign (−) for negatives; even par is `E`.

## Layout

- **Sidebar:** 248 px on screens 1024 px and wider (navigation, plus the data status at the bottom). Below that, a sticky top bar with the brand and scrollable navigation pills.
- **Content:** at most 1240 px wide, padded 20/32/40 px by breakpoint.
- **Grids:**
  - KPI rows: 1 column, then 2 from 640 px, then 4 from 1280 px.
  - Content: 5-column grids split 3/2 from 1024 px.
- **Cards** (`surface` utility):
  - 16 px radius;
  - a hairline border;
  - a 3.5% to 1.2% white gradient with a light backdrop blur;
  - a soft shadow.
  - No nested cards, and no heavy borders.
- **Tables:** they scroll inside their card on small screens, so pages never scroll sideways (an end-to-end test checks this at 390, 820 and 1440 px).

## Components

| Component | File | Notes |
|---|---|---|
| `Card`, `CardHeader`, `CardBody` | `components/ui/card.tsx` | Header: optional eyebrow, title, one-line description, optional action |
| `Stat` | `components/ui/stat.tsx` | KPI: label, value, unit, detail, optional badge. A named `group`, so assistive technology and tests find it by label |
| `Badge`, `DatasetBadge` | `components/ui/badge.tsx` | Tones: neutral, gold, green, red, blue, amber |
| `describeEstimate`, `LimitedSampleBadge` | `components/estimate.tsx` | Turns an API `Estimate` into value + detail; shows an interval only when `status` is `ok` |
| `SeasonFilter`, `FilterPills` | `components/season-filter.tsx`, `filter-pills.tsx` | Plain links: filters live in the URL, are shareable, and need no client JavaScript |
| `CoverageStrip` | `components/coverage-strip.tsx` | One cell per season, from the first with data to the current one, with seasons that have no data hatched |
| `DataQualityNotes` | `components/data-quality.tsx` | Amber note with the stored and reported values and the evidence file |
| `EmptyState`, `ApiErrorState`, `Skeleton` | `components/ui/states.tsx` | Every page has a skeleton (`loading.tsx`), an inline API error state and a not-found page |
| `Table`, `Th`, `Td` | `components/ui/table.tsx` | Hairline rows, small-caps headers, numeric cells right-aligned |

## Charts (Recharts)

- **Shared kit:** `components/charts/chart-kit.tsx`.
- **Grid and axes:** horizontal grid lines only, at 5% white. Axis text 11 px `text-faint`, with no axis lines.
- **Lines and bars:**
  - UC Davis is gold, the field is slate.
  - Lines are straight: events are discrete, so no smoothing.
  - No animation.
- **Gaps:** seasons without data break the line and get a dashed marker with the season range (for example `23–24`, `25–27`).
- **Inverted axes:** charts of strokes or score to par are inverted (lower is better), and the caption says so.
- **Tooltips:** a dark glass card listing every value with its label, plus a footnote when the figure is a proxy or comes from round totals.
- **Table alternatives:** every chart sits next to the same data in table form.

## Motion

Only a 420 ms fade-and-rise when a page's content appears, and colour transitions on hover. Both respect `prefers-reduced-motion`.

## Writing

- **Plain statements:** "Finish percentile per event: 100% = won, 0% = last."
- **Name proxies:** "Team-score proxy … Not a true field scoring average."
- **Missing data:** shown with "—", "No data for this season", or "Shown as missing, not as zero". Never a fabricated placeholder value.
