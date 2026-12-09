import { Component, computed, inject, input, linkedSignal, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from './api.service';
import { CullResult, ExportOptions, HarmonizeResult, MODULE_LABELS, ModuleKey } from './models';
import { Store } from './store';

const MODULE_KEYS = Object.keys(MODULE_LABELS) as ModuleKey[];
/** Par défaut : tout sauf le cadrage et l'effacement (propres à chaque photo). */
const COLOR_MODULES = MODULE_KEYS.filter((m) => m !== 'geometry' && m !== 'erase');

@Component({
  selector: 'app-folder-field',
  imports: [FormsModule],
  template: `
    <div class="folder-field">
      <input type="text" [ngModel]="value()" (ngModelChange)="value.set($event)" [placeholder]="placeholder" aria-label="Chemin du dossier" />
      <button type="button" (click)="choose()">Choisir…</button>
    </div>
  `,
})
export class FolderField {
  private api = inject(ApiService);
  readonly initial = input('');
  readonly value = linkedSignal(() => this.initial());
  placeholder = '/Users/…/Photos/Séance';

  async choose(): Promise<void> {
    const res = await this.api.chooseFolder();
    if (res.path) this.value.set(res.path);
  }
}

@Component({
  selector: 'app-import-dialog',
  imports: [FormsModule, FolderField],
  template: `
    <div class="modal-backdrop" (click)="close()">
      <form class="modal" (click)="$event.stopPropagation()" (submit)="$event.preventDefault(); go(field.value())">
        <h2>Importer un dossier</h2>
        <p class="hint">JPEG, PNG, HEIC et RAW. Les photos restent à leur place et ne sont jamais modifiées.</p>
        <app-folder-field #field />
        <label class="check"><input type="checkbox" [(ngModel)]="recursive" name="rec" /> Inclure les sous-dossiers</label>
        @if (error()) { <p class="error">{{ error() }}</p> }
        <div class="actions">
          <button type="button" (click)="close()">Annuler</button>
          <button class="primary" type="submit" [disabled]="!field.value()">Importer</button>
        </div>
      </form>
    </div>
  `,
})
export class ImportDialog {
  private store = inject(Store);
  recursive = true;
  readonly error = signal<string | null>(null);

  async go(path: string): Promise<void> {
    try {
      await this.store.importFolder(path.trim(), this.recursive);
      this.close();
    } catch (e: unknown) {
      this.error.set((e as { error?: { detail?: string } }).error?.detail ?? 'Import impossible');
    }
  }

  close(): void {
    this.store.dialog.set(null);
  }
}

@Component({
  selector: 'app-modules-picker',
  template: `
    <fieldset class="modules">
      <legend>Modules</legend>
      @for (m of keys; track m) {
        <label class="check">
          <input type="checkbox" [checked]="picked().has(m)" (change)="toggle(m)" />
          {{ labels[m] }}
        </label>
      }
    </fieldset>
  `,
})
export class ModulesPicker {
  readonly keys = MODULE_KEYS;
  readonly labels = MODULE_LABELS;
  readonly picked = signal(new Set<ModuleKey>(COLOR_MODULES));

  toggle(m: ModuleKey): void {
    const next = new Set(this.picked());
    if (next.has(m)) next.delete(m);
    else next.add(m);
    this.picked.set(next);
  }

  list(): ModuleKey[] {
    return this.keys.filter((k) => this.picked().has(k));
  }
}

@Component({
  selector: 'app-sync-dialog',
  imports: [ModulesPicker],
  template: `
    <div class="modal-backdrop" (click)="close()">
      <div class="modal" (click)="$event.stopPropagation()">
        <h2>Synchroniser les réglages</h2>
        <p class="hint">
          Copie les réglages de <strong>{{ store.current()?.filename }}</strong> sur d'autres photos, module par module.
        </p>
        <app-modules-picker #mods />
        <fieldset>
          <legend>Photos</legend>
          <label class="check">
            <input type="radio" name="scope" [checked]="scope() === 'selection'" (change)="scope.set('selection')" [disabled]="!selectionCount()" />
            Sélection du bandeau ({{ selectionCount() }}) — ⌘clic ou ⇧clic pour sélectionner
          </label>
          <label class="check">
            <input type="radio" name="scope" [checked]="scope() === 'tout'" (change)="scope.set('tout')" />
            Tout le lot ({{ allCount() }})
          </label>
        </fieldset>
        <div class="actions">
          <button (click)="close()">Annuler</button>
          <button class="primary" [disabled]="!mods.picked().size" (click)="go(mods.list())">Synchroniser</button>
        </div>
      </div>
    </div>
  `,
})
export class SyncDialog {
  readonly store = inject(Store);
  private targets = computed(() => this.store.selectedIds().filter((id) => id !== this.store.currentId()));
  readonly selectionCount = computed(() => this.targets().length);
  readonly allCount = computed(() => this.store.readyIds().filter((id) => id !== this.store.currentId()).length);
  readonly scope = signal<'selection' | 'tout'>(this.targets().length ? 'selection' : 'tout');

  async go(modules: ModuleKey[]): Promise<void> {
    const ids = this.scope() === 'tout' ? this.store.readyIds() : this.targets();
    this.close();
    await this.store.sync(modules, ids);
  }

  close(): void {
    this.store.dialog.set(null);
  }
}

@Component({
  selector: 'app-preset-dialog',
  imports: [FormsModule, ModulesPicker],
  template: `
    <div class="modal-backdrop" (click)="close()">
      <form class="modal" (click)="$event.stopPropagation()" (submit)="$event.preventDefault(); go(mods.list())">
        <h2>Enregistrer un preset</h2>
        <label class="field">Nom <input type="text" [(ngModel)]="name" name="name" required /></label>
        <app-modules-picker #mods />
        <div class="actions">
          <button type="button" (click)="close()">Annuler</button>
          <button class="primary" type="submit" [disabled]="!name.trim() || !mods.picked().size">Enregistrer</button>
        </div>
      </form>
    </div>
  `,
})
export class PresetDialog {
  private store = inject(Store);
  name = '';

  async go(modules: ModuleKey[]): Promise<void> {
    const name = this.name.trim();
    this.close();
    await this.store.createPreset(name, modules);
  }

  close(): void {
    this.store.dialog.set(null);
  }
}

@Component({
  selector: 'app-export-dialog',
  imports: [FormsModule, FolderField],
  template: `
    <div class="modal-backdrop" (click)="close()">
      <form class="modal wide" (click)="$event.stopPropagation()" (submit)="$event.preventDefault(); go(dest.value())">
        <h2>Exporter</h2>
        <p class="hint">Les photos sont écrites dans un nouveau dossier ; un fichier existant n'est jamais remplacé.</p>
        <label class="field">Dossier de sortie</label>
        <app-folder-field #dest [initial]="store.collection()?.export_dir ?? ''" />
        <div class="grid2">
          <label class="field">Photos
            <select [(ngModel)]="scope" name="scope">
              <option value="selection" [disabled]="!store.selectedIds().length">Sélection ({{ store.selectedIds().length }})</option>
              <option value="tout">Tout le lot ({{ store.readyIds().length }})</option>
            </select>
          </label>
          <label class="field">Format de fichier
            <select [(ngModel)]="opts.format" name="format">
              <option value="jpeg">JPEG</option>
              <option value="heic">HEIC</option>
              <option value="png">PNG</option>
            </select>
          </label>
          <label class="field">Espace couleur
            <select [(ngModel)]="opts.space" name="space">
              <option value="p3">Display P3 (iPhone, Instagram, Mac)</option>
              <option value="srgb">sRGB (web, impression grand public)</option>
            </select>
          </label>
          @if (opts.format !== 'png') {
            <label class="field">Qualité : {{ opts.quality }}
              <input type="range" min="60" max="100" [(ngModel)]="opts.quality" name="quality" />
            </label>
            <label class="check"><input type="checkbox" [(ngModel)]="opts.keep_exif" name="exif" /> Garder les données EXIF</label>
            <label class="check" title="Les photos HDR d'iPhone gardent leur éclat sur les écrans compatibles (SDR ailleurs)">
              <input type="checkbox" [(ngModel)]="opts.hdr" name="hdr" /> HDR (carte de gain) pour les photos HDR
            </label>
          } @else {
            <label class="field">Profondeur PNG
              <select [(ngModel)]="opts.png_bits" name="bits">
                <option [ngValue]="8">8 bits</option>
                <option [ngValue]="16">16 bits</option>
              </select>
            </label>
          }
          <label class="field">Format réseaux
            <select [(ngModel)]="opts.social" name="social">
              <option value="aucun">Cadre de la retouche</option>
              <option value="4:5">Instagram 4:5</option>
              <option value="9:16">TikTok / Story 9:16</option>
              <option value="1:1">Carré 1:1</option>
            </select>
          </label>
          <label class="field">Taille (grand côté, px)
            <input type="number" min="64" placeholder="Taille d'origine" [(ngModel)]="opts.long_edge" name="size" />
          </label>
          <label class="field">Nom des fichiers
            <input type="text" [(ngModel)]="opts.template" name="tpl" />
            <small>{{ '{nom}' }} {{ '{n}' }} {{ '{date}' }} {{ '{collection}' }} {{ '{format}' }}</small>
          </label>
        </div>
        @if (error()) { <p class="error">{{ error() }}</p> }
        <div class="actions">
          <button type="button" (click)="close()">Annuler</button>
          <button class="primary" type="submit" [disabled]="!dest.value()">Exporter</button>
        </div>
      </form>
    </div>
  `,
})
export class ExportDialog {
  readonly store = inject(Store);
  readonly error = signal<string | null>(null);
  scope: 'selection' | 'tout' = this.store.selectedIds().length > 1 ? 'selection' : 'tout';
  opts: ExportOptions = {
    dest: '',
    format: 'jpeg',
    space: 'p3',
    hdr: true,
    quality: 92,
    png_bits: 8,
    long_edge: null,
    social: 'aucun',
    template: '{nom}',
    keep_exif: true,
  };

  async go(dest: string): Promise<void> {
    const ids = this.scope === 'tout' ? this.store.readyIds() : this.store.selectedIds();
    try {
      await this.store.export(ids, { ...this.opts, dest: dest.trim(), long_edge: this.opts.long_edge || null });
      this.close();
    } catch (e: unknown) {
      this.error.set((e as { error?: { detail?: string } }).error?.detail ?? 'Export impossible');
    }
  }

  close(): void {
    this.store.dialog.set(null);
  }
}

@Component({
  selector: 'app-harmonize-dialog',
  template: `
    <div class="modal-backdrop" (click)="close()">
      <div class="modal wide" (click)="$event.stopPropagation()">
        <h2>Harmoniser le lot</h2>
        <p class="hint">
          Donne au fond de chaque photo la même couleur et la même luminosité que sur
          <strong>{{ store.current()?.filename }}</strong>. Seuls la température, la teinte et l'exposition sont ajustées ;
          tout reste modifiable au curseur.
        </p>
        @if (!result()) {
          <fieldset>
            <legend>Photos</legend>
            <label class="check">
              <input type="radio" name="hscope" [checked]="scope() === 'selection'" (change)="scope.set('selection')" [disabled]="!selectionCount()" />
              Sélection du bandeau ({{ selectionCount() }})
            </label>
            <label class="check">
              <input type="radio" name="hscope" [checked]="scope() === 'tout'" (change)="scope.set('tout')" />
              Tout le lot ({{ allCount() }})
            </label>
          </fieldset>
          <div class="actions">
            <button (click)="close()">Annuler</button>
            <button class="primary" [disabled]="busy()" (click)="go()">{{ busy() ? 'Calcul…' : 'Harmoniser' }}</button>
          </div>
        } @else {
          <table class="results">
            <thead><tr><th>Photo</th><th>Écart de fond (ΔE)</th><th></th></tr></thead>
            <tbody>
              @for (r of result()!.results; track r.id) {
                <tr [class.warn]="!r.fiable || r.ecart > 2">
                  <td>{{ r.filename }}</td>
                  <td>{{ r.ecart.toFixed(1).replace('.', ',') }}</td>
                  <td>{{ !r.fiable ? 'fond peu visible, à vérifier' : r.ecart > 2 ? 'écart visible' : 'identique à l\'œil' }}</td>
                </tr>
              }
            </tbody>
          </table>
          <p class="hint">ΔE &lt; 1 : différence invisible ; 1 à 2 : à peine perceptible.</p>
          <div class="actions"><button class="primary" (click)="close()">Fermer</button></div>
        }
      </div>
    </div>
  `,
})
export class HarmonizeDialog {
  readonly store = inject(Store);
  private targets = computed(() => this.store.selectedIds().filter((id) => id !== this.store.currentId()));
  readonly selectionCount = computed(() => this.targets().length);
  readonly allCount = computed(() => this.store.readyIds().filter((id) => id !== this.store.currentId()).length);
  readonly scope = signal<'selection' | 'tout'>(this.targets().length ? 'selection' : 'tout');
  readonly busy = signal(false);
  readonly result = signal<HarmonizeResult | null>(null);

  async go(): Promise<void> {
    const ids = this.scope() === 'tout' ? this.store.readyIds() : this.targets();
    this.busy.set(true);
    try {
      this.result.set(await this.store.harmonize(ids));
    } finally {
      this.busy.set(false);
    }
  }

  close(): void {
    this.store.dialog.set(null);
  }
}

@Component({
  selector: 'app-cull-dialog',
  template: `
    <div class="modal-backdrop" (click)="close()">
      <div class="modal wide" (click)="$event.stopPropagation()">
        <h2>Tri automatique</h2>
        <p class="hint">
          Repère les photos floues, les yeux fermés et les doublons (la plus nette de chaque groupe est gardée).
          Rien n'est supprimé : tu choisis ce qui est rejeté.
        </p>
        @if (!results()) {
          <p>{{ running() ? 'Analyse en cours…' : targets().length + ' photo(s) à trier.' }}</p>
          <div class="actions">
            <button (click)="close()">Annuler</button>
            <button class="primary" [disabled]="running() || !targets().length" (click)="run()">Lancer le tri</button>
          </div>
        } @else {
          <p>
            {{ results()!.length }} photo(s) : {{ count('floue') }} floue(s), {{ count('yeux fermés') }} yeux fermés,
            {{ count('doublon') }} doublon(s) moins bons.
          </p>
          <label class="check"><input type="checkbox" [checked]="rejectBlur()" (change)="rejectBlur.set(!rejectBlur())" /> Rejeter les floues</label>
          <label class="check"><input type="checkbox" [checked]="rejectBlink()" (change)="rejectBlink.set(!rejectBlink())" /> Rejeter les yeux fermés</label>
          <label class="check"><input type="checkbox" [checked]="rejectDup()" (change)="rejectDup.set(!rejectDup())" /> Rejeter les doublons moins bons</label>
          <label class="check"><input type="checkbox" [checked]="pickBest()" (change)="pickBest.set(!pickBest())" /> Retenir la meilleure de chaque groupe</label>
          <div class="cull-list">
            @for (r of results(); track r.pid) {
              <figure [class.bad]="rejected().has(r.pid)" [class.best]="r.group >= 0 && r.best">
                @if (photo(r.pid); as p) { <img [src]="api.thumbUrl(p)" [alt]="p.filename" /> }
                <figcaption>
                  {{ photo(r.pid)?.filename }}<br />
                  netteté {{ (r.sharpness * 100).toFixed(0) }} %
                  @if (r.reasons.length) { · {{ r.reasons.join(', ') }} }
                </figcaption>
              </figure>
            }
          </div>
          <div class="actions">
            <button (click)="close()">Fermer</button>
            <button class="primary" (click)="apply()">Appliquer ({{ rejected().size }} rejet(s))</button>
          </div>
        }
      </div>
    </div>
  `,
})
export class CullDialog {
  readonly store = inject(Store);
  readonly api = inject(ApiService);
  readonly running = signal(false);
  readonly targets = computed(() => {
    const sel = this.store.selectedIds().filter((id) => this.store.readyIds().includes(id));
    return sel.length > 1 ? sel : this.store.readyIds();
  });
  readonly results = computed<CullResult[] | null>(() => this.store.cullResults());
  readonly rejectBlur = signal(true);
  readonly rejectBlink = signal(true);
  readonly rejectDup = signal(true);
  readonly pickBest = signal(false);
  readonly rejected = computed(() => {
    const out = new Set<string>();
    for (const r of this.results() ?? []) {
      if ((this.rejectBlur() && r.reasons.includes('floue')) || (this.rejectBlink() && r.eyes_closed) ||
        (this.rejectDup() && r.reasons.includes('doublon'))) out.add(r.pid);
    }
    return out;
  });

  constructor() {
    this.store.cullResults.set(null);
  }

  photo(pid: string) {
    return this.store.photos().find((p) => p.id === pid);
  }

  count(reason: string): number {
    return (this.results() ?? []).filter((r) => r.reasons.includes(reason)).length;
  }

  async run(): Promise<void> {
    this.running.set(true);
    try {
      await this.store.cull(this.targets());
    } finally {
      this.running.set(false);
    }
  }

  async apply(): Promise<void> {
    const rej = [...this.rejected()];
    const pick = this.pickBest()
      ? (this.results() ?? []).filter((r) => r.group >= 0 && r.best && !this.rejected().has(r.pid)).map((r) => r.pid)
      : [];
    await this.store.applyCull(rej, pick);
    this.close();
  }

  close(): void {
    this.store.dialog.set(null);
  }
}
