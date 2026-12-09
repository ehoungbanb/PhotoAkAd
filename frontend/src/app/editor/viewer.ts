import {
  Component,
  DestroyRef,
  ElementRef,
  Signal,
  WritableSignal,
  afterNextRender,
  computed,
  inject,
  input,
  signal,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed, toObservable } from '@angular/core/rxjs-interop';
import { EMPTY, catchError, debounce, distinctUntilChanged, map, switchMap, tap, timer } from 'rxjs';
import { ApiService } from '../api.service';
import { CropRect, DEFAULT_SETTINGS, EditSettings, Point } from '../models';
import { Handle, aspectRatio, dragRect, effectiveCrop, toOriginal } from '../geometry';
import { Store } from '../store';

export type CompareMode = 'apres' | 'rideau' | 'cote';

interface RenderKey {
  id: string;
  settings: EditSettings;
  size: number;
  crop: boolean;
  before: boolean;
  whole: boolean;
  hdr: boolean;
}

/** Zone d'affichage : aperçu fidèle, comparaison avant/après, outil de recadrage. */
@Component({
  selector: 'app-viewer',
  template: `
    <div class="stage" #stage [class.zoomed]="zoom() === '100'" [class.busy]="busy()" [class.picking]="store.pipette()">
      @if (mode() === 'cote' && !cropMode()) {
        <div class="pair">
          <div class="frame" [style.width.px]="beforeDisplay().w" [style.height.px]="beforeDisplay().h">
            @if (beforeUrl(); as src) {
              <img [src]="src" alt="Avant" draggable="false" (load)="onBeforeLoad($event)" />
            }
            <span class="tag">Avant · original entier</span>
          </div>
          <div class="frame" [style.width.px]="display().w" [style.height.px]="display().h" (pointerdown)="pick($event)">
            @if (afterUrl(); as src) {
              <img class="after" [src]="src" alt="Après" draggable="false" (load)="onLoad($event)" />
            }
            <span class="tag right">Après</span>
          </div>
        </div>
      } @else {
        <div
          class="frame"
          [style.width.px]="display().w"
          [style.height.px]="display().h"
          (pointerdown)="store.pipette() ? pick($event) : splitStart($event)"
          (pointermove)="splitMove($event)"
          (pointerup)="splitting = false"
        >
          @if (afterUrl(); as src) {
            <img class="after" [src]="src" alt="Après" draggable="false" (load)="onLoad($event)" />
          }
          @if (store.eraseMode() && !cropMode()) {
            <svg
              class="brush-layer"
              [attr.viewBox]="'0 0 ' + display().w + ' ' + display().h"
              (pointerdown)="eraseStart($event)"
              (pointermove)="eraseMove($event)"
              (pointerup)="eraseEnd($event)"
              (pointerleave)="cursor.set(null)"
              aria-label="Zone à effacer : peindre avec la souris"
            >
              @if (stroke().length) {
                <polyline [attr.points]="strokePath()" [attr.stroke-width]="brushPx() * 2" />
              }
              @if (cursor(); as c) {
                <circle [attr.cx]="c[0]" [attr.cy]="c[1]" [attr.r]="brushPx()" />
              }
            </svg>
            <span class="tag right">Effacement</span>
          } @else if (!cropMode()) {
            @if (peek() && beforeUrl()) {
              <img class="before" [src]="beforeUrl()" alt="Avant" draggable="false" />
              <span class="tag">Avant</span>
            } @else if (mode() === 'rideau' && beforeUrl()) {
              <img
                class="before"
                [src]="beforeUrl()"
                alt="Avant"
                draggable="false"
                [style.clip-path]="'inset(0 ' + (100 - split()) + '% 0 0)'"
              />
              <div class="divider" [style.left.%]="split()"><span></span></div>
              <span class="tag">Avant</span>
              <span class="tag right">Après</span>
            } @else {
              <span class="tag right">Après</span>
            }
          } @else if (cropRect(); as r) {
            <div
              class="crop-box"
              [style.left.%]="r.x * 100"
              [style.top.%]="r.y * 100"
              [style.width.%]="r.w * 100"
              [style.height.%]="r.h * 100"
              (pointerdown)="cropStart($event, 'move')"
              (pointermove)="cropMove($event)"
              (pointerup)="cropEnd($event)"
            >
              <i class="third v1"></i><i class="third v2"></i><i class="third h1"></i><i class="third h2"></i>
              @for (h of handles; track h) {
                <b
                  class="handle {{ h }}"
                  [attr.aria-label]="'Poignée ' + h"
                  (pointerdown)="cropStart($event, h)"
                  (pointermove)="cropMove($event)"
                  (pointerup)="cropEnd($event)"
                ></b>
              }
            </div>
          }
        </div>
      }
    </div>
  `,
})
export class Viewer {
  private api = inject(ApiService);
  readonly store = inject(Store);
  private destroyRef = inject(DestroyRef);

  readonly mode = input<CompareMode>('apres');
  readonly zoom = input<'ajuster' | '100'>('ajuster');
  readonly cropMode = input(false);
  /** Affiche l'original tant que la touche « \\ » est enfoncée. */
  readonly peek = input(false);

