import { Component, ElementRef, computed, input, output, signal, viewChild } from '@angular/core';

/** Fraction de la plage parcourue quand on glisse sur toute la largeur du curseur. */
export const DRAG_GAIN = 0.6;
/** Avec Alt (⌥) : 10× plus fin. */
export const FINE_GAIN = 0.06;

/** Nouvelle valeur après un glissement de `dx` pixels (relatif, jamais de saut au clic). */
export function dragValue(
  start: number,
  dx: number,
  width: number,
  opts: { min: number; max: number; step: number; fine: boolean },
): number {
  const gain = opts.fine ? FINE_GAIN : DRAG_GAIN;
  const raw = start + (dx / Math.max(width, 1)) * (opts.max - opts.min) * gain;
  return clampStep(raw, opts.min, opts.max, opts.fine ? opts.step / 10 : opts.step);
}

export function clampStep(v: number, min: number, max: number, step: number): number {
  const q = Math.round(v / step) * step;
  const decimals = Math.max(0, -Math.floor(Math.log10(step)) + 1);
  return Math.min(max, Math.max(min, Number(q.toFixed(decimals))));
}

/** Saisie au clavier : « 1,5 », « +12 », « -0.3 ». */
export function parseValue(text: string): number | null {
  const v = Number(text.trim().replace(',', '.').replace(/^\+/, ''));
  return Number.isFinite(v) ? v : null;
}

/**
 * Curseur de réglage.
 * Glisser : prévisualise (relatif, peu sensible) ; ⌥ en glissant : mode précis ;
 * relâcher : enregistre. Double-clic : remise à zéro. Clic sur la valeur : saisie.
 * Flèches : pas à pas (⇧ ×10, ⌥ ÷10).
 */
@Component({
  selector: 'app-slider',
  template: `
    <div class="slider" [class.modified]="value() !== defaultValue()" [class.dragging]="dragging()">
      <div class="slider-head">
        <span class="slider-label" (dblclick)="reset()" title="Double-clic : remettre à zéro">{{ label() }}</span>
        @if (editing()) {
          <input
            #box
            class="slider-input"
            type="text"
            inputmode="decimal"
            [attr.aria-label]="'Valeur ' + label()"
            [value]="text()"
            (keydown.enter)="submit(box.value)"
            (keydown.escape)="editing.set(false)"
            (blur)="submit(box.value)"
          />
        } @else {
          <button
            type="button"
            class="slider-value"
            [attr.aria-label]="'Valeur ' + label()"
            (click)="startEdit()"
            title="Cliquer pour saisir une valeur"
          >{{ display() }}</button>
        }
      </div>
      <div
        #track
        class="track"
        role="slider"
        tabindex="0"
        [attr.aria-label]="label()"
        [attr.aria-valuemin]="min()"
        [attr.aria-valuemax]="max()"
        [attr.aria-valuenow]="value()"
        [attr.aria-valuetext]="display()"
        [title]="'Glisser · ⌥ précis · double-clic : zéro'"
        (pointerdown)="down($event)"
        (pointermove)="move($event)"
        (pointerup)="up($event)"
        (pointercancel)="up($event)"
        (dblclick)="reset()"
        (keydown)="key($event)"
        (keyup)="keyUp($event)"
      >
        <div class="rail"></div>
        @if (bipolar()) { <div class="zero" [style.left.%]="zeroPos()"></div> }
        <div class="fill" [style.left.%]="fillStart()" [style.width.%]="fillWidth()"></div>
        <div class="knob" [style.left.%]="pos()"></div>
      </div>
    </div>
  `,
})
export class Slider {
  readonly label = input.required<string>();
  readonly value = input.required<number>();
  readonly min = input(-100);
  readonly max = input(100);
  readonly step = input(1);
  readonly unit = input('');
  readonly defaultValue = input(0);

  readonly changing = output<number>();
  readonly changed = output<number>();

