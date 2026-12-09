import { Component, computed, inject, input, output, signal } from '@angular/core';
import { DEFAULT_SETTINGS, EditSettings, FaceAdjust, MODULE_LABELS, ModuleKey, defaultFace, isDefaultModule } from '../models';
import { Store } from '../store';
import { Slider } from '../ui/slider';

interface Def {
  key: string;
  label: string;
  /** Curseur à deux sens (−100..100). Sinon 0..100. */
  bi?: boolean;
  def?: number;
}

type FacePart = 'skin' | 'eyes' | 'makeup';

const SKIN: Def[] = [
  { key: 'blemishes', label: 'Imperfections' },
  { key: 'smooth', label: 'Lissage (texture gardée)' },
  { key: 'texture', label: 'Texture', bi: true },
  { key: 'shine', label: 'Brillance' },
  { key: 'dark_circles', label: 'Cernes' },
  { key: 'wrinkles', label: 'Rides (front, lion, yeux)' },
  { key: 'folds', label: 'Sillons' },
  { key: 'neck', label: 'Cou' },
  { key: 'even', label: 'Teint uniforme' },
  { key: 'glow', label: 'Éclat' },
  { key: 'body', label: 'Cou et corps (même retouche)', def: 100 },
];
const EYES: Def[] = [
  { key: 'whites', label: 'Blanc des yeux' },
  { key: 'iris', label: "Éclat de l'iris" },
  { key: 'teeth', label: 'Dents' },
];
const MAKEUP: (Def & { color?: string })[] = [
  { key: 'lips', label: 'Lèvres', color: 'lips_color' },
  { key: 'shadow', label: 'Fard à paupières', color: 'shadow_color' },
  { key: 'liner', label: 'Eyeliner' },
  { key: 'blush', label: 'Blush', color: 'blush_color' },
  { key: 'contour', label: 'Contouring' },
  { key: 'highlight', label: 'Hautes lumières' },
];
const HAIR: Def[] = [
  { key: 'flyaways', label: 'Mèches rebelles' },
  { key: 'smooth', label: 'Lissage' },
  { key: 'shine', label: 'Brillance' },
  { key: 'grey', label: 'Foncer les reflets gris' },
];
const RESHAPE_FACE: Def[] = [
  { key: 'eyes', label: 'Taille des yeux', bi: true },
  { key: 'nose', label: 'Largeur du nez', bi: true },
  { key: 'jaw', label: 'Mâchoire', bi: true },
  { key: 'chin', label: 'Menton', bi: true },
  { key: 'face', label: 'Largeur du visage', bi: true },
];
const RESHAPE_BODY: Def[] = [
  { key: 'shoulders', label: 'Épaules', bi: true },
  { key: 'waist', label: 'Taille', bi: true },
  { key: 'hips', label: 'Hanches', bi: true },
  { key: 'arms', label: 'Bras', bi: true },
  { key: 'legs', label: 'Longueur des jambes', bi: true },
];
const BACKGROUND: Def[] = [
  { key: 'clean', label: 'Nettoyer (plis, taches)' },
  { key: 'lum', label: 'Luminosité du fond', bi: true },
  { key: 'sat', label: 'Saturation du fond', bi: true },
];

/** Section repliable commune (titre, pastille « modifié », réinitialiser). */
@Component({
  selector: 'app-module-section',
  template: `
    <section [class.closed]="!open()">
      <header>
        <button class="section-title" (click)="toggled.emit()" [attr.aria-expanded]="open()">
          <span class="dot" [class.on]="changed()"></span>{{ title() }}
        </button>
        <button class="link" (click)="reset.emit()" [disabled]="!changed()">Réinitialiser</button>
      </header>
      @if (open()) { <ng-content /> }
    </section>
  `,
})
export class ModuleSection {
  readonly title = input.required<string>();
  readonly open = input(false);
  readonly changed = input(false);
  readonly toggled = output<void>();
  readonly reset = output<void>();
}

