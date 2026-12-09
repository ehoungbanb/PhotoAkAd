import { describe, expect, it } from 'vitest';
import { computeHistogram } from './histogram';

describe('histogramme', () => {
  it('compte les canaux et les pixels écrêtés', () => {
    const px = new Uint8ClampedArray([255, 255, 255, 255, 0, 0, 0, 255, 128, 64, 32, 255, 128, 64, 32, 255]);
    const h = computeHistogram(px, 64);
    expect(h.r.reduce((a, b) => a + b)).toBe(4);
    expect(h.r[32]).toBe(2);
    expect(h.g[16]).toBe(2);
    expect(h.clipHigh).toBeCloseTo(0.25);
    expect(h.clipLow).toBeCloseTo(0.25);
  });
});