  readonly handles: Handle[] = ['nw', 'ne', 'sw', 'se'];

  private stage = viewChild.required<ElementRef<HTMLElement>>('stage');
  private avail = signal({ w: 800, h: 600 });
  readonly natural = signal<{ w: number; h: number } | null>(null);
  readonly beforeNatural = signal<{ w: number; h: number } | null>(null);
  readonly afterUrl = signal<string | null>(null);
  readonly beforeUrl = signal<string | null>(null);
  readonly busy = signal(false);
  readonly split = signal(50);
  splitting = false;

  private dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;

  /** Taille demandée au moteur : adaptée à l'écran, 0 = pleine résolution.
   *  Pendant un glissement de curseur, aperçu deux fois plus petit (fluide), puis net au relâcher. */
  private size = computed(() => {
    if (this.zoom() === '100') return this.store.interacting() ? 1024 : 0;
    const a = this.avail();
    const px = Math.max(a.w, a.h) * this.dpr;
    const full = Math.min(2048, Math.max(512, Math.ceil(px / 256) * 256));
    return this.store.interacting() ? Math.max(512, Math.round(full / 2 / 128) * 128) : full;
  });

  private fit(n: { w: number; h: number } | null): { w: number; h: number } {
    const a = this.avail();
    if (!n) return { w: a.w, h: a.h };
    if (this.zoom() === '100') return { w: n.w / this.dpr, h: n.h / this.dpr };
    const boxW = this.mode() === 'cote' && !this.cropMode() ? (a.w - 16) / 2 : a.w;
    const s = Math.min(boxW / n.w, a.h / n.h);
    return { w: Math.floor(n.w * s), h: Math.floor(n.h * s) };
  }

  /** Taille affichée stable : un aperçu allégé (glissement) ne fait pas « sauter » le cadre. */
  readonly display = computed(() => this.fit(this.natural()));
  readonly beforeDisplay = computed(() => this.fit(this.beforeNatural() ?? this.natural()));
  private hdr = computed(() => this.store.hdrView() && !!this.store.source()?.hdr);

  readonly cropRect = computed<CropRect | null>(() => {
    const d = this.store.draft();
    const n = this.natural();
    if (!d || !n) return null;
    return effectiveCrop(d.geometry.crop, d.geometry.aspect, n.w, n.h);
  });

  private afterKey = computed<RenderKey | null>(() => {
    const id = this.store.currentId();
    const d = this.store.draft();
    if (!id || !d) return null;
    const crop = !this.cropMode() && !this.store.eraseMode();
    // en mode recadrage ou effacement, l'image est rendue sans cadre : le cadre ne doit pas relancer le rendu
    const settings = crop
      ? d
      : { ...d, geometry: { ...d.geometry, crop: null, aspect: 'libre' as const, follow_face: false } };
    return { id, settings, size: this.size(), crop, before: false, whole: false, hdr: this.hdr() };
  });

  /** L'« Avant » ne dépend que de la photo, du cadrage et de la taille.
   *  Côte à côte : la photo d'origine entière ; rideau : le même cadre que l'« Après ». */
  private beforeKey = computed<RenderKey | null>(() => {
    const k = this.afterKey();
    if (!k) return null;
    const whole = this.mode() === 'cote' && !this.cropMode();
    const settings = whole ? DEFAULT_SETTINGS : { ...DEFAULT_SETTINGS, geometry: k.settings.geometry };
    return { ...k, settings, before: true, whole, crop: whole ? true : k.crop };
  });

  constructor() {
    afterNextRender(() => {
      const el = this.stage().nativeElement;
      const ro = new ResizeObserver(() => this.avail.set({ w: el.clientWidth - 32, h: el.clientHeight - 32 }));
      ro.observe(el);
      this.destroyRef.onDestroy(() => ro.disconnect());
    });
    this.stream(this.afterKey, this.afterUrl, true);
    this.stream(this.beforeKey, this.beforeUrl, false);
  }

