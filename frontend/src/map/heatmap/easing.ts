/** A CSS `cubic-bezier(x1, y1, x2, y2)` timing function (a motion token) as f(t), t in 0…1. */
export function cubicBezier(css: string): (t: number) => number {
  const points = /^cubic-bezier\(([^)]*)\)$/.exec(css.trim())?.[1]?.split(',').map(Number) ?? [];
  const [x1 = NaN, y1 = NaN, x2 = NaN, y2 = NaN] = points;
  if (
    points.length !== 4 ||
    ![y1, y2].every(Number.isFinite) ||
    !(x1 >= 0 && x1 <= 1 && x2 >= 0 && x2 <= 1)
  )
    throw new Error(`not a CSS cubic-bezier timing function: ${css}`);
  // One coordinate of the curve from (0, 0) to (1, 1) at parameter s.
  const at = (a: number, b: number, s: number) =>
    3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s ** 3;
  return (t) => {
    if (t <= 0) return 0;
    if (t >= 1) return 1;
    // x(s) rises monotonically when x1 and x2 are in 0…1, so bisect for x(s) = t.
    let [lo, hi] = [0, 1];
    for (let k = 0; k < 30; k++) {
      const mid = (lo + hi) / 2;
      if (at(x1, x2, mid) < t) lo = mid;
      else hi = mid;
    }
    return at(y1, y2, (lo + hi) / 2);
  };
}