/** Panneaux de retouche : visage, cheveux, effacement, visage et corps, fond. */
@Component({
  selector: 'app-retouch-panels',
  imports: [Slider, ModuleSection],
  template: `
    @if (store.draft(); as d) {
      <!-- Retouche du visage -->
      <app-module-section [title]="labels.portrait" [open]="isOpen('portrait')" [changed]="changed('portrait')"
        (toggled)="toggle('portrait')" (reset)="resetModule('portrait')">
        <p class="hint">
          @if (store.faces(); as f) {
            @if (!f.available) { Modèles de visage absents : retouche indisponible. }
            @else if (!f.faces.length) { Aucun visage trouvé sur cette photo. }
            @else { {{ f.faces.length }} visage(s) trouvé(s). Mêmes réglages pour tous, sauf si tu choisis « par personne ». }
          } @else { Recherche des visages… }
        </p>
        <label class="check">
          <input type="checkbox" [checked]="d.portrait.per_person" (change)="setPerPerson($any($event.target).checked)" />
          Réglages par personne
        </label>
        @if (d.portrait.per_person) {
          <div class="chips" role="group" aria-label="Personne">
            <button [class.on]="person() === null" (click)="person.set(null)">Tous</button>
            @for (f of store.faces()?.faces ?? []; track f.index) {
              <button [class.on]="person() === f.index + 1" (click)="person.set(f.index + 1)"
                [title]="'Personne ' + (f.index + 1) + ' (de gauche à droite)'">
                Personne {{ f.index + 1 }}@if (f.eyes_closed) { · yeux fermés }
              </button>
            }
          </div>
        }
        <div class="seg small tabs" role="group" aria-label="Partie du visage">
          @for (t of faceTabs; track t.key) {
            <button [class.on]="faceTab() === t.key" (click)="faceTab.set(t.key)">{{ t.label }}</button>
          }
        </div>
        @if (faceTab() === 'skin') {
          @for (s of skin; track s.key) {
            <app-slider [label]="s.label" [value]="faceVal('skin', s.key)" [min]="s.bi ? -100 : 0" [max]="100"
              (changing)="setFace('skin', s.key, $event)" (changed)="done(s.label)" />
            @if (s.key === 'blemishes') {
              <label class="check small">
                <input type="checkbox" [checked]="face().skin.keep_moles" (change)="setMoles($any($event.target).checked)" />
                Garder les grains de beauté
              </label>
            }
          }
        } @else if (faceTab() === 'eyes') {
          @for (s of eyes; track s.key) {
            <app-slider [label]="s.label" [value]="faceVal('eyes', s.key)" [min]="0" [max]="100"
              (changing)="setFace('eyes', s.key, $event)" (changed)="done(s.label)" />
          }
        } @else {
          @for (s of makeup; track s.key) {
            <div class="hue-row">
              @if (s.color) {
                <input type="color" class="swatch-input" [value]="faceColor(s.color)" [attr.aria-label]="'Couleur : ' + s.label"
                  (change)="setFaceColor(s.color, $any($event.target).value, s.label)" />
              }
              <app-slider [label]="s.label" [value]="faceVal('makeup', s.key)" [min]="0" [max]="100"
                (changing)="setFace('makeup', s.key, $event)" (changed)="done(s.label)" />
            </div>
          }
        }
      </app-module-section>

      <!-- Cheveux -->
      <app-module-section [title]="labels.hair" [open]="isOpen('hair')" [changed]="changed('hair')"
        (toggled)="toggle('hair')" (reset)="resetModule('hair')">
        @for (s of hair; track s.key) {
          <app-slider [label]="s.label" [value]="val(d, 'hair', s.key)" [min]="0" [max]="100"
            (changing)="set('hair', s.key, $event)" (changed)="done(s.label)" />
        }
      </app-module-section>

      <!-- Effacement -->
      <app-module-section [title]="labels.erase" [open]="isOpen('erase')" [changed]="changed('erase')"
        (toggled)="toggle('erase')" (reset)="resetModule('erase')">
        <div class="row">
          <button [class.on]="store.eraseMode()" (click)="store.eraseMode.set(!store.eraseMode())">
            {{ store.eraseMode() ? 'Terminer' : 'Pinceau' }}
          </button>
          <button (click)="undoStroke()" [disabled]="!d.erase.strokes.length">Annuler le dernier trait</button>
        </div>
        @if (store.eraseMode()) {
          <p class="hint">Peins sur ce qu'il faut faire disparaître (bretelle, pince, tache). Le remplissage se calcule au relâcher.</p>
        }
        <app-slider label="Taille du pinceau" [value]="brushPct()" [min]="0.3" [max]="10" [step]="0.1" unit=" %"
          [defaultValue]="2" (changing)="store.brush.set($event / 100)" (changed)="0" />
        <p class="hint">{{ d.erase.strokes.length }} trait(s). Les originaux ne sont jamais modifiés.</p>
      </app-module-section>

      <!-- Visage et corps -->
      <app-module-section [title]="labels.reshape" [open]="isOpen('reshape')" [changed]="changed('reshape')"
        (toggled)="toggle('reshape')" (reset)="resetModule('reshape')">
        <p class="hint">Visage</p>
        @for (s of reshapeFace; track s.key) {
          <app-slider [label]="s.label" [value]="val(d, 'reshape', s.key)"
            (changing)="set('reshape', s.key, $event)" (changed)="done(s.label)" />
        }
        <p class="hint">Corps @if (!store.faces()?.people) { (aucune silhouette détectée) }</p>
        @for (s of reshapeBody; track s.key) {
          <app-slider [label]="s.label" [value]="val(d, 'reshape', s.key)"
            (changing)="set('reshape', s.key, $event)" (changed)="done(s.label)" />
        }
      </app-module-section>

      <!-- Fond -->
      <app-module-section [title]="labels.background" [open]="isOpen('background')" [changed]="changed('background')"
        (toggled)="toggle('background')" (reset)="resetModule('background')">
        @for (s of background; track s.key) {
          <app-slider [label]="s.label" [value]="val(d, 'background', s.key)" [min]="s.bi ? -100 : 0" [max]="100"
            (changing)="set('background', s.key, $event)" (changed)="done(s.label)" />
        }
        <label class="check">
          <input type="checkbox" [checked]="d.background.replace" (change)="setReplace($any($event.target).checked)" />
          Remplacer la couleur du fond
          <input type="color" class="swatch-input" [value]="d.background.color" aria-label="Couleur du fond"
            (change)="setBgColor($any($event.target).value)" />
        </label>
        @if (d.background.replace) {
          <app-slider label="Ombres gardées" [value]="d.background.shadows" [min]="0" [max]="100" [defaultValue]="70"
            (changing)="set('background', 'shadows', $event)" (changed)="done('Ombres du fond')" />
        }
      </app-module-section>
    }
  `,
})
export class RetouchPanels {
  readonly store = inject(Store);
  readonly labels = MODULE_LABELS;
  readonly skin = SKIN;
  readonly eyes = EYES;
  readonly makeup = MAKEUP;
  readonly hair = HAIR;
  readonly reshapeFace = RESHAPE_FACE;
  readonly reshapeBody = RESHAPE_BODY;
  readonly background = BACKGROUND;
  readonly faceTabs: { key: FacePart; label: string }[] = [
    { key: 'skin', label: 'Peau' },
    { key: 'eyes', label: 'Yeux et dents' },
    { key: 'makeup', label: 'Maquillage' },
  ];

