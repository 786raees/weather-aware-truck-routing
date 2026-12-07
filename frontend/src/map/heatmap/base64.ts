/** Bytes of a standard base64 string. */
export function decodeBase64(text: string): Uint8Array {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let k = 0; k < binary.length; k++) bytes[k] = binary.charCodeAt(k);
  return bytes;
}

function evenLength(bytes: Uint8Array, kind: string): number {
  if (bytes.length % 2 !== 0) throw new Error(`${kind} data has an odd byte count`);
  return bytes.length / 2;
}

/** Little-endian Uint16 values; DataView keeps it correct on any host byte order. */
export function readUint16LE(bytes: Uint8Array): Uint16Array {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const out = new Uint16Array(evenLength(bytes, 'Uint16'));
  for (let k = 0; k < out.length; k++) out[k] = view.getUint16(2 * k, true);
  return out;
}

/** Little-endian Int16 values. */
export function readInt16LE(bytes: Uint8Array): Int16Array {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const out = new Int16Array(evenLength(bytes, 'Int16'));
  for (let k = 0; k < out.length; k++) out[k] = view.getInt16(2 * k, true);
  return out;
}
