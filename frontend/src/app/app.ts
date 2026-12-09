import { Component, HostListener, OnInit, inject } from '@angular/core';
import { CullDialog, ExportDialog, HarmonizeDialog, ImportDialog, PresetDialog, SyncDialog } from './dialogs';
import { Editor } from './editor/editor';
import { Library } from './library/library';
import { Store } from './store';

@Component({
  selector: 'app-root',
  imports: [Library, Editor, ImportDialog, ExportDialog, SyncDialog, PresetDialog, HarmonizeDialog, CullDialog],
  template: `
    <header class="topbar">
      <span class="logo">Photo<b>AKAD</b></span>
      <select
        class="collection"
        aria-label="Dossier"
        [value]="store.collectionId() ?? ''"
        (change)="store.openCollection(+$any($event.target).value)"
        [disabled]="!store.collections().length"
      >
        @for (c of store.collections(); track c.id) {
          <option [value]="c.id">{{ c.name }} — {{ c.ready }}/{{ c.count }}</option>
        } @empty {
          <option value="">Aucun dossier</option>
        }
      </select>
      <button (click)="store.dialog.set('import')">Importer un dossier</button>
      @if (store.collection(); as c) {
        <button class="link danger" (click)="remove(c.id, c.name)" title="Retire le dossier du catalogue, sans toucher aux originaux">
          Retirer
        </button>
      }
      <span class="spacer"></span>
      <nav class="seg" aria-label="Vue">
        <button [class.on]="store.view() === 'bibliotheque'" (click)="store.view.set('bibliotheque')">Bibliothèque</button>
        <button
          [class.on]="store.view() === 'retouche'"
          [disabled]="!store.readyIds().length"
          (click)="store.currentId() ? store.view.set('retouche') : store.openEditor(store.readyIds()[0])"
        >Retouche</button>
      </nav>
      <button class="primary" (click)="store.dialog.set('export')" [disabled]="!store.readyIds().length">Exporter…</button>
    </header>

    <main>
      @if (store.view() === 'retouche' && store.current()) {
        <app-editor />
      } @else {
        <app-library />
      }
    </main>

    @for (j of store.jobs(); track j.id) {
      <div class="job" role="status">
        <span>{{ j.label }}</span>
        <progress [max]="j.total || 1" [value]="j.done"></progress>
        <span class="muted">{{ j.done }}/{{ j.total }}@if (j.failed) { · {{ j.failed }} échec(s) }</span>
      </div>
    }
    @if (store.toast(); as t) { <div class="toast" role="status">{{ t }}</div> }

    @switch (store.dialog()) {
      @case ('import') { <app-import-dialog /> }
      @case ('export') { <app-export-dialog /> }
      @case ('sync') { <app-sync-dialog /> }
      @case ('preset') { <app-preset-dialog /> }
      @case ('harmonize') { <app-harmonize-dialog /> }
      @case ('cull') { <app-cull-dialog /> }
    }
  `,
})
export class App implements OnInit {
  readonly store = inject(Store);

  ngOnInit(): void {
    this.store.init();
  }

  remove(id: number, name: string): void {
    if (confirm(`Retirer « ${name} » du catalogue ? Les originaux ne sont pas touchés.`)) {
      this.store.deleteCollection(id);
    }
  }

  @HostListener('window:keydown', ['$event'])
  onKey(ev: KeyboardEvent): void {
    const tag = (ev.target as HTMLElement).tagName;
    if (this.store.dialog()) {
      if (ev.key === 'Escape') this.store.dialog.set(null);
      return;
    }
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
    const ids = this.store.view() === 'retouche' && this.store.currentId() ? [this.store.currentId()!] : this.store.selectedIds();
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'a' && this.store.view() === 'bibliotheque') {
      ev.preventDefault();
      this.store.selectAll();
    } else if (ids.length && /^[0-5]$/.test(ev.key) && !ev.metaKey && !ev.ctrlKey) {
      this.store.rate(ids, { rating: +ev.key });
    } else if (ids.length && ev.key.toLowerCase() === 'p') {
      this.store.rate(ids, { flag: 1 });
    } else if (ids.length && ev.key.toLowerCase() === 'x') {
      this.store.rate(ids, { flag: -1 });
    } else if (ids.length && ev.key.toLowerCase() === 'u') {
      this.store.rate(ids, { flag: 0 });
    } else if (ev.key === 'Enter' && this.store.view() === 'bibliotheque' && ids.length) {
      this.store.openEditor(ids[0]);
    } else if (ev.key === 'Escape' && this.store.view() === 'retouche' && !this.store.pipette()) {
      this.store.view.set('bibliotheque');
    }
  }
}
