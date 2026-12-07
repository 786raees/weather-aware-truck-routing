import type {
  CustomLayerInterface,
  CustomRenderMethodInput,
  Map as MapLibreMap,
} from 'maplibre-gl';
import { tokens } from '../../design/tokens';
import { cubicBezier } from './easing';
import { paletteFromTokens, parseHexColor } from './palette';
import { FRAGMENT_SHADER, VERTEX_SHADER } from './shaders';
import { HEAT_VARIABLES, type DecodedHeatmap, type HeatVariable } from './types';

export const HEAT_LAYER_ID = 'heat';

const ease = cubicBezier(tokens.easing.standard);
const [markRed, markGreen, markBlue] = parseHexColor(tokens.color.surface).map((v) => v / 255);

const UNIFORMS = [
  'uMatrix',
  'uLevels',
  'uPalette',
  'uGrid',
  'uSize',
  'uHour',
  'uHourPrev',
  'uMix',
  'uChannel',
  'uOpacity',
  'uBlend',
  'uHatch',
  'uMark',
  'uMarkColour',
  'uViewport',
] as const;
type UniformName = (typeof UNIFORMS)[number];

interface Gpu {
  readonly gl: WebGL2RenderingContext;
  readonly program: WebGLProgram;
  readonly vao: WebGLVertexArrayObject;
  readonly vertices: WebGLBuffer;
  readonly edges: WebGLBuffer;
  readonly indices: WebGLBuffer;
  readonly levels: WebGLTexture;
  readonly palette: WebGLTexture;
  readonly uniforms: Record<UniformName, WebGLUniformLocation | null>;
}

export interface HeatmapLayerOptions {
  readonly opacity?: number;
  readonly fadeMs?: number;
  /** Whether hour changes skip the cross-fade (rule.md §11). */
  readonly reducedMotion?: () => boolean;
  readonly now?: () => number;
}

function compile(gl: WebGL2RenderingContext, type: GLenum, source: string): WebGLShader {
  const shader = gl.createShader(type);
  if (!shader) throw new Error('heatmap: cannot create a shader');
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    throw new Error(`heatmap shader: ${gl.getShaderInfoLog(shader) ?? 'compile failed'}`);
  }
  return shader;
}

function linkProgram(gl: WebGL2RenderingContext): WebGLProgram {
  const program = gl.createProgram();
  const vertexShader = compile(gl, gl.VERTEX_SHADER, VERTEX_SHADER);
  const fragmentShader = compile(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
  gl.attachShader(program, vertexShader);
  gl.attachShader(program, fragmentShader);
  gl.linkProgram(program);
  gl.deleteShader(vertexShader);
  gl.deleteShader(fragmentShader);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    throw new Error(`heatmap program: ${gl.getProgramInfoLog(program) ?? 'link failed'}`);
  }
  return program;
}

