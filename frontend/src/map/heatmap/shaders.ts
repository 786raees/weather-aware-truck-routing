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

// Adds one node's premultiplied colour; weight collects the weight of the nodes that exist.
// A No Travel node's colour carries its dots (mark: 0 between dots, up to uMark.z on one), so
// they fade out through the band with the node's own weight.
void addNode(inout vec4 sum, inout float weight, ivec2 cell, int hour, float w, vec4 hatch,
             float mark) {
  uint level = levelAt(cell, hour);
  if (level == NO_NODE) return;
  vec4 c = level >= UNKNOWN ? hatch : paletteColour(level);
  if (level == NO_TRAVEL) c.rgb = mix(c.rgb, uMarkColour * c.a, mark);
  sum += w * c;
  weight += w;
}

// Each node's cell shows its own level's exact colour (FR-19: the colours mean what the
// checkpoint colours mean, and match the nearest-node hover). Only a band of ±uBlend cells
// around the midline between two nodes blends their colours, never their levels, so the
// field has no hard steps at zoom 5–8 and no invented in-between class; an UNKNOWN node
// keeps its full hatch up to that band. Nodes outside the corridor's lattice do not count:
// the field ends at the corridor edge with the colours of the nodes inside it.
vec4 colourAt(vec2 grid, int hour, vec4 hatch, float mark) {
  vec2 base = floor(grid);
  vec2 f = smoothstep(vec2(0.5 - uBlend), vec2(0.5 + uBlend), grid - base);
  ivec2 c = ivec2(base);
  vec4 sum = vec4(0.0);
  float weight = 0.0;
  addNode(sum, weight, c, hour, (1.0 - f.x) * (1.0 - f.y), hatch, mark);
  addNode(sum, weight, c + ivec2(1, 0), hour, f.x * (1.0 - f.y), hatch, mark);
  addNode(sum, weight, c + ivec2(0, 1), hour, (1.0 - f.x) * f.y, hatch, mark);
  addNode(sum, weight, c + ivec2(1, 1), hour, f.x * f.y, hatch, mark);
  return weight > 0.0 ? sum / weight : hatch;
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
