import { expect, test } from 'vitest';
import { formatLoad, LOAD_ERROR, parseLoad } from './load';

test.each([
  ['42,000', 42000],
  ['42000', 42000],
  [' 42000 ', 42000],
  ['0', 0],
  ['80,000', 80000],
  ['80000', 80000],
  ['999', 999],
  ['1,000', 1000],
])('"%s" is %d lb (AC 10)', (text, lb) => {
  expect(parseLoad(text)).toBe(lb);
});

test.each([
  '80001',
  '80,001',
  '-1',
  '4.5',
  '',
  ' ',
  '42,00',
  '4,20,00',
  '42 000',
  '1e4',
  'abc',
  '42000lb',
])('"%s" is rejected (AC 10)', (text) => {
  expect(parseLoad(text)).toBeNull();
});

test('the error names the bounds', () => {
  expect(LOAD_ERROR).toBe('Enter whole pounds from 0 to 80,000 lb.');
});

test('a valid weight is shown grouped', () => {
  expect(formatLoad(42000)).toBe('42,000');
});
