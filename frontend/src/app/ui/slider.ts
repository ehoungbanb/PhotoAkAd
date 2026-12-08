import { Component, computed, input, output } from '@angular/core';

/**
 * Curseur de réglage : glisser pour prévisualiser, relâcher pour enregistrer,
 * double-clic sur le nom pour revenir à zéro.
 */
@Component({
  selector: 'app-slider',
  template: `
    <div class="slider" [class.modified]="value() !== defaultValue()">
      <div class="slider-head">
        <label [attr.for]="id" (dblclick)="reset()" title="Double-clic : remettre à zéro">{{ label() }}</label>
        <span class="slider-value">{{ display() }}</span>
      </div>
      <input
        type="range"
        [id]="id"
        [attr.aria-label]="label()"
        [min]="min()"
        [max]="max()"
        [step]="step()"
        [value]="value()"
        [class.bipolar]="min() < 0"
        [style.--fill]="fill()"
        (input)="changing.emit(+$any($event.target).value)"
        (change)="changed.emit(+$any($event.target).value)"
        (dblclick)="reset()"
      />
    </div>
  `,
})
export class Slider {
  private static seq = 0;
  readonly id = `curseur-${++Slider.seq}`;

  readonly label = input.required<string>();
  readonly value = input.required<number>();
  readonly min = input(-100);
  readonly max = input(100);
  readonly step = input(1);
  readonly unit = input('');
  readonly defaultValue = input(0);

  readonly changing = output<number>();
  readonly changed = output<number>();

  readonly display = computed(() => {
    const v = this.value();
    const txt = Number.isInteger(this.step()) ? Math.round(v).toString() : v.toFixed(1);
    return (v > 0 && this.min() < 0 ? '+' : '') + txt + this.unit();
  });

  /** Position du remplissage (en %) pour l'habillage CSS. */
  readonly fill = computed(() => `${((this.value() - this.min()) / (this.max() - this.min())) * 100}%`);

  reset(): void {
    this.changing.emit(this.defaultValue());
    this.changed.emit(this.defaultValue());
  }
}
