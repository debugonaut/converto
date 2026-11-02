import test from 'node:test';
import assert from 'node:assert/strict';
import { scanPixels } from '../src/scan.js';

test('scan flattens transparent paper to white and thresholds the whole image', () => {
  const input = new Uint8ClampedArray([0,0,0,0, 90,90,90,255, 220,220,220,255]);
  assert.deepEqual([...scanPixels(input,{ mode:'bw' })], [255,255,255,255, 0,0,0,255, 255,255,255,255]);
});
test('scan brightness and contrast change actual pixel values', () => {
  const input = new Uint8ClampedArray([100,100,100,255]);
  assert.deepEqual([...scanPixels(input,{ contrast:2, brightness:.1, mode:'color' })], [98,98,98,255]);
  assert.throws(() => scanPixels(input,{ contrast:NaN }), /Invalid scan/);
});
