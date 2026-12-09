import { Component, ElementRef, computed, input, output, signal, viewChild } from '@angular/core';
import { CurvesSettings, Point } from '../models';

/** Interpolation cubique monotone (Fritsch–Carlson), identique au moteur Python. */
export function monotoneCurve(points: Point[], n = 128): number[] {
  const pts = [...points].sort((a, b) => a[0] - b[0]);
  const x = pts.map((p) => p[0]);
  const y = pts.map((p) => p[1]);
  const out: number[] = [];
  const k = pts.length;
  const d: number[] = [];
  for (let i = 0; i < k - 1; i++) d.push((y[i + 1] - y[i]) / Math.max(x[i + 1] - x[i], 1e-9));
  const m: number[] = new Array(k).fill(0);
  m[0] = d[0];
  m[k - 1] = d[k - 2];
  for (let i = 1; i < k - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  for (let i = 0; i < k - 1; i++) {
    if (d[i] === 0) {
      m[i] = m[i + 1] = 0;
      continue;
    }
    const a = m[i] / d[i];
    const b = m[i + 1] / d[i];
    const r = a * a + b * b;
    if (r > 9) {
      const t = 3 / Math.sqrt(r);
      m[i] = t * a * d[i];
      m[i + 1] = t * b * d[i];
    }
  }
  let prev = 0;
  for (let j = 0; j < n; j++) {
    const xs = j / (n - 1);
    let v: number;
    if (k === 2 || xs <= x[0] || xs >= x[k - 1]) {
      v = xs <= x[0] ? y[0] : xs >= x[k - 1] ? y[k - 1] : y[0] + ((xs - x[0]) / (x[1] - x[0])) * (y[1] - y[0]);
    } else {
      let i = 0;
      while (i < k - 2 && xs >= x[i + 1]) i++;
      const h = x[i + 1] - x[i];
      const t = (xs - x[i]) / h;
      v =
        (2 * t ** 3 - 3 * t ** 2 + 1) * y[i] +
        (t ** 3 - 2 * t ** 2 + t) * h * m[i] +
        (-2 * t ** 3 + 3 * t ** 2) * y[i + 1] +
        (t ** 3 - t ** 2) * h * m[i + 1];
    }
    v = Math.min(1, Math.max(0, v));
    prev = j === 0 ? v : Math.max(prev, v); // jamais d'inversion de tons
    out.push(prev);
  }
  return out;
}

type Channel = keyof CurvesSettings;

const SIZE = 236;

/** Éditeur de courbes : clic pour ajouter un point, glisser pour le déplacer, double-clic pour l'enlever. */
@Component({
  selector: 'app-curve',
  template: `
    <div class="curve">
      <div class="seg small" role="group" aria-label="Canal de la courbe">
        @for (c of channels; track c.key) {
          <button type="button" [class.on]="channel() === c.key" (click)="channel.set(c.key)" [style.color]="c.color">
            {{ c.label }}
          </button>
        }
      </div>
      <svg
        #svg
        [attr.viewBox]="'0 0 ' + size + ' ' + size"
        [attr.width]="size"
        [attr.height]="size"
        role="img"
        [attr.aria-label]="'Courbe ' + channel()"
        (pointerdown)="add($event)"
        (pointermove)="move($event)"
        (pointerup)="up()"
        (pointercancel)="up()"
      >
        <rect [attr.width]="size" [attr.height]="size" class="bg" />
        @for (g of grid; track g) {
          <line [attr.x1]="g" [attr.x2]="g" y1="0" [attr.y2]="size" class="grid" />
          <line [attr.y1]="g" [attr.y2]="g" x1="0" [attr.x2]="size" class="grid" />
        }
        <line x1="0" [attr.y1]="size" [attr.x2]="size" y2="0" class="diag" />
        <path [attr.d]="path()" class="line" [style.stroke]="color()" />
        @for (p of points(); track $index) {
          <circle
            [attr.cx]="p[0] * size"
            [attr.cy]="(1 - p[1]) * size"
            r="5"
            class="pt"
            [class.active]="$index === dragIndex"
            (pointerdown)="grab($event, $index)"
            (dblclick)="remove($index)"
          />
        }
      </svg>
      <div class="curve-foot">
        <span class="hint">Clic : ajouter · double-clic : retirer</span>
        <button type="button" class="link" (click)="resetChannel()">Remettre à plat</button>
      </div>
    </div>
  `,
})
export class CurveEditor {
  readonly value = input.required<CurvesSettings>();
  readonly changing = output<CurvesSettings>();
  readonly changed = output<CurvesSettings>();

  readonly size = SIZE;
  readonly grid = [SIZE / 4, SIZE / 2, (3 * SIZE) / 4];
  readonly channels: { key: Channel; label: string; color: string }[] = [
    { key: 'rgb', label: 'RVB', color: '#e6e6e6' },
    { key: 'r', label: 'R', color: '#ff6b6b' },
    { key: 'g', label: 'V', color: '#6bd36b' },
    { key: 'b', label: 'B', color: '#6b9bff' },
  ];
  readonly channel = signal<Channel>('rgb');
  private svg = viewChild.required<ElementRef<SVGSVGElement>>('svg');
  dragIndex = -1;
  private moved = false;

  readonly points = computed(() => this.value()[this.channel()]);
  readonly color = computed(() => this.channels.find((c) => c.key === this.channel())!.color);
  readonly path = computed(() => {
    const ys = monotoneCurve(this.points(), 96);
    return ys.map((y, i) => `${i ? 'L' : 'M'}${((i / (ys.length - 1)) * SIZE).toFixed(1)},${((1 - y) * SIZE).toFixed(1)}`).join(' ');
  });

  private coords(ev: PointerEvent): Point {
    const r = this.svg().nativeElement.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
    const y = Math.min(1, Math.max(0, 1 - (ev.clientY - r.top) / r.height));
    return [Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000];
  }

  private emit(points: Point[], final: boolean): void {
    const next = { ...this.value(), [this.channel()]: points };
    (final ? this.changed : this.changing).emit(next);
  }

  grab(ev: PointerEvent, i: number): void {
    ev.stopPropagation();
    this.svg().nativeElement.setPointerCapture?.(ev.pointerId);
    this.dragIndex = i;
    this.moved = false;
  }

  add(ev: PointerEvent): void {
    const [x, y] = this.coords(ev);
    const pts = [...this.points()];
    if (pts.some((p) => Math.abs(p[0] - x) < 0.03)) return;
    pts.push([x, y]);
    pts.sort((a, b) => a[0] - b[0]);
    this.svg().nativeElement.setPointerCapture?.(ev.pointerId);
    this.dragIndex = pts.findIndex((p) => p[0] === x);
    this.moved = true;
    this.emit(pts, false);
  }

  move(ev: PointerEvent): void {
    if (this.dragIndex < 0) return;
    const pts = this.points().map((p) => [...p] as Point);
    const i = this.dragIndex;
    let [x, y] = this.coords(ev);
    const lo = i === 0 ? 0 : pts[i - 1][0] + 0.01;
    const hi = i === pts.length - 1 ? 1 : pts[i + 1][0] - 0.01;
    if (i === 0) x = Math.min(x, hi);
    else if (i === pts.length - 1) x = Math.max(x, lo);
    else x = Math.min(hi, Math.max(lo, x));
    pts[i] = [x, y];
    this.moved = true;
    this.emit(pts, false);
  }

  up(): void {
    if (this.dragIndex >= 0 && this.moved) this.emit(this.points(), true);
    this.dragIndex = -1;
    this.moved = false;
  }

  remove(i: number): void {
    const pts = this.points();
    if (i === 0 || i === pts.length - 1) return;
    this.emit(pts.filter((_, j) => j !== i), true);
  }

  resetChannel(): void {
    this.emit(
      [
        [0, 0],
        [1, 1],
      ],
      true,
    );
  }
}
