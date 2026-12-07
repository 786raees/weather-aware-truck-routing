/**
 * Map and heatmap values the shared tokens module does not define yet: named numbers only.
 * Every colour the map draws comes from src/design/tokens.ts (risk scale, text, surface).
 * TODO(STORY-12): move these into src/design/tokens.ts, which STORY-12 owns. STORY-11 does
 * not edit that file, so it does not do the move.
 */
export const mapTokens = {
  /** Heatmap field opacity over the muted basemap, per level: worse levels weigh more, so
   * the field's strength follows the risk. UNKNOWN's hatch sits mid-range. Low to High stop
   * at 0.78 so a motorway casing still differs from the land under the tint (OKLab ΔE ≥ 2). */
  heatOpacity: { low: 0.7, moderate: 0.74, high: 0.78, severe: 0.82, noTravel: 0.9, unknown: 0.62 },
  /** Half-width, in lattice cells, of the colour transition around the midline between two
   * nodes: wide enough that a lone node reads as a soft patch, not a block, at zoom 5–8.
   * Each cell's core (±0.17 cell) shows its node's exact level colour, and its centre half
   * stays within ΔE 5 of it (FR-19); 0.35 broke that once Low to High grew more opaque. */
  heatBlendHalfWidth: 0.33,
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
  /** Placeholder route line on the dev harness (STORY-15 draws the real routes): widths in
   * CSS pixels at `routeThinZoom` and below and at `routeFullZoom` and above, linear between.
   * At a whole-trip view a 60 mi corridor is a few pixels wide, so a full-width line and
   * casing would cover its field. */
  routeThinZoom: 3,
  routeFullZoom: 6,
  routeWidthPx: { thin: 1.5, full: 3 },
  routeCasingWidthPx: { thin: 3, full: 6 },
  /** Space kept between the fitted corridor and the map's edges, the floating panel or the
   * attribution. */
  fitPaddingPx: 48,
  /** On a narrow map (MapLibre's compact attribution, ≤ 640 px) the credit shows on load and
   * folds to its (i) button after this long; the OSMF attribution guidelines allow five
   * seconds. */
  attributionCollapseMs: 5000,
} as const;