function createGpu(gl: WebGL2RenderingContext, program: WebGLProgram): Gpu {
  const vao = gl.createVertexArray();
  const vertices = gl.createBuffer();
  const edges = gl.createBuffer();
  const indices = gl.createBuffer();
  gl.bindVertexArray(vao);
  for (const [buffer, name, size] of [
    [vertices, 'aPosition', 2],
    [edges, 'aEdge', 3],
  ] as const) {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    const location = gl.getAttribLocation(program, name);
    gl.enableVertexAttribArray(location);
    gl.vertexAttribPointer(location, size, gl.FLOAT, false, 0, 0);
  }
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indices);
  gl.bindVertexArray(null);

  const texture = (target: GLenum): WebGLTexture => {
    const t = gl.createTexture();
    gl.bindTexture(target, t);
    // Integer textures cannot be filtered; the shader blends with texelFetch instead.
    gl.texParameteri(target, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(target, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(target, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(target, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return t;
  };
  const levels = texture(gl.TEXTURE_2D_ARRAY);
  const palette = texture(gl.TEXTURE_2D);
  const colours = paletteFromTokens();
  gl.texImage2D(
    gl.TEXTURE_2D,
    0,
    gl.RGBA8,
    colours.length / 4,
    1,
    0,
    gl.RGBA,
    gl.UNSIGNED_BYTE,
    colours,
  );

  const uniforms = Object.fromEntries(
    UNIFORMS.map((name) => [name, gl.getUniformLocation(program, name)]),
  ) as Record<UniformName, WebGLUniformLocation | null>;
  return { gl, program, vao, vertices, edges, indices, levels, palette, uniforms };
}

function deleteGpu({ gl, program, vao, vertices, edges, indices, levels, palette }: Gpu): void {
  gl.deleteProgram(program);
  gl.deleteVertexArray(vao);
  gl.deleteBuffer(vertices);
  gl.deleteBuffer(edges);
  gl.deleteBuffer(indices);
  gl.deleteTexture(levels);
  gl.deleteTexture(palette);
}

/**
 * The corridor heatmap as a MapLibre custom WebGL2 layer (ARCHITECTURE §4.4, ADR-06). It is
 * added once; every setter only changes a field and asks for a repaint, so an hour change
 * costs no allocation, no network request and no style change.
 */
export class HeatmapLayer implements CustomLayerInterface {
  readonly id = HEAT_LAYER_ID;
  readonly type = 'custom';
  readonly renderingMode = '2d';

  private map: MapLibreMap | null = null;
  private linked: { gl: WebGL2RenderingContext; program: WebGLProgram } | null = null;
  private gpu: Gpu | null = null;
  private data: DecodedHeatmap | null = null;
  private uploaded = false;
  private hour = 0;
  private hourPrev = 0;
  private fadeStart = Number.NEGATIVE_INFINITY;
  private lastHourAt = Number.NEGATIVE_INFINITY;
  private channel = 0;
  private visible = true;
  private opacity: number;
  private readonly matrix = new Float32Array(16); // reused: a frame allocates nothing
  private readonly fadeMs: number;
  private readonly reducedMotion: () => boolean;
  private readonly now: () => number;

  constructor(options: HeatmapLayerOptions = {}) {
    this.opacity = options.opacity ?? 1;
    this.fadeMs = options.fadeMs ?? tokens.mapLayer.heatFadeMs;
    this.now = options.now ?? (() => performance.now());
    this.reducedMotion = options.reducedMotion ?? reducedMotionQuery();
  }

  onAdd(map: MapLibreMap, gl: WebGL2RenderingContext): void {
    this.map = map;
    map.on('webglcontextrestored', this.forgetGpu);
    // Link now, while the map loads: linking blocks the main thread for tens of ms on
    // some GPUs, which must not happen when the first heatmap arrives (STORY-11 AC 7).
    // Linking touches no state MapLibre tracks; buffers and textures wait for render().
    this.linked = { gl, program: linkProgram(gl) };
  }

  onRemove(map: MapLibreMap): void {
    map.off('webglcontextrestored', this.forgetGpu);
    if (this.gpu && !this.gpu.gl.isContextLost()) deleteGpu(this.gpu);
    if (this.linked && !this.linked.gl.isContextLost())
      this.linked.gl.deleteProgram(this.linked.program);
    this.forgetGpu();
    this.map = null;
  }

  /** A new heatmap response; the GPU upload happens in the next frame. */
  setData(data: DecodedHeatmap): void {
    this.data = data;
    this.uploaded = false;
    this.hour = Math.min(this.hour, data.hourCount - 1);
    this.hourPrev = this.hour;
    this.fadeStart = Number.NEGATIVE_INFINITY;
    this.repaint();
  }

  /**
   * Shows hour `hour` (0 = departure). A single step (a key, Play) cross-fades; an hour that
   * arrives within a fade of the last one (a slider drag) switches at once, so the field
   * tracks the thumb. Reduced motion always switches at once. An hour that is not a finite
   * number (NaN, ±Infinity) is ignored.
   */
  setHour(hour: number): void {
    if (!Number.isFinite(hour)) return;
    const last = (this.data?.hourCount ?? Number.POSITIVE_INFINITY) - 1;
    const next = Math.max(0, Math.min(Math.round(hour), last));
    if (next === this.hour) return;
    this.hourPrev = this.hour;
    this.hour = next;
    const now = this.now();
    const rapid = now - this.lastHourAt < this.fadeMs;
    this.lastHourAt = now;
    this.fadeStart = rapid || this.reducedMotion() ? Number.NEGATIVE_INFINITY : now;
    this.repaint();
  }

  setVariable(variable: HeatVariable): void {
    this.channel = HEAT_VARIABLES.indexOf(variable);
    this.repaint();
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.repaint();
  }

  /** Scales every level's field opacity (`tokens.mapLayer.heatOpacity`), 0…1. */
  setOpacity(opacity: number): void {
    this.opacity = Math.max(0, Math.min(opacity, 1));
    this.repaint();
  }

  render(gl: WebGL2RenderingContext, args: CustomRenderMethodInput): void {
    const data = this.data;
    if (!this.visible || !data || data.indices.length === 0) return;
    if (this.gpu?.gl !== gl) {
      const program = this.linked?.gl === gl ? this.linked.program : linkProgram(gl);
      this.gpu = createGpu(gl, program);
      this.linked = null;
      this.uploaded = false;
    }
    const gpu = this.gpu;
    if (!this.uploaded) this.upload(gpu, data);

    const { lattice } = data;
    const u = gpu.uniforms;
    const progress = Math.min(1, (this.now() - this.fadeStart) / this.fadeMs);
    const pixelRatio = this.map?.getPixelRatio() ?? 1;
    gl.useProgram(gpu.program);
    // mainMatrix takes Web Mercator 0…1 (modelViewProjectionMatrix takes world pixels).
    this.matrix.set(args.defaultProjectionData.mainMatrix);
    gl.uniformMatrix4fv(u.uMatrix, false, this.matrix);
    gl.uniform3f(
      u.uGrid,
      lattice.lon0 + lattice.j_min * lattice.step_deg,
      lattice.lat0 + lattice.i_min * lattice.step_deg,
      lattice.step_deg,
    );
    gl.uniform2i(u.uSize, lattice.cols, lattice.rows);
    gl.uniform1i(u.uHour, this.hour);
    gl.uniform1i(u.uHourPrev, this.hourPrev);
    gl.uniform1f(u.uMix, ease(progress));
    gl.uniform1i(u.uChannel, this.channel);
    gl.uniform1f(u.uOpacity, this.opacity);
    gl.uniform1f(u.uBlend, tokens.mapLayer.heatBlendHalfWidth);
    gl.uniform2f(u.uViewport, gl.drawingBufferWidth, gl.drawingBufferHeight);
    gl.uniform3f(
      u.uHatch,
      tokens.mapLayer.hatchPeriodPx * pixelRatio,
      tokens.mapLayer.hatchWidthPx * pixelRatio,
      tokens.mapLayer.hatchGapAlpha,
    );
    gl.uniform3f(
      u.uMark,
      tokens.mapLayer.noTravelMarkPeriodPx * pixelRatio,
      tokens.mapLayer.noTravelMarkRadiusPx * pixelRatio,
      tokens.mapLayer.noTravelMarkStrength,
    );
    gl.uniform3f(u.uMarkColour, markRed ?? 1, markGreen ?? 1, markBlue ?? 1);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, gpu.levels);
    gl.uniform1i(u.uLevels, 0);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, gpu.palette);
    gl.uniform1i(u.uPalette, 1);
    gl.bindVertexArray(gpu.vao);
    gl.drawElements(gl.TRIANGLES, data.indices.length, gl.UNSIGNED_INT, 0);
    gl.bindVertexArray(null);

    if (progress < 1) this.repaint();
  }

  /** Runs inside `render`, where MapLibre has reset the pixel-store state it tracks. */
  private upload(gpu: Gpu, data: DecodedHeatmap): void {
    const { gl } = gpu;
    const { rows, cols } = data.lattice;
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, gpu.levels);
    gl.texImage3D(
      gl.TEXTURE_2D_ARRAY,
      0,
      gl.RGBA8UI,
      cols,
      rows,
      data.hourCount,
      0,
      gl.RGBA_INTEGER,
      gl.UNSIGNED_BYTE,
      data.texture,
    );
    gl.bindBuffer(gl.ARRAY_BUFFER, gpu.vertices);
    gl.bufferData(gl.ARRAY_BUFFER, data.vertices, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, gpu.edges);
    gl.bufferData(gl.ARRAY_BUFFER, data.edges, gl.STATIC_DRAW);
    gl.bindVertexArray(gpu.vao);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gpu.indices);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, data.indices, gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    this.uploaded = true;
  }

  private repaint(): void {
    this.map?.triggerRepaint();
  }

  // After a context loss the old handles are dead; the next frame builds new ones.
  private readonly forgetGpu = (): void => {
    this.gpu = null;
    this.linked = null;
    this.uploaded = false;
  };
}

function reducedMotionQuery(): () => boolean {
  const query = window.matchMedia('(prefers-reduced-motion: reduce)');
  return () => query.matches;
}
