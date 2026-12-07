/**
 * Map and heatmap values the shared tokens module does not define yet: named numbers only.
 * Every colour the map draws comes from src/design/tokens.ts (risk scale, text, surface).
 * TODO(STORY-11): merged into tokens.ts when STORY-11 rebases onto STORY-12.
 */
export const mapTokens = {
  /** Heatmap field opacity over the muted basemap, per level: worse levels weigh more, so
   * the field's strength follows the risk. UNKNOWN's hatch sits mid-range. */
  heatOpacity: { low: 0.5, moderate: 0.6, high: 0.7, severe: 0.82, noTravel: 0.9, unknown: 0.62 },
  /** Half-width, in lattice cells, of the colour transition around the midline between two
   * nodes: wide enough that a lone node reads as a soft patch, not a block, at zoom 5–8.
   * Each cell's core (±0.15 cell) shows its node's exact level colour, and its centre half
   * stays within ΔE 5 of it (FR-19). */
  heatBlendHalfWidth: 0.35,
  /** Heatmap hour cross-fade (PRD §4.4: at most 150 ms). */
  heatFadeMs: 150,
  /** UNKNOWN/no-data hatch: stripe period and stripe width in CSS pixels, and the alpha of
   * the gaps between stripes, so the area still reads as covered but not as a risk colour. */
  hatchPeriodPx: 7,
  hatchWidthPx: 2,
  hatchGapAlpha: 0.18,
  /** No Travel cells carry sparse round dots, so the worst level is not told by hue alone
   * (no legend repeats it): dot period and radius in CSS pixels, and how far a dot moves the
   * No Travel colour toward the surface colour. */
  noTravelMarkPeriodPx: 10,
  noTravelMarkRadiusPx: 1.5,
  noTravelMarkStrength: 0.3,
  /** Placeholder route line on the dev harness (STORY-15 draws the real routes). */
  routeWidthPx: 3,
  routeCasingWidthPx: 6,
  /** Space kept between the fitted corridor and the map's edges or the floating panel. */
  fitPaddingPx: 48,
} as const;
