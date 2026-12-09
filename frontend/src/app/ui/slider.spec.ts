import { describe, expect, it } from 'vitest';
import { DRAG_GAIN, FINE_GAIN, clampStep, dragValue, parseValue } from './slider';

describe('curseur', () => {
  const opts = { min: -4, max: 4, step: 0.01, fine: false };

  it('un petit glissement ne fait pas sauter la valeur', () => {
    // 10 px sur un curseur de 260 px : moins de 0,2 IL (la plage fait 8 IL)
    const v = dragValue(0, 10, 260, opts);
    expect(v).toBeCloseTo((10 / 260) * 8 * DRAG_GAIN, 2);
    expect(Math.abs(v)).toBeLessThan(0.2);
  });

  it('le mode précis (⌥) est 10 fois plus fin', () => {
    const normal = dragValue(0, 50, 260, opts);
    const fine = dragValue(0, 50, 260, { ...opts, fine: true });
    expect(FINE_GAIN * 10).toBeCloseTo(DRAG_GAIN);
    expect(fine).toBeCloseTo(normal / 10, 2);
  });

  it('reste dans les bornes et respecte le pas', () => {
    expect(dragValue(0, 10_000, 260, opts)).toBe(4);
    expect(dragValue(0, -10_000, 260, opts)).toBe(-4);
    expect(clampStep(12.34, -100, 100, 1)).toBe(12);
    expect(clampStep(0.123, -4, 4, 0.01)).toBe(0.12);
  });

  it('accepte une valeur tapée avec virgule ou signe', () => {
    expect(parseValue('1,5')).toBe(1.5);
    expect(parseValue('+12')).toBe(12);
    expect(parseValue(' -0.3 ')).toBe(-0.3);
    expect(parseValue('abc')).toBeNull();
  });
});
