// IUGG mean radius in miles, as the backend's haversine_mi, so both agree on "same place".
const EARTH_RADIUS_MI = 6_371_008.8 / 1609.344;

interface Point {
  readonly lat: number;
  readonly lon: number;
}

/** Great-circle distance in miles. */
export function haversineMi(a: Point, b: Point): number {
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad;
  const dLon = (b.lon - a.lon) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_MI * Math.asin(Math.sqrt(h));
}
