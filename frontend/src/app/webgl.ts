/**
 * Whether the browser can create a WebGL2 context, which MapLibre needs (PRD 3.5). Checked
 * before the map chunk loads, so a browser without WebGL never downloads it (S11).
 */
export function hasWebGL2(doc: Document = document): boolean {
  try {
    const gl = doc.createElement('canvas').getContext('webgl2');
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
    return gl != null;
  } catch {
    return false;
  }
}
