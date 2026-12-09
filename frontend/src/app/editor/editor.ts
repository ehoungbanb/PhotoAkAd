import { Component, HostListener, computed, inject, signal } from '@angular/core';
import { ApiService } from '../api.service';
import {
  Aspect,
  CurvesSettings,
  DEFAULT_SETTINGS,
  EditSettings,
  HUES,
  Hue,
  MODULE_LABELS,
  ModuleKey,
  Profile,
  isDefaultModule,
} from '../models';
import { Store } from '../store';
import { CurveEditor } from '../ui/curve';
import { Histogram } from '../ui/histogram';
import { Slider } from '../ui/slider';
import { RetouchPanels } from './retouch';
import { CompareMode, Viewer } from './viewer';

interface SliderDef {
  key: string;
  label: string;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  def?: number;
}

type ToneKey = 'shadows' | 'midtones' | 'highlights' | 'global';

const HUE_LABELS: Record<Hue, string> = {
  rouge: 'Rouges',
  orange: 'Oranges',
  jaune: 'Jaunes',
  vert: 'Verts',
  turquoise: 'Turquoises',
  bleu: 'Bleus',
  violet: 'Violets',
  magenta: 'Magentas',
};
const HUE_DOTS: Record<Hue, string> = {
  rouge: '#e5484d',
  orange: '#f08c3a',
  jaune: '#e8c94a',
  vert: '#4cb860',
  turquoise: '#3fb8c0',
  bleu: '#4a78e0',
  violet: '#8a5ad8',
  magenta: '#d34fb0',
};

