import { aspectRatio, dragRect, effectiveCrop, fitRect, toOriented, toOriginal } from './geometry';

const W = 3000;
const H = 4000;
const pxRatio = (r: { w: number; h: number }) => (r.w * W) / (r.h * H);

describe('géométrie du recadrage', () => {
  it('donne le rapport de chaque format', () => {
    expect(aspectRatio('4:5', W, H)).toBeCloseTo(0.8);
    expect(aspectRatio('9:16', W, H)).toBeCloseTo(0.5625);
    expect(aspectRatio('original', W, H)).toBeCloseTo(0.75);
    expect(aspectRatio('libre', W, H)).toBeNull();
  });

  it('centre le plus grand cadre au bon format', () => {
    const r = fitRect(1, { x: 0, y: 0, w: 1, h: 1 }, W, H);
    expect(pxRatio(r)).toBeCloseTo(1);
    expect(r.w).toBeCloseTo(1);
    expect(r.y).toBeCloseTo((1 - r.h) / 2);
  });

  it('applique le format même sans cadre enregistré (comme le moteur Python)', () => {
    const r = effectiveCrop(null, '9:16', W, H);
    expect(pxRatio(r)).toBeCloseTo(9 / 16);
  });

  it('garde le rapport en tirant un coin, sans sortir de l’image', () => {
    const start = effectiveCrop(null, '4:5', W, H);
    const r = dragRect(start, 'se', -0.2, -0.1, 0.8, W, H);
    expect(pxRatio(r)).toBeCloseTo(0.8);
    expect(r.x).toBeCloseTo(start.x); // coin opposé fixe
    expect(r.y).toBeCloseTo(start.y);
    const big = dragRect(start, 'se', 5, 5, 0.8, W, H);
    expect(big.x + big.w).toBeLessThanOrEqual(1.0000001);
    expect(big.y + big.h).toBeLessThanOrEqual(1.0000001);
  });

  it('déplace le cadre en le gardant dans l’image', () => {
    const start = { x: 0.1, y: 0.1, w: 0.5, h: 0.5 };
    const r = dragRect(start, 'move', 0.9, -0.9, null, W, H);
    expect(r).toEqual({ x: 0.5, y: 0, w: 0.5, h: 0.5 });
  });

  it('recadrage libre : la poignée nw redimensionne librement', () => {
    const r = dragRect({ x: 0.2, y: 0.2, w: 0.6, h: 0.6 }, 'nw', 0.1, 0.2, null, W, H);
    expect(r.x).toBeCloseTo(0.3);
    expect(r.y).toBeCloseTo(0.4);
    expect(r.w).toBeCloseTo(0.5);
    expect(r.h).toBeCloseTo(0.4);
  });
});

describe('points original <-> orienté', () => {
  const cases = [
    { angle: 0, quarter_turns: 0, flip_h: false },
    { angle: 0, quarter_turns: 1, flip_h: false },
    { angle: 0, quarter_turns: 3, flip_h: true },
    { angle: 7.5, quarter_turns: 2, flip_h: true },
    { angle: -12, quarter_turns: 1, flip_h: false },
  ];
  for (const g of cases) {
    it(`aller-retour ${JSON.stringify(g)}`, () => {
      const [w, h] = [1200, 800];
      const [ow, oh] = g.quarter_turns % 2 ? [h, w] : [w, h];
      const [u, v] = toOriented(0.3, 0.7, g, w, h);
      const [x, y] = toOriginal(u, v, g, ow, oh);
      expect(x).toBeCloseTo(0.3, 6);
      expect(y).toBeCloseTo(0.7, 6);
    });
  }

  it('identique au moteur Python (pipeline.oriented_point)', () => {
    const [u, v] = toOriented(0.3, 0.7, { angle: 7.5, quarter_turns: 2, flip_h: true }, 1200, 800);
    expect(u).toBeCloseTo(0.285247, 5);
    expect(v).toBeCloseTo(0.218095, 5);
  });

  it('quart de tour horaire : le coin haut-gauche passe en haut à droite', () => {
    const [u, v] = toOriented(0, 0, { angle: 0, quarter_turns: 1, flip_h: false }, 1200, 800);
    expect(u).toBeCloseTo(1);
    expect(v).toBeCloseTo(0);
  });
});