  readonly open = signal(new Set<ModuleKey>(['portrait']));
  readonly faceTab = signal<FacePart>('skin');
  /** Personne réglée (1, 2… de gauche à droite) ; null = tous les visages. */
  readonly person = signal<number | null>(null);
  readonly brushPct = computed(() => Math.round(this.store.brush() * 1000) / 10);

  /** Réglages du visage en cours d'édition (tous, ou la personne choisie). */
  readonly face = computed<FaceAdjust>(() => {
    const p = this.store.draft()?.portrait;
    if (!p) return defaultFace();
    const k = this.person();
    return p.per_person && k !== null ? (p.people[String(k)] ?? p.everyone) : p.everyone;
  });

  isOpen(m: ModuleKey): boolean {
    return this.open().has(m);
  }

  toggle(m: ModuleKey): void {
    const next = new Set(this.open());
    if (next.has(m)) next.delete(m);
    else next.add(m);
    this.open.set(next);
  }

  changed(m: ModuleKey): boolean {
    const d = this.store.draft();
    return !!d && !isDefaultModule(d, m);
  }

  val(d: EditSettings, m: ModuleKey, key: string): number {
    return (d[m] as unknown as Record<string, number>)[key];
  }

  set(m: ModuleKey, key: string, v: number): void {
    this.store.interacting.set(true);
    this.store.updateDraft((s) => ((s[m] as unknown as Record<string, number>)[key] = v));
  }

