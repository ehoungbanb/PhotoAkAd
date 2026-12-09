import { Aspect, CropRect } from './models';

/** Rapport largeur/hauteur (en pixels) imposé par un format, ou null si libre. */
export function aspectRatio(aspect: Aspect, imgW: number, imgH: number): number | null {
  if (aspect === 'libre') return null;
  if (aspect === 'original') return imgW / imgH;
  const [a, b] = aspect.split(':').map(Number);
  return a / b;
}

export function clampRect(r: CropRect): CropRect {
  const w = Math.min(Math.max(r.w, 0.02), 1);
  const h = Math.min(Math.max(r.h, 0.02), 1);
  return {
    w,
    h,
    x: Math.min(Math.max(r.x, 0), 1 - w),
    y: Math.min(Math.max(r.y, 0), 1 - h),
  };
}

/** Plus grand rectangle au rapport `ratio`, centré dans `inside` (coordonnées normalisées). */
export function fitRect(ratio: number, inside: CropRect, imgW: number, imgH: number): CropRect {
  const pw = inside.w * imgW;
  const ph = inside.h * imgH;
  const [nw, nh] = pw / ph > ratio ? [ph * ratio, ph] : [pw, pw / ratio];
  const cx = (inside.x + inside.w / 2) * imgW;
  const cy = (inside.y + inside.h / 2) * imgH;
  return clampRect({ x: (cx - nw / 2) / imgW, y: (cy - nh / 2) / imgH, w: nw / imgW, h: nh / imgH });
}

/** Le cadre réellement appliqué (même règle que le moteur Python). */
export function effectiveCrop(crop: CropRect | null, aspect: Aspect, imgW: number, imgH: number): CropRect {
  const rect = crop ? clampRect(crop) : { x: 0, y: 0, w: 1, h: 1 };
  const ratio = aspectRatio(aspect, imgW, imgH);
  if (ratio === null) return rect;
  const current = (rect.w * imgW) / (rect.h * imgH);
  if (Math.abs(current - ratio) / ratio < 0.004) return rect;
  return fitRect(ratio, rect, imgW, imgH);
}

export type Handle = 'move' | 'nw' | 'ne' | 'sw' | 'se';

/**
 * Déplace ou redimensionne le cadre. dx, dy en coordonnées normalisées.
 * Si `ratio` est fixé, le coin opposé reste en place et le rapport est conservé.
 */
export function dragRect(
  start: CropRect,
  handle: Handle,
  dx: number,
  dy: number,
  ratio: number | null,
  imgW: number,
  imgH: number,
): CropRect {
  if (handle === 'move') {
    return clampRect({ ...start, x: start.x + dx, y: start.y + dy });
  }
  const left = handle === 'nw' || handle === 'sw';
  const top = handle === 'nw' || handle === 'ne';
  // coin fixe
  const fx = left ? start.x + start.w : start.x;
  const fy = top ? start.y + start.h : start.y;
  // coin déplacé, borné à l'image
  let mx = Math.min(Math.max((left ? start.x : start.x + start.w) + dx, 0), 1);
  let my = Math.min(Math.max((top ? start.y : start.y + start.h) + dy, 0), 1);
  let w = Math.max(Math.abs(mx - fx), 0.02);
  let h = Math.max(Math.abs(my - fy), 0.02);
  if (ratio !== null) {
    const rn = (ratio * imgH) / imgW; // rapport en coordonnées normalisées
    if (w / h > rn) w = h * rn;
    else h = w / rn;
    const maxW = left ? fx : 1 - fx;
    const maxH = top ? fy : 1 - fy;
    if (w > maxW) [w, h] = [maxW, maxW / rn];
    if (h > maxH) [w, h] = [maxH * rn, maxH];
  }
  mx = left ? fx - w : fx + w;
  my = top ? fy - h : fy + h;
  return clampRect({ x: Math.min(fx, mx), y: Math.min(fy, my), w, h });
}

// --- points : original <-> image tournée / retournée / redressée (même règle que le moteur) ---
type Affine = [number, number, number, number, number, number];

interface Orientation {
  angle: number;
  quarter_turns: number;
  flip_h: boolean;
}

/** Matrice de redressement (équivalent de cv2.getRotationMatrix2D(centre, -angle, échelle)). */
function straightenMatrix(angle: number, w: number, h: number): Affine | null {
  if (Math.abs(angle) < 1e-3) return null;
  const a = (Math.abs(angle) * Math.PI) / 180;
  const scale = Math.cos(a) + Math.max(w / h, h / w) * Math.sin(a);
  const t = (-angle * Math.PI) / 180;
  const al = scale * Math.cos(t);
  const be = scale * Math.sin(t);
  const cx = w / 2;
  const cy = h / 2;
  return [al, be, (1 - al) * cx - be * cy, -be, al, be * cx + (1 - al) * cy];
}

/** Point normalisé de l'original -> point normalisé dans l'image orientée (avant recadrage). */
export function toOriented(x: number, y: number, g: Orientation, w: number, h: number): [number, number] {
  for (let i = 0; i < ((g.quarter_turns % 4) + 4) % 4; i++) {
    [x, y] = [1 - y, x];
    [w, h] = [h, w];
  }
  if (g.flip_h) x = 1 - x;
  const m = straightenMatrix(g.angle, w, h);
  if (!m) return [x, y];
  const px = x * w;
  const py = y * h;
  return [(m[0] * px + m[1] * py + m[2]) / w, (m[3] * px + m[4] * py + m[5]) / h];
}

/** Inverse : point normalisé dans l'image orientée -> point normalisé dans l'original.
 *  `w`, `h` : dimensions de l'image orientée. */
export function toOriginal(u: number, v: number, g: Orientation, w: number, h: number): [number, number] {
  const m = straightenMatrix(g.angle, w, h);
  let x = u;
  let y = v;
  if (m) {
    const det = m[0] * m[4] - m[1] * m[3];
    const px = u * w - m[2];
    const py = v * h - m[5];
    x = (m[4] * px - m[1] * py) / det / w;
    y = (-m[3] * px + m[0] * py) / det / h;
  }
  if (g.flip_h) x = 1 - x;
  for (let i = 0; i < ((g.quarter_turns % 4) + 4) % 4; i++) [x, y] = [y, 1 - x];
  return [x, y];
}