  private stream(key: Signal<RenderKey | null>, target: WritableSignal<string | null>, track: boolean): void {
    let lastId: string | null = null;
    toObservable(key)
      .pipe(
        map((k) => (k ? { k, json: JSON.stringify(k) } : null)),
        distinctUntilChanged((a, b) => a?.json === b?.json),
        tap((x) => {
          if (x && x.k.id !== lastId) {
            lastId = x.k.id;
            if (track) this.natural.set(null);
            else this.beforeNatural.set(null);
          }
        }),
        debounce((x) => timer(x?.k.size === 0 ? 250 : 20)),
        switchMap((x) => {
          if (!x) return EMPTY;
          if (track) this.busy.set(true);
          const { id, settings, size, crop, before, whole, hdr } = x.k;
          return this.api.livePreview(id, settings, { size, crop, before, whole, hdr }).pipe(catchError(() => EMPTY));
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((blob) => {
        const old = target();
        target.set(URL.createObjectURL(blob));
        if (old) setTimeout(() => URL.revokeObjectURL(old), 1000);
        if (track) this.busy.set(false);
      });
  }

  onLoad(ev: Event): void {
    const img = ev.target as HTMLImageElement;
    const n = this.natural();
    // un aperçu allégé a le même rapport : on ne garde que la plus grande taille connue
    const same = n && Math.abs(n.w / n.h - img.naturalWidth / img.naturalHeight) < 0.01;
    if (!n || !same || img.naturalWidth > n.w) {
      this.natural.set({ w: img.naturalWidth, h: img.naturalHeight });
    }
  }

  onBeforeLoad(ev: Event): void {
    const img = ev.target as HTMLImageElement;
    this.beforeNatural.set({ w: img.naturalWidth, h: img.naturalHeight });
  }

  /** Pipette : clic dans l'image « Après » -> coordonnées normalisées. */
  pick(ev: PointerEvent): void {
    if (!this.store.pipette()) return;
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    const x = (ev.clientX - r.left) / r.width;
    const y = (ev.clientY - r.top) / r.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return;
    void this.store.pickWb(x, y, !this.cropMode());
  }

  // --- rideau avant/après ---------------------------------------------------
  splitStart(ev: PointerEvent): void {
    if (this.mode() !== 'rideau' || this.cropMode()) return;
    this.splitting = true;
    (ev.currentTarget as HTMLElement).setPointerCapture(ev.pointerId);
    this.splitMove(ev);
  }

  splitMove(ev: PointerEvent): void {
    if (!this.splitting) return;
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    this.split.set(Math.min(100, Math.max(0, ((ev.clientX - r.left) / r.width) * 100)));
  }

  // --- pinceau d'effacement -----------------------------------------------------
  /** Trait en cours, en pixels affichés. */
  readonly stroke = signal<Point[]>([]);
  readonly cursor = signal<Point | null>(null);
  /** Rayon du pinceau en pixels affichés (rapporté au grand côté, comme le moteur). */
  readonly brushPx = computed(() => {
    const d = this.display();
    return Math.max(1, this.store.brush() * Math.max(d.w, d.h));
  });
  readonly strokePath = computed(() => this.stroke().map((p) => `${p[0]},${p[1]}`).join(' '));

  private local(ev: PointerEvent): Point {
    const r = (ev.currentTarget as Element).getBoundingClientRect();
    const d = this.display();
    return [((ev.clientX - r.left) / r.width) * d.w, ((ev.clientY - r.top) / r.height) * d.h];
  }

  eraseStart(ev: PointerEvent): void {
    ev.stopPropagation();
    (ev.currentTarget as Element).setPointerCapture(ev.pointerId);
    this.stroke.set([this.local(ev)]);
  }

  eraseMove(ev: PointerEvent): void {
    const p = this.local(ev);
    this.cursor.set(p);
    const pts = this.stroke();
    if (!pts.length) return;
    const last = pts[pts.length - 1];
    if (Math.hypot(p[0] - last[0], p[1] - last[1]) >= Math.max(2, this.brushPx() / 3)) this.stroke.set([...pts, p]);
  }

  eraseEnd(ev: PointerEvent): void {
    ev.stopPropagation();
    const pts = this.stroke();
    const n = this.natural();
    const d = this.store.draft();
    this.stroke.set([]);
    if (!pts.length || !n || !d) return;
    const disp = this.display();
    // affiché (image orientée, sans cadre) -> original
    const points = pts.slice(0, 2000).map(
      (p) => toOriginal(p[0] / disp.w, p[1] / disp.h, d.geometry, n.w, n.h).map((v) => Math.round(v * 1e5) / 1e5) as Point,
    );
    const radius = Math.min(0.3, this.store.brush());
    this.store.updateDraft((s) => {
      if (s.erase.strokes.length < 200) s.erase.strokes.push({ points, radius });
    });
    void this.store.commit('Effacement');
  }

  // --- recadrage --------------------------------------------------------------
  private drag: { handle: Handle; x: number; y: number; rect: CropRect } | null = null;

  cropStart(ev: PointerEvent, handle: Handle): void {
    const rect = this.cropRect();
    if (!rect) return;
    ev.stopPropagation();
    (ev.target as HTMLElement).setPointerCapture(ev.pointerId);
    this.drag = { handle, x: ev.clientX, y: ev.clientY, rect };
  }

  cropMove(ev: PointerEvent): void {
    const n = this.natural();
    const d = this.store.draft();
    if (!this.drag || !n || !d) return;
    ev.stopPropagation();
    const disp = this.display();
    const dx = (ev.clientX - this.drag.x) / disp.w;
    const dy = (ev.clientY - this.drag.y) / disp.h;
    const ratio = aspectRatio(d.geometry.aspect, n.w, n.h);
    const rect = dragRect(this.drag.rect, this.drag.handle, dx, dy, ratio, n.w, n.h);
    this.store.updateDraft((s) => (s.geometry.crop = rect));
  }

  cropEnd(ev: PointerEvent): void {
    if (!this.drag) return;
    ev.stopPropagation();
    this.drag = null;
    this.store.commit('Recadrage');
  }
}
