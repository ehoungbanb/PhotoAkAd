import { Component, HostListener, computed, inject, signal } from '@angular/core';
import { ApiService } from '../api.service';
import { Aspect, BaseSettings, DEFAULT_SETTINGS, MODULE_LABELS, ModuleKey } from '../models';
import { Store } from '../store';
import { Slider } from '../ui/slider';
import { CompareMode, Viewer } from './viewer';

interface SliderDef {
  key: keyof BaseSettings;
  label: string;
}

@Component({
  selector: 'app-editor',
  imports: [Viewer, Slider],
  template: `
    <div class="editor">
      <div class="toolbar">
        <button (click)="store.view.set('bibliotheque')" title="Retour à la bibliothèque">← Bibliothèque</button>
        <button (click)="store.step(-1)" aria-label="Photo précédente">‹</button>
        <button (click)="store.step(1)" aria-label="Photo suivante">›</button>
        <span class="filename">{{ store.current()?.filename }}</span>
        <span class="spacer"></span>
        <div class="seg" role="group" aria-label="Comparaison">
          @for (m of modes; track m.key) {
            <button [class.on]="mode() === m.key" (click)="mode.set(m.key)" [disabled]="cropMode()">{{ m.label }}</button>
          }
        </div>
        <div class="seg" role="group" aria-label="Zoom">
          <button [class.on]="zoom() === 'ajuster'" (click)="zoom.set('ajuster')">Ajuster</button>
          <button [class.on]="zoom() === '100'" (click)="zoom.set('100')">100 %</button>
        </div>
        <button (click)="store.history({ step: -1 })" [disabled]="!canUndo()" title="Annuler (⌘Z)">↶</button>
        <button (click)="store.history({ step: 1 })" [disabled]="!canRedo()" title="Rétablir (⇧⌘Z)">↷</button>
        <button class="primary" (click)="store.dialog.set('sync')">Synchroniser…</button>
      </div>

      <div class="workspace">
        <app-viewer [mode]="mode()" [zoom]="zoom()" [cropMode]="cropMode()" [peek]="peek()" />

        <aside class="panel" aria-label="Réglages">
          @if (store.draft(); as d) {
            <section>
              <header>
                <h3>{{ labels.base }}</h3>
                <button class="link" (click)="resetModule('base')">Réinitialiser</button>
              </header>
              <p class="hint">Provisoire : remplacé par le module Couleur en Phase 2.</p>
              @for (s of baseSliders; track s.key) {
                <app-slider
                  [label]="s.label"
                  [value]="d.base[s.key]"
                  (changing)="setBase(s.key, $event)"
                  (changed)="store.commit(s.label)"
                />
              }
            </section>

            <section>
              <header>
                <h3>{{ labels.geometry }}</h3>
                <button class="link" (click)="resetModule('geometry')">Réinitialiser</button>
              </header>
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
              <app-slider
                label="Redressement"
                [value]="d.geometry.angle"
                [min]="-45"
                [max]="45"
                [step]="0.1"
                unit="°"
                (changing)="setAngle($event)"
                (changed)="store.commit('Redressement')"
              />
            </section>

            <section>
              <header>
                <h3>Presets</h3>
                <button class="link" (click)="store.dialog.set('preset')">Enregistrer…</button>
              </header>
              @if (!store.presets().length) {
                <p class="hint">Aucun preset. Règle cette photo puis « Enregistrer… ».</p>
              }
              <ul class="list">
                @for (p of store.presets(); track p.id) {
                  <li>
                    <span class="grow" [title]="presetModules(p.modules)">{{ p.name }}</span>
                    <button class="small" (click)="store.applyPreset(p.id, [store.currentId()!])">Appliquer</button>
                    <button
                      class="small"
                      (click)="store.applyPreset(p.id, store.selectedIds())"
                      [disabled]="store.selectedIds().length < 2"
                      title="Appliquer à toute la sélection du bandeau"
                    >Sélection</button>
                    <button class="small danger" (click)="store.deletePreset(p.id)" aria-label="Supprimer le preset">✕</button>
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

  readonly mode = signal<CompareMode>('rideau');
  readonly zoom = signal<'ajuster' | '100'>('ajuster');
  readonly cropMode = signal(false);
  readonly peek = signal(false);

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
  readonly baseSliders: SliderDef[] = [
    { key: 'exposure', label: 'Exposition' },
    { key: 'contrast', label: 'Contraste' },
    { key: 'temperature', label: 'Température' },
    { key: 'tint', label: 'Teinte' },
    { key: 'saturation', label: 'Saturation' },
  ];

  readonly canUndo = computed(() => (this.store.edit()?.cursor ?? 0) > 0);
  readonly canRedo = computed(() => {
    const e = this.store.edit();
    return !!e && e.cursor < e.history.length - 1;
  });

  setBase(key: keyof BaseSettings, v: number): void {
    this.store.updateDraft((s) => (s.base[key] = v));
  }

  setAngle(v: number): void {
    this.store.updateDraft((s) => (s.geometry.angle = v));
  }

  setAspect(a: Aspect): void {
    this.store.updateDraft((s) => {
      s.geometry.aspect = a;
      s.geometry.crop = null; // nouveau cadre centré au bon format
    });
    this.store.commit(`Format ${a === 'original' ? 'original' : a}`);
  }

  turn(dir: 1 | -1): void {
    this.store.updateDraft((s) => {
      s.geometry.quarter_turns = (s.geometry.quarter_turns + dir + 4) % 4;
      s.geometry.crop = null;
    });
    this.store.commit('Rotation');
  }

  flip(): void {
    this.store.updateDraft((s) => {
      s.geometry.flip_h = !s.geometry.flip_h;
      s.geometry.crop = null;
    });
    this.store.commit('Miroir');
  }

  resetModule(m: ModuleKey): void {
    this.store.updateDraft((s) => {
      (s as unknown as Record<string, unknown>)[m] = structuredClone(DEFAULT_SETTINGS[m]);
    });
    this.store.commit(`Réinitialiser ${MODULE_LABELS[m].toLowerCase()}`);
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
      this.store.openEditor(id);
    }
  }

  @HostListener('window:keydown', ['$event'])
  onKey(ev: KeyboardEvent): void {
    if (this.store.dialog() || (ev.target as HTMLElement).tagName === 'INPUT') return;
    const mod = ev.metaKey || ev.ctrlKey;
    if (mod && ev.key.toLowerCase() === 'z') {
      ev.preventDefault();
      this.store.history({ step: ev.shiftKey ? 1 : -1 });
    } else if (ev.key === 'ArrowRight') this.store.step(1);
    else if (ev.key === 'ArrowLeft') this.store.step(-1);
    else if (ev.key === '\\') this.peek.set(true);
    else if (ev.key === 'Escape' && this.cropMode()) this.cropMode.set(false);
  }

  @HostListener('window:keyup', ['$event'])
  onKeyUp(ev: KeyboardEvent): void {
    if (ev.key === '\\') this.peek.set(false);
  }
}