@Component({
  selector: 'app-editor',
  imports: [Viewer, Slider, CurveEditor, Histogram, RetouchPanels],
  template: `
    <div class="editor">
      <div class="toolbar">
        <button (click)="store.view.set('bibliotheque')" title="Retour à la bibliothèque">← Bibliothèque</button>
        <button (click)="store.step(-1)" aria-label="Photo précédente">‹</button>
        <button (click)="store.step(1)" aria-label="Photo suivante">›</button>
        <span class="filename">{{ store.current()?.filename }}</span>
        @if (store.source()?.hdr) {
          <button
            class="hdr-toggle"
            [class.on]="store.hdrView()"
            (click)="store.hdrView.set(!store.hdrView())"
            [attr.aria-pressed]="store.hdrView()"
            title="Affichage HDR (carte de gain de l'iPhone) sur un écran compatible"
          >HDR</button>
        }
        <span class="spacer"></span>
        <div class="seg" role="group" aria-label="Comparaison">
          @for (m of modes; track m.key) {
            <button [class.on]="mode() === m.key" (click)="mode.set(m.key)" [disabled]="cropMode() || store.eraseMode()">{{ m.label }}</button>
          }
        </div>
        <div class="seg" role="group" aria-label="Zoom">
          <button [class.on]="zoom() === 'ajuster'" (click)="zoom.set('ajuster')">Ajuster</button>
          <button [class.on]="zoom() === '100'" (click)="zoom.set('100')">100 %</button>
        </div>
        <div class="undo-redo" role="group" aria-label="Historique">
          <button class="undo" (click)="store.history({ step: -1 })" [disabled]="!canUndo()" [title]="undoTitle()">
            <span aria-hidden="true">↶</span> Annuler
          </button>
          <button class="undo" (click)="store.history({ step: 1 })" [disabled]="!canRedo()" [title]="redoTitle()">
            Rétablir <span aria-hidden="true">↷</span>
          </button>
        </div>
        <button (click)="store.dialog.set('harmonize')" title="Même couleur de fond sur toute la série">Harmoniser…</button>
        <button class="primary" (click)="store.dialog.set('sync')">Synchroniser…</button>
      </div>

      <div class="workspace">
        <app-viewer #viewer [mode]="mode()" [zoom]="zoom()" [cropMode]="cropMode()" [peek]="peek()" />

        <aside class="panel" aria-label="Réglages">
          <app-histogram [src]="viewer.afterUrl()" [hdr]="!!store.source()?.hdr" />
          @if (store.draft(); as d) {
            <!-- Balance des blancs -->
            <section [class.closed]="!isOpen('wb')">
              <header>
                <button class="section-title" (click)="toggle('wb')" [attr.aria-expanded]="isOpen('wb')">
                  <span class="dot" [class.on]="!isDefault('wb')"></span>{{ labels.wb }}
                </button>
                <button class="link" (click)="resetModule('wb')" [disabled]="isDefault('wb')">Réinitialiser</button>
              </header>
              @if (isOpen('wb')) {
                <div class="row">
                  <button (click)="store.autoWb()" title="Rend neutres les zones claires (fond, blancs)">Auto</button>
                  <button
                    [class.on]="store.pipette()"
                    (click)="store.pipette.set(!store.pipette())"
                    title="Cliquer ensuite sur une zone qui doit être grise ou blanche"
                  >Pipette</button>
                </div>
                @if (store.pipette()) { <p class="hint">Clique sur un gris ou un blanc de la photo (Échap pour annuler).</p> }
                @for (s of wbSliders; track s.key) {
                  <app-slider [label]="s.label" [value]="val(d, 'wb', s.key)" (changing)="set('wb', s.key, $event)" (changed)="done(s.label)" />
                }
              }
            </section>

            <!-- Lumière -->
            <section [class.closed]="!isOpen('light')">
              <header>
                <button class="section-title" (click)="toggle('light')" [attr.aria-expanded]="isOpen('light')">
                  <span class="dot" [class.on]="!isDefault('light')"></span>{{ labels.light }}
                </button>
                <button class="link" (click)="resetModule('light')" [disabled]="isDefault('light')">Réinitialiser</button>
              </header>
              @if (isOpen('light')) {
                @if (store.source()?.kind === 'raw') {
                  <label class="field inline">Profil
                    <select [value]="d.light.profile" (change)="setProfile($any($event.target).value)" aria-label="Profil">
                      @for (p of profiles; track p.key) { <option [value]="p.key">{{ p.label }}</option> }
                    </select>
                  </label>
                  @if (d.light.profile === 'auto') {
                    <p class="hint">
                      @if (store.source()?.raw_auto) {
                        Calé sur le JPEG de l'appareil (écart moyen ΔE {{ fmt(store.source()?.de_auto) }}).
                      } @else {
                        Pas de JPEG intégré exploitable : profil Standard.
                      }
                    </p>
                  }
                }
                @for (s of lightSliders; track s.key) {
                  <app-slider
                    [label]="s.label" [value]="val(d, 'light', s.key)"
                    [min]="s.min ?? -100" [max]="s.max ?? 100" [step]="s.step ?? 1" [unit]="s.unit ?? ''"
                    (changing)="set('light', s.key, $event)" (changed)="done(s.label)"
                  />
                }
              }
            </section>

            <!-- Couleur -->
            <section [class.closed]="!isOpen('color')">
              <header>
                <button class="section-title" (click)="toggle('color')" [attr.aria-expanded]="isOpen('color')">
                  <span class="dot" [class.on]="!isDefault('color')"></span>{{ labels.color }}
                </button>
                <button class="link" (click)="resetModule('color')" [disabled]="isDefault('color')">Réinitialiser</button>
              </header>
              @if (isOpen('color')) {
                <app-slider label="Vibrance" [value]="d.color.vibrance" (changing)="set('color', 'vibrance', $event)" (changed)="done('Vibrance')" />
                <app-slider label="Saturation" [value]="d.color.saturation" (changing)="set('color', 'saturation', $event)" (changed)="done('Saturation')" />
                <div class="seg small tabs" role="group" aria-label="TSL">
                  @for (t of hslTabs; track t.key) {
                    <button [class.on]="hslTab() === t.key" (click)="hslTab.set(t.key)">{{ t.label }}</button>
                  }
                </div>
                @for (h of hues; track h) {
                  <div class="hue-row">
                    <span class="hue-dot" [style.background]="hueDots[h]"></span>
                    <app-slider
                      [label]="hueLabels[h] + ' · ' + hslTabLabel()"
                      [value]="d.color.hsl[h][hslTab()]"
                      (changing)="setHsl(h, $event)"
                      (changed)="done(hueLabels[h] + ' (' + hslTabLabel().toLowerCase() + ')')"
                    />
                  </div>
                }
              }
            </section>

            <!-- Courbes -->
            <section [class.closed]="!isOpen('curves')">
              <header>
                <button class="section-title" (click)="toggle('curves')" [attr.aria-expanded]="isOpen('curves')">
                  <span class="dot" [class.on]="!isDefault('curves')"></span>{{ labels.curves }}
                </button>
                <button class="link" (click)="resetModule('curves')" [disabled]="isDefault('curves')">Réinitialiser</button>
              </header>
              @if (isOpen('curves')) {
                <app-curve [value]="d.curves" (changing)="setCurves($event)" (changed)="done('Courbe')" />
              }
            </section>

            <!-- Étalonnage -->
            <section [class.closed]="!isOpen('grading')">
              <header>
                <button class="section-title" (click)="toggle('grading')" [attr.aria-expanded]="isOpen('grading')">
                  <span class="dot" [class.on]="!isDefault('grading')"></span>{{ labels.grading }}
                </button>
                <button class="link" (click)="resetModule('grading')" [disabled]="isDefault('grading')">Réinitialiser</button>
              </header>
              @if (isOpen('grading')) {
                <div class="seg small tabs" role="group" aria-label="Plage d'étalonnage">
                  @for (t of toneTabs; track t.key) {
                    <button [class.on]="toneTab() === t.key" (click)="toneTab.set(t.key)">
                      <span class="swatch" [style.background]="swatch(d, t.key)"></span>{{ t.label }}
                    </button>
                  }
                </div>
                <app-slider label="Teinte" [value]="d.grading[toneTab()].hue" [min]="0" [max]="360" unit="°"
                  (changing)="setTone('hue', $event)" (changed)="done('Étalonnage (teinte)')" />
                <div class="hue-track" aria-hidden="true"></div>
                <app-slider label="Intensité" [value]="d.grading[toneTab()].sat" [min]="0" [max]="100"
                  (changing)="setTone('sat', $event)" (changed)="done('Étalonnage (intensité)')" />
                <app-slider label="Luminance" [value]="d.grading[toneTab()].lum"
                  (changing)="setTone('lum', $event)" (changed)="done('Étalonnage (luminance)')" />
                <app-slider label="Fusion" [value]="d.grading.blending" [min]="0" [max]="100" [defaultValue]="50"
                  (changing)="set('grading', 'blending', $event)" (changed)="done('Étalonnage (fusion)')" />
                <app-slider label="Équilibre" [value]="d.grading.balance"
                  (changing)="set('grading', 'balance', $event)" (changed)="done('Étalonnage (équilibre)')" />
              }
            </section>

            <!-- Look -->
            <section [class.closed]="!isOpen('look')">
              <header>
                <button class="section-title" (click)="toggle('look')" [attr.aria-expanded]="isOpen('look')">
                  <span class="dot" [class.on]="!isDefault('look')"></span>{{ labels.look }}
                </button>
                <button class="link" (click)="resetModule('look')" [disabled]="isDefault('look')">Réinitialiser</button>
              </header>
              @if (isOpen('look')) {
                <div class="row">
                  <select [value]="d.look.lut_id ?? ''" (change)="setLut($any($event.target).value)" aria-label="LUT">
                    <option value="">Aucune LUT</option>
                    @for (l of store.luts(); track l.id) { <option [value]="l.id">{{ l.name }}</option> }
                  </select>
                  <button (click)="store.importLut()" title="Importer un fichier .cube (copié dans la bibliothèque)">Importer…</button>
                </div>
                <app-slider label="Intensité de la LUT" [value]="d.look.amount" [min]="0" [max]="100" [defaultValue]="100"
                  (changing)="set('look', 'amount', $event)" (changed)="done('Intensité de la LUT')" />
              }
            </section>

            <!-- Détail -->
            <section [class.closed]="!isOpen('detail')">
              <header>
                <button class="section-title" (click)="toggle('detail')" [attr.aria-expanded]="isOpen('detail')">
                  <span class="dot" [class.on]="!isDefault('detail')"></span>{{ labels.detail }}
                </button>
                <button class="link" (click)="resetModule('detail')" [disabled]="isDefault('detail')">Réinitialiser</button>
              </header>
              @if (isOpen('detail')) {
                @for (s of detailSliders; track s.key) {
                  <app-slider
                    [label]="s.label" [value]="val(d, 'detail', s.key)"
                    [min]="s.min ?? 0" [max]="s.max ?? 100" [step]="s.step ?? 1" [defaultValue]="s.def ?? 0"
                    (changing)="set('detail', s.key, $event)" (changed)="done(s.label)"
                  />
                }
              }
            </section>

            <!-- Grain -->
            <section [class.closed]="!isOpen('grain')">
              <header>
                <button class="section-title" (click)="toggle('grain')" [attr.aria-expanded]="isOpen('grain')">
                  <span class="dot" [class.on]="!isDefault('grain')"></span>{{ labels.grain }}
                </button>
                <button class="link" (click)="resetModule('grain')" [disabled]="isDefault('grain')">Réinitialiser</button>
              </header>
              @if (isOpen('grain')) {
                @for (s of grainSliders; track s.key) {
                  <app-slider
                    [label]="s.label" [value]="val(d, 'grain', s.key)" [min]="0" [max]="100" [defaultValue]="s.def ?? 0"
                    (changing)="set('grain', s.key, $event)" (changed)="done(s.label)"
                  />
                }
              }
            </section>

            <app-retouch-panels />

            <!-- Géométrie -->
            <section [class.closed]="!isOpen('geometry')">
              <header>
                <button class="section-title" (click)="toggle('geometry')" [attr.aria-expanded]="isOpen('geometry')">
                  <span class="dot" [class.on]="!isDefault('geometry')"></span>{{ labels.geometry }}
                </button>
                <button class="link" (click)="resetModule('geometry')" [disabled]="isDefault('geometry')">Réinitialiser</button>
              </header>
              @if (isOpen('geometry')) {
                <div class="chips" role="group" aria-label="Format">
                  @for (a of aspects; track a.key) {
                    <button [class.on]="d.geometry.aspect === a.key" (click)="setAspect(a.key)">{{ a.label }}</button>
                  }
                </div>
                <div class="row">
                  <button [class.on]="cropMode()" (click)="cropMode.set(!cropMode())">
                    {{ cropMode() ? 'Valider le cadre' : 'Recadrer' }}
                  </button>
                  <button (click)="turn(-1)" title="Pivoter à gauche" aria-label="Pivoter à gauche">↺</button>
                  <button (click)="turn(1)" title="Pivoter à droite" aria-label="Pivoter à droite">↻</button>
                  <button [class.on]="d.geometry.flip_h" (click)="flip()" title="Miroir horizontal" aria-label="Miroir horizontal">⇆</button>
                </div>
                <app-slider label="Redressement" [value]="d.geometry.angle" [min]="-45" [max]="45" [step]="0.1" unit="°"
                  (changing)="set('geometry', 'angle', $event)" (changed)="done('Redressement')" />
                <label class="check">
                  <input type="checkbox" [checked]="d.geometry.follow_face" (change)="setFollow($any($event.target).checked)" />
                  Cadrage qui suit le visage
                </label>
                @if (d.geometry.follow_face) {
                  <p class="hint">Le cadre est recalculé sur chaque photo : synchronise-le sur le lot pour des visages à la même place.</p>
                  <app-slider label="Taille du visage" [value]="d.geometry.face_size" [min]="5" [max]="100" unit=" %" [defaultValue]="30"
                    (changing)="set('geometry', 'face_size', $event)" (changed)="done('Taille du visage dans le cadre')" />
                  <app-slider label="Hauteur des yeux" [value]="pct(d.geometry.face_y)" [min]="0" [max]="100" unit=" %" [defaultValue]="30"
                    (changing)="set('geometry', 'face_y', $event / 100)" (changed)="done('Hauteur des yeux')" />
                  <app-slider label="Position horizontale" [value]="pct(d.geometry.face_x)" [min]="0" [max]="100" unit=" %" [defaultValue]="50"
                    (changing)="set('geometry', 'face_x', $event / 100)" (changed)="done('Position du visage')" />
                }
              }
            </section>

            <section>
              <header>
                <h3>Presets</h3>
                <button class="link" (click)="store.dialog.set('preset')">Enregistrer…</button>
              </header>
              <ul class="list">
                @for (p of store.presets(); track p.id) {
                  <li>
                    <span class="grow" [title]="p.description || presetModules(p.modules)">
                      {{ p.name }}@if (p.builtin) { <small class="builtin">fourni</small> }
                    </span>
                    <button class="small" (click)="store.applyPreset(p.id, [store.currentId()!])">Appliquer</button>
                    <button
                      class="small"
                      (click)="store.applyPreset(p.id, store.selectedIds())"
                      [disabled]="store.selectedIds().length < 2"
                      title="Appliquer à toute la sélection du bandeau"
                    >Sélection</button>
                    @if (!p.builtin) {
                      <button class="small danger" (click)="store.deletePreset(p.id)" aria-label="Supprimer le preset">✕</button>
                    }
                  </li>
                }
              </ul>
            </section>

            <section>
              <header><h3>Historique</h3></header>
              <ol class="list history">
                @for (h of store.edit()?.history ?? []; track $index) {
                  <li [class.on]="$index === store.edit()?.cursor" [class.future]="$index > (store.edit()?.cursor ?? 0)">
                    <button class="link" (click)="store.history({ to: $index })">{{ h.label }}</button>
                  </li>
                }
              </ol>
            </section>
          }
        </aside>
      </div>

      <div class="filmstrip" role="listbox" aria-label="Bandeau de photos" aria-multiselectable="true">
        @for (p of store.visiblePhotos(); track p.id) {
          <button
            class="film"
            role="option"
            [attr.aria-selected]="store.selection().selected.has(p.id)"
            [class.current]="p.id === store.currentId()"
            [class.selected]="store.selection().selected.has(p.id)"
            [disabled]="p.status !== 'prete'"
            [title]="p.filename"
            (click)="film($event, p.id)"
          >
            @if (p.status === 'prete') { <img [src]="api.thumbUrl(p)" [alt]="p.filename" loading="lazy" /> }
          </button>
        }
      </div>
    </div>
  `,
})
export class Editor {
  readonly store = inject(Store);
  readonly api = inject(ApiService);
  readonly labels = MODULE_LABELS;
  readonly hues = HUES;
  readonly hueLabels = HUE_LABELS;
  readonly hueDots = HUE_DOTS;

