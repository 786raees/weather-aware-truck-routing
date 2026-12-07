// GLSL ES 3.00 for the heatmap layer (ARCHITECTURE §4.4 step 3).

export const VERTEX_SHADER = `#version 300 es
uniform mat4 uMatrix;
uniform vec2 uViewport; // drawing buffer size in device pixels
in vec2 aPosition;      // Web Mercator, 0…1 world units
in vec3 aEdge;          // outward normal (Mercator) and coverage: (0, 0, 1) in the fill
out vec2 vMercator;
out float vCoverage;
void main() {
  vMercator = aPosition;
  vCoverage = aEdge.z;
  gl_Position = uMatrix * vec4(aPosition, 0.0, 1.0);
  // The fringe's outer vertices move one device pixel out along the edge's normal on screen,
  // so the corridor edge fades over a pixel instead of stair-stepping (no MSAA needed).
  vec2 normal = (uMatrix * vec4(aEdge.xy, 0.0, 0.0)).xy * uViewport;
  if (dot(normal, normal) > 0.0) {
    gl_Position.xy += normalize(normal) * 2.0 / uViewport * gl_Position.w;
  }
}
`;

export const FRAGMENT_SHADER = `#version 300 es
precision highp float;
precision highp int;
precision highp usampler2DArray;

uniform usampler2DArray uLevels; // [hour] layers of rows × cols texels, RGBA = overall/wind/rain/snow
uniform sampler2D uPalette;      // 6 × 1: levels 0…4, then UNKNOWN
uniform vec3 uGrid;              // lon and lat of texel (0, 0), lattice step in degrees
uniform ivec2 uSize;             // cols, rows
uniform int uHour;
uniform int uHourPrev;
uniform float uMix;              // cross-fade from uHourPrev (0) to uHour (1)
uniform int uChannel;
uniform float uOpacity;
uniform float uBlend;            // half-width of the transition between nodes, in cells
uniform vec3 uHatch;             // period and stripe width in device pixels, gap alpha
uniform vec3 uMark;              // No Travel dots: period and radius in device pixels, strength
uniform vec3 uMarkColour;        // the dots' colour (the surface token), 0…1

in vec2 vMercator;
in float vCoverage;
out vec4 fragColor;

const float PI = 3.141592653589793;
const uint NO_TRAVEL = 4u;
const uint UNKNOWN = 5u;
const uint NO_NODE = 255u;

uint levelAt(ivec2 cell, int hour) {
  if (any(lessThan(cell, ivec2(0))) || any(greaterThanEqual(cell, uSize))) return NO_NODE;
  return texelFetch(uLevels, ivec3(cell, hour), 0)[uChannel];
}

// Palette colour (alpha = the level's field opacity), premultiplied as MapLibre's blending expects.
vec4 paletteColour(uint level) {
  vec4 c = texelFetch(uPalette, ivec2(int(level), 0), 0);
  return vec4(c.rgb * c.a, c.a);
}

// A node's weight at offset o (in cells) from the fragment: 1 within 0.5 - uBlend cell of it,
// 0 from 0.5 + uBlend. The distance is rounded (the cube root of |o.x|^3 + |o.y|^3), so its
// iso-lines are round: a lone node draws a soft rounded patch, not a rectangle with blurred
// sides, and a row of them has round ends.
float nodeWeight(vec2 o) {
  vec2 a = abs(o);
  float d = pow(max(a.x * a.x * a.x + a.y * a.y * a.y, 1e-9), 1.0 / 3.0);
  return 1.0 - smoothstep(0.5 - uBlend, 0.5 + uBlend, d);
}

// Each node's cell shows its own level's exact colour (FR-19: the colours mean what the
// checkpoint colours mean, and match the nearest-node hover): within 0.5 - uBlend cell of a
// node no other node has weight. Further out the four nearest nodes' colours blend, never
// their levels, by their normalised weights, so the field has no hard steps at zoom 5-8 and
// no invented in-between class; an UNKNOWN node keeps its full hatch through its core. Nodes
// outside the corridor's lattice do not count: the field ends at the corridor edge with the
// colours of the nodes inside it. Colours are premultiplied, as MapLibre's blending expects.
// A No Travel node's colour carries its dots (mark: 0 between dots, up to uMark.z on one),
// only where that node has at least half the weight, so they never mark a neighbour's cell.
vec4 colourAt(vec2 grid, int hour, vec4 hatch, float mark) {
  vec2 base = floor(grid);
  ivec2 cell = ivec2(base);
  uint levels[4];
  float w[4];
  float weight = 0.0;
  for (int k = 0; k < 4; k++) {
    ivec2 step = ivec2(k & 1, k >> 1);
    levels[k] = levelAt(cell + step, hour);
    w[k] = levels[k] == NO_NODE ? 0.0 : nodeWeight(grid - base - vec2(step));
    weight += w[k];
  }
  if (weight <= 0.0) return hatch;
  vec4 sum = vec4(0.0);
  for (int k = 0; k < 4; k++) {
    if (w[k] <= 0.0) continue;
    vec4 c = levels[k] >= UNKNOWN ? hatch : paletteColour(levels[k]);
    if (levels[k] == NO_TRAVEL) {
      c.rgb = mix(c.rgb, uMarkColour * c.a, mark * smoothstep(0.5, 0.8, w[k] / weight));
    }
    sum += w[k] * c;
  }
  return sum / weight;
}

void main() {
  float lon = vMercator.x * 360.0 - 180.0;
  float lat = degrees(atan(sinh(PI * (1.0 - 2.0 * vMercator.y))));
  vec2 grid = (vec2(lon, lat) - uGrid.xy) / uGrid.z;

  // UNKNOWN / no data: diagonal stripes fixed to the screen, never a risk colour.
  float d = abs(mod(gl_FragCoord.x + gl_FragCoord.y, uHatch.x) - 0.5 * uHatch.x);
  float stripe = 1.0 - smoothstep(0.5 * uHatch.y - 0.5, 0.5 * uHatch.y + 0.5, d);
  vec4 hatch = paletteColour(UNKNOWN) * mix(uHatch.z, 1.0, stripe);
  // No Travel: sparse round dots fixed to the screen, so the worst level is not told by hue
  // alone; they lighten the colour toward the surface and never read as stripes.
  vec2 cellPx = mod(gl_FragCoord.xy, uMark.x) - 0.5 * uMark.x;
  float mark = uMark.z * (1.0 - smoothstep(uMark.y - 0.5, uMark.y + 0.5, length(cellPx)));

  vec4 colour = colourAt(grid, uHour, hatch, mark);
  if (uMix < 1.0) colour = mix(colourAt(grid, uHourPrev, hatch, mark), colour, uMix);
  fragColor = colour * uOpacity * vCoverage;
}
`;
