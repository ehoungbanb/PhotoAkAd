import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from './api.service';
import { ExportOptions, MODULE_LABELS, ModuleKey } from './models';
import { Store } from './store';

const MODULE_KEYS = Object.keys(MODULE_LABELS) as ModuleKey[];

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
  readonly value = signal('');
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
  readonly picked = signal(new Set<ModuleKey>(['base']));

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
        <app-folder-field #dest />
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
              <option value="png">PNG</option>
            </select>
          </label>
          @if (opts.format === 'jpeg') {
            <label class="field">Qualité JPEG : {{ opts.quality }}
              <input type="range" min="60" max="100" [(ngModel)]="opts.quality" name="quality" />
            </label>
            <label class="check"><input type="checkbox" [(ngModel)]="opts.keep_exif" name="exif" /> Garder les données EXIF</label>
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