  readonly mode = signal<CompareMode>('rideau');
  readonly zoom = signal<'ajuster' | '100'>('ajuster');
  readonly cropMode = signal(false);
  readonly peek = signal(false);
  readonly open = signal(new Set<ModuleKey>(['wb', 'light', 'color']));
  readonly hslTab = signal<'hue' | 'sat' | 'lum'>('sat');
  readonly toneTab = signal<ToneKey>('midtones');

  readonly modes: { key: CompareMode; label: string }[] = [
    { key: 'apres', label: 'Après' },
    { key: 'rideau', label: 'Rideau' },
    { key: 'cote', label: 'Côte à côte' },
  ];
  readonly aspects: { key: Aspect; label: string }[] = [
    { key: 'original', label: 'Original' },
    { key: 'libre', label: 'Libre' },
    { key: '4:5', label: '4:5' },
    { key: '9:16', label: '9:16' },
    { key: '1:1', label: '1:1' },
    { key: '2:3', label: '2:3' },
    { key: '3:2', label: '3:2' },
    { key: '16:9', label: '16:9' },
  ];
  readonly profiles: { key: Profile; label: string }[] = [
    { key: 'auto', label: "Auto (comme l'appareil)" },
    { key: 'neutre', label: 'Neutre' },
    { key: 'standard', label: 'Standard' },
    { key: 'vif', label: 'Vif' },
    { key: 'portrait', label: 'Portrait' },
  ];
  readonly wbSliders: SliderDef[] = [
    { key: 'temperature', label: 'Température' },
    { key: 'tint', label: 'Teinte' },
  ];
  readonly lightSliders: SliderDef[] = [
    { key: 'exposure', label: 'Exposition', min: -4, max: 4, step: 0.01, unit: ' IL' },
    { key: 'contrast', label: 'Contraste' },
    { key: 'highlights', label: 'Hautes lumières' },
    { key: 'shadows', label: 'Ombres' },
    { key: 'whites', label: 'Blancs' },
    { key: 'blacks', label: 'Noirs' },
  ];
  readonly detailSliders: SliderDef[] = [
    { key: 'sharpen', label: 'Netteté', max: 150 },
    { key: 'radius', label: 'Rayon', min: 0.5, max: 3, step: 0.1, def: 1 },
    { key: 'masking', label: 'Masque' },
    { key: 'noise', label: 'Bruit (luminance)' },
    { key: 'color_noise', label: 'Bruit (couleur)' },
  ];
  readonly grainSliders: SliderDef[] = [
    { key: 'amount', label: 'Quantité de grain' },
    { key: 'size', label: 'Taille du grain', def: 25 },
    { key: 'roughness', label: 'Irrégularité', def: 50 },
  ];
  readonly hslTabs = [
    { key: 'hue' as const, label: 'Teinte' },
    { key: 'sat' as const, label: 'Saturation' },
    { key: 'lum' as const, label: 'Luminance' },
  ];
  readonly toneTabs: { key: ToneKey; label: string }[] = [
    { key: 'shadows', label: 'Ombres' },
    { key: 'midtones', label: 'Moyens' },
    { key: 'highlights', label: 'Lumières' },
    { key: 'global', label: 'Global' },
  ];
  readonly hslTabLabel = computed(() => this.hslTabs.find((t) => t.key === this.hslTab())!.label);

