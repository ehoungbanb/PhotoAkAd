import { describe, expect, it } from 'vitest';
import { monotoneCurve } from './curve';

describe('courbe', () => {
  it('identité sans point intermédiaire', () => {
    const c = monotoneCurve([[0, 0], [1, 1]], 11);
    c.forEach((v, i) => expect(v).toBeCloseTo(i / 10, 5));
  });

  it('passe par ses points et ne redescend jamais', () => {
    const pts: [number, number][] = [[0, 0], [0.25, 0.4], [0.5, 0.45], [0.75, 0.9], [1, 1]];
    const c = monotoneCurve(pts, 101);
    expect(c[25]).toBeCloseTo(0.4, 2);
    expect(c[75]).toBeCloseTo(0.9, 2);
    for (let i = 1; i < c.length; i++) expect(c[i]).toBeGreaterThanOrEqual(c[i - 1]);
    const inverted = monotoneCurve([[0, 0], [0.3, 0.6], [0.35, 0.4], [1, 1]], 101);
    for (let i = 1; i < inverted.length; i++) expect(inverted[i]).toBeGreaterThanOrEqual(inverted[i - 1]);
  });
});