  private track = viewChild.required<ElementRef<HTMLElement>>('track');
  readonly editing = signal(false);
  readonly dragging = signal(false);
  private drag: { x: number; start: number; last: number; width: number; fine: boolean; origin: number } | null = null;
  private keyed = false;

  readonly bipolar = computed(() => this.min() < 0 && this.max() > 0);
  private frac = (v: number) => ((v - this.min()) / (this.max() - this.min())) * 100;
  readonly pos = computed(() => this.frac(this.value()));
  readonly zeroPos = computed(() => this.frac(0));
  readonly fillStart = computed(() => (this.bipolar() ? Math.min(this.zeroPos(), this.pos()) : 0));
  readonly fillWidth = computed(() => (this.bipolar() ? Math.abs(this.pos() - this.zeroPos()) : this.pos()));

  private decimals = computed(() => Math.max(0, -Math.floor(Math.log10(this.step()))));
  readonly text = computed(() => this.value().toFixed(this.decimals()));
  readonly display = computed(() => {
    const v = this.value();
    return (v > 0 && this.bipolar() ? '+' : '') + v.toFixed(this.decimals()).replace('.', ',') + this.unit();
  });

  down(ev: PointerEvent): void {
    if (ev.button !== 0) return;
    const el = this.track().nativeElement;
    el.setPointerCapture?.(ev.pointerId);
    el.focus();
    const v = this.value();
    this.drag = { x: ev.clientX, start: v, last: v, width: el.clientWidth, fine: ev.altKey, origin: v };
    this.dragging.set(true);
  }

  move(ev: PointerEvent): void {
    const d = this.drag;
    if (!d) return;
    if (ev.altKey !== d.fine) {
      // ⌥ pressé ou relâché en cours de route : on repart de la position actuelle
      d.x = ev.clientX;
      d.start = d.last;
      d.fine = ev.altKey;
    }
    const v = dragValue(d.start, ev.clientX - d.x, d.width, {
      min: this.min(),
      max: this.max(),
      step: this.step(),
      fine: d.fine,
    });
    if (v !== d.last) {
      d.last = v;
      this.changing.emit(v);
    }
  }

  up(_ev: PointerEvent): void {
    if (!this.drag) return;
    const { origin, last } = this.drag;
    this.drag = null;
    this.dragging.set(false);
    if (last !== origin) this.changed.emit(last);
  }

  key(ev: KeyboardEvent): void {
    const dir = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[ev.key];
    if (ev.key === 'Home' || ev.key === 'End') {
      ev.preventDefault();
      this.keyed = true;
      this.changing.emit(ev.key === 'Home' ? this.min() : this.max());
      return;
    }
    if (!dir) return;
    ev.preventDefault();
    const mult = ev.shiftKey ? 10 : ev.altKey ? 0.1 : 1;
    this.keyed = true;
    this.changing.emit(clampStep(this.value() + dir * this.step() * mult, this.min(), this.max(), this.step() * Math.min(mult, 1)));
  }

  keyUp(_ev: KeyboardEvent): void {
    if (this.keyed) {
      this.keyed = false;
      this.changed.emit(this.value());
    }
  }

  private host = viewChild.required<ElementRef<HTMLElement>>('track');

  startEdit(): void {
    this.editing.set(true);
    setTimeout(() => {
      const box = this.host().nativeElement.parentElement?.querySelector<HTMLInputElement>('.slider-input');
      box?.focus();
      box?.select();
    });
  }

  submit(text: string): void {
    if (!this.editing()) return;
    this.editing.set(false);
    const v = parseValue(text);
    if (v === null) return;
    const next = clampStep(v, this.min(), this.max(), this.step());
    if (next !== this.value()) {
      this.changing.emit(next);
      this.changed.emit(next);
    }
  }

  reset(): void {
    if (this.value() === this.defaultValue()) return;
    this.changing.emit(this.defaultValue());
    this.changed.emit(this.defaultValue());
  }
}