  readonly canUndo = computed(() => (this.store.edit()?.cursor ?? 0) > 0);
  readonly canRedo = computed(() => {
    const e = this.store.edit();
    return !!e && e.cursor < e.history.length - 1;
  });
  readonly undoTitle = computed(() => {
    const e = this.store.edit();
    return this.canUndo() && e ? `Annuler « ${e.history[e.cursor].label} » (⌘Z)` : 'Rien à annuler';
  });
  readonly redoTitle = computed(() => {
    const e = this.store.edit();
    return this.canRedo() && e ? `Rétablir « ${e.history[e.cursor + 1].label} » (⇧⌘Z)` : 'Rien à rétablir';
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

  isDefault(m: ModuleKey): boolean {
    const d = this.store.draft();
    return !d || isDefaultModule(d, m);
  }

  val(d: EditSettings, m: ModuleKey, key: string): number {
    return (d[m] as unknown as Record<string, number>)[key];
  }

  fmt(v: number | null | undefined): string {
    return v == null ? '—' : v.toFixed(1).replace('.', ',');
  }

  /** Pendant un glissement : brouillon + aperçu allégé. */
  set(m: ModuleKey, key: string, v: number): void {
    this.store.interacting.set(true);
    this.store.updateDraft((s) => ((s[m] as unknown as Record<string, number>)[key] = v));
  }

  /** Au relâcher : enregistrement (une entrée d'historique) et aperçu net. */
  done(label: string): void {
    this.store.interacting.set(false);
    void this.store.commit(label);
  }

  setHsl(h: Hue, v: number): void {
    const tab = this.hslTab();
    this.store.interacting.set(true);
    this.store.updateDraft((s) => (s.color.hsl[h][tab] = v));
  }

  setTone(field: 'hue' | 'sat' | 'lum', v: number): void {
    const tone = this.toneTab();
    this.store.interacting.set(true);
    this.store.updateDraft((s) => (s.grading[tone][field] = v));
  }

  swatch(d: EditSettings, t: ToneKey): string {
    const tone = d.grading[t];
    return tone.sat ? `hsl(${tone.hue} ${Math.min(100, 30 + tone.sat)}% 50%)` : 'transparent';
  }

  setCurves(c: CurvesSettings): void {
    this.store.interacting.set(true);
    this.store.updateDraft((s) => (s.curves = c));
  }

  setProfile(p: Profile): void {
    this.store.updateDraft((s) => (s.light.profile = p));
    void this.store.commit(`Profil ${this.profiles.find((x) => x.key === p)?.label ?? p}`);
  }

  setLut(id: string): void {
    const lut = this.store.luts().find((l) => l.id === id);
    this.store.updateDraft((s) => (s.look = { lut_id: lut?.id ?? null, lut_name: lut?.name ?? null, amount: s.look.amount }));
    void this.store.commit(lut ? `Look « ${lut.name} »` : 'Sans LUT');
  }

  setAspect(a: Aspect): void {
    this.store.updateDraft((s) => {
      s.geometry.aspect = a;
      s.geometry.crop = null; // nouveau cadre centré au bon format
    });
    void this.store.commit(`Format ${a === 'original' ? 'original' : a}`);
  }

  pct(v: number): number {
    return Math.round(v * 100);
  }

  setFollow(on: boolean): void {
    this.cropMode.set(false);
    this.store.updateDraft((s) => {
      s.geometry.follow_face = on;
      if (on && s.geometry.aspect === 'original') s.geometry.aspect = '4:5';
    });
    void this.store.commit(on ? 'Cadrage qui suit le visage' : 'Cadrage libre');
  }

  turn(dir: 1 | -1): void {
    this.store.updateDraft((s) => {
      s.geometry.quarter_turns = (s.geometry.quarter_turns + dir + 4) % 4;
      s.geometry.crop = null;
    });
    void this.store.commit('Rotation');
  }

  flip(): void {
    this.store.updateDraft((s) => {
      s.geometry.flip_h = !s.geometry.flip_h;
      s.geometry.crop = null;
    });
    void this.store.commit('Miroir');
  }

  resetModule(m: ModuleKey): void {
    this.store.updateDraft((s) => {
      (s as unknown as Record<string, unknown>)[m] = structuredClone(DEFAULT_SETTINGS[m]);
    });
    void this.store.commit(`Réinitialiser ${MODULE_LABELS[m].toLowerCase()}`);
  }

  presetModules(mods: object): string {
    return Object.keys(mods)
      .map((k) => MODULE_LABELS[k as ModuleKey] ?? k)
      .join(', ');
  }

  film(ev: MouseEvent, id: string): void {
    if (ev.metaKey || ev.ctrlKey || ev.shiftKey) {
      this.store.click(id, { toggle: ev.metaKey || ev.ctrlKey, range: ev.shiftKey });
    } else {
      void this.store.openEditor(id);
    }
  }

  @HostListener('window:keydown', ['$event'])
  onKey(ev: KeyboardEvent): void {
    const target = ev.target as HTMLElement;
    if (this.store.dialog() || target.tagName === 'INPUT' || target.tagName === 'SELECT') return;
    if (target.getAttribute('role') === 'slider' && ev.key.startsWith('Arrow')) return;
    const mod = ev.metaKey || ev.ctrlKey;
    if (mod && ev.key.toLowerCase() === 'z') {
      ev.preventDefault();
      void this.store.history({ step: ev.shiftKey ? 1 : -1 });
    } else if (ev.key === 'ArrowRight') void this.store.step(1);
    else if (ev.key === 'ArrowLeft') void this.store.step(-1);
    else if (ev.key === '\\') this.peek.set(true);
    else if (ev.key === 'Escape') {
      if (this.store.pipette()) this.store.pipette.set(false);
      else if (this.store.eraseMode()) this.store.eraseMode.set(false);
      else if (this.cropMode()) this.cropMode.set(false);
    }
  }

  @HostListener('window:keyup', ['$event'])
  onKeyUp(ev: KeyboardEvent): void {
    if (ev.key === '\\') this.peek.set(false);
  }
}
