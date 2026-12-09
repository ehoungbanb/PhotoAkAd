import { Component, ElementRef, effect, input, signal, viewChild } from '@angular/core';

export interface Histo {
  r: number[];
  g: number[];
  b: number[];
  clipLow: number;
  clipHigh: number;
}

/** Histogramme RVB de pixels 8 bits (RGBA), avec la part de pixels écrêtés. */
export function computeHistogram(data: Uint8ClampedArray, bins = 64): Histo {
  const r = new Array(bins).fill(0);
  const g = new Array(bins).fill(0);
  const b = new Array(bins).fill(0);
  let low = 0;
  let high = 0;
  const n = data.length / 4;
  for (let i = 0; i < data.length; i += 4) {
    const R = data[i], G = data[i + 1], B = data[i + 2];
    r[(R * bins) >> 8]++;
    g[(G * bins) >> 8]++;
    b[(B * bins) >> 8]++;
    // blanc sans détail (les trois canaux au plafond) ; noir sans détail (les trois au plancher)
    if (R >= 252 && G >= 252 && B >= 252) high++;
    if (R <= 3 && G <= 3 && B <= 3) low++;
  }
  return { r, g, b, clipLow: n ? low / n : 0, clipHigh: n ? high / n : 0 };
}

@Component({
  selector: 'app-histogram',
  template: `
    <div class="histogram">
      <canvas #cv width="272" height="84" aria-hidden="true"></canvas>
      <div class="histo-foot">
        <span [class.warn]="clip().low > 0.01">Noirs bouchés {{ pct(clip().low) }}</span>
        @if (hdr()) { <span class="hdr-badge" title="Photo HDR (carte de gain) : les hautes lumières dépassent le blanc à l'écran">HDR</span> }
        <span [class.warn]="clip().high > 0.01">Blancs brûlés {{ pct(clip().high) }}</span>
      </div>
    </div>
  `,
})
export class Histogram {
  readonly src = input<string | null>(null);
  readonly hdr = input(false);
  private cv = viewChild.required<ElementRef<HTMLCanvasElement>>('cv');
  readonly clip = signal({ low: 0, high: 0 });

  constructor() {
    effect(() => {
      const url = this.src();
      if (url) this.load(url);
    });
  }

  pct(v: number): string {
    return v < 0.001 ? '0 %' : `${(v * 100).toFixed(v < 0.1 ? 1 : 0).replace('.', ',')} %`;
  }

  private load(url: string): void {
    const img = new Image();
    img.onload = () => {
      const s = Math.min(1, 320 / Math.max(img.naturalWidth, img.naturalHeight));
      const w = Math.max(1, Math.round(img.naturalWidth * s));
      const h = Math.max(1, Math.round(img.naturalHeight * s));
      const off = document.createElement('canvas');
      off.width = w;
      off.height = h;
      const ctx = off.getContext('2d', { willReadFrequently: true });
      if (!ctx) return;
      ctx.drawImage(img, 0, 0, w, h);
      const histo = computeHistogram(ctx.getImageData(0, 0, w, h).data);
      this.clip.set({ low: histo.clipLow, high: histo.clipHigh });
      this.draw(histo);
    };
    img.src = url;
  }

  private draw(h: Histo): void {
    const cv = this.cv().nativeElement;
    const ctx = cv.getContext('2d');
    if (!ctx) return;
    const W = cv.width;
    const H = cv.height;
    ctx.clearRect(0, 0, W, H);
    const all = [...h.r, ...h.g, ...h.b].sort((a, b) => a - b);
    const top = Math.max(1, all[Math.floor(all.length * 0.98)]);
    ctx.globalCompositeOperation = 'lighter';
    const chans: [number[], string][] = [
      [h.r, 'rgba(230,70,70,.75)'],
      [h.g, 'rgba(70,200,90,.75)'],
      [h.b, 'rgba(80,120,240,.75)'],
    ];
    for (const [bins, color] of chans) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(0, H);
      bins.forEach((v, i) => ctx.lineTo((i / (bins.length - 1)) * W, H - Math.min(1, v / top) * (H - 2)));
      ctx.lineTo(W, H);
      ctx.closePath();
      ctx.fill();
    }
    ctx.globalCompositeOperation = 'source-over';
  }
}