  done(label: string): void {
    this.store.interacting.set(false);
    void this.store.commit(label);
  }

  resetModule(m: ModuleKey): void {
    if (m === 'erase') this.store.eraseMode.set(false);
    this.store.updateDraft((s) => ((s as unknown as Record<string, unknown>)[m] = structuredClone(DEFAULT_SETTINGS[m])));
    void this.store.commit(`Réinitialiser ${MODULE_LABELS[m].toLowerCase()}`);
  }

  // --- visage ------------------------------------------------------------------
  /** Cible modifiable dans un brouillon : tous les visages, ou la personne choisie (créée au besoin). */
  private target(s: EditSettings): FaceAdjust {
    const k = this.person();
    if (!s.portrait.per_person || k === null) return s.portrait.everyone;
    const key = String(k);
    s.portrait.people[key] ??= structuredClone(s.portrait.everyone);
    return s.portrait.people[key];
  }

  faceVal(part: FacePart, key: string): number {
    return (this.face()[part] as unknown as Record<string, number>)[key];
  }

  faceColor(key: string): string {
    return (this.face().makeup as unknown as Record<string, string>)[key];
  }

  setFace(part: FacePart, key: string, v: number): void {
    this.store.interacting.set(true);
    this.store.updateDraft((s) => ((this.target(s)[part] as unknown as Record<string, number>)[key] = v));
  }

  setFaceColor(key: string, v: string, label: string): void {
    this.store.updateDraft((s) => ((this.target(s).makeup as unknown as Record<string, string>)[key] = v));
    void this.store.commit(`Couleur : ${label.toLowerCase()}`);
  }

  setMoles(on: boolean): void {
    this.store.updateDraft((s) => (this.target(s).skin.keep_moles = on));
    void this.store.commit(on ? 'Garder les grains de beauté' : 'Retirer les grains de beauté');
  }

  setPerPerson(on: boolean): void {
    this.person.set(null);
    this.store.updateDraft((s) => (s.portrait.per_person = on));
    void this.store.commit(on ? 'Réglages par personne' : 'Mêmes réglages pour tous');
  }

  // --- effacement ----------------------------------------------------------------
  undoStroke(): void {
    this.store.updateDraft((s) => s.erase.strokes.pop());
    void this.store.commit('Annuler un trait');
  }

  // --- fond ---------------------------------------------------------------------
  setReplace(on: boolean): void {
    this.store.updateDraft((s) => (s.background.replace = on));
    void this.store.commit(on ? 'Remplacer le fond' : 'Fond d’origine');
  }

  setBgColor(c: string): void {
    this.store.updateDraft((s) => {
      s.background.color = c;
      s.background.replace = true;
    });
    void this.store.commit('Couleur du fond');
  }
}
