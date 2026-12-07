/// <reference types="node" />
import { describe, expect, test } from 'vitest';
import { decodeBase64, readInt16LE, readUint16LE } from './base64';
import { fixtures } from './testing';

// Node's Buffer is the independent oracle for the browser-side decoders.
const oracle = (text: string) => Buffer.from(text, 'base64');

describe('base64 decoders against the reference fixture', () => {
  const { nodes, levels, values } = fixtures.reference;

  test('Uint8 levels match byte for byte', () => {
    expect(decodeBase64(levels)).toEqual(new Uint8Array(oracle(levels)));
  });

  test('Uint16 LE nodes match', () => {
    const bytes = oracle(nodes);
    const expected = Array.from({ length: bytes.length / 2 }, (_, k) => bytes.readUInt16LE(2 * k));
    expect(Array.from(readUint16LE(decodeBase64(nodes)))).toEqual(expected);
    expect(expected).toHaveLength(165);
  });

  test('Int16 LE values match, including the missing marker', () => {
    const bytes = oracle(values);
    const expected = Array.from({ length: bytes.length / 2 }, (_, k) => bytes.readInt16LE(2 * k));
    const decoded = Array.from(readInt16LE(decodeBase64(values)));
    expect(decoded).toEqual(expected);
    expect(decoded).toContain(-32768);
  });
});

describe('byte order and edges', () => {
  test('reads little-endian words', () => {
    const bytes = new Uint8Array([0x01, 0x02, 0xff, 0xff, 0x00, 0x80, 0xff, 0x7f]);
    expect(Array.from(readUint16LE(bytes))).toEqual([0x0201, 0xffff, 0x8000, 0x7fff]);
    expect(Array.from(readInt16LE(bytes))).toEqual([0x0201, -1, -32768, 32767]);
  });

  test('reads a view that does not start at its buffer start', () => {
    const view = new Uint8Array([9, 0x34, 0x12]).subarray(1);
    expect(Array.from(readUint16LE(view))).toEqual([0x1234]);
  });

  test('rejects an odd byte count', () => {
    expect(() => readUint16LE(new Uint8Array(3))).toThrow(/odd byte count/);
    expect(() => readInt16LE(new Uint8Array(1))).toThrow(/odd byte count/);
  });

  test('decodes the empty string', () => {
    expect(decodeBase64('')).toEqual(new Uint8Array(0));
  });
});
