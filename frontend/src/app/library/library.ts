import { Component, inject } from '@angular/core';
import { ApiService } from '../api.service';
import { Photo } from '../models';
import { Filter, Store } from '../store';

@Component({
  selector: 'app-library',
  template: `
    <div class="library">
      <div class="toolbar">
        <div class="seg" role="group" aria-label="Filtre">
          @for (f of filters; track f.key) {
            <button [class.on]="store.filter() === f.key" (click)="store.filter.set(f.key)">{{ f.label }}</button>
          }
        </div>
        <span class="muted">
          {{ store.visiblePhotos().length }} photo(s)
          @if (store.selectedIds().length) { · {{ store.selectedIds().length }} sélectionnée(s) }
        </span>
        <span class="spacer"></span>
        <button (click)="store.dialog.set('cull')" [disabled]="store.readyIds().length < 2"
          title="Floues, yeux fermés, doublons : propose des rejets, tu décides">Trier…</button>
        <button (click)="store.selectAll()">Tout sélectionner</button>
        <button (click)="store.selectNone()" [disabled]="!store.selectedIds().length">Désélectionner</button>
        <button class="primary" (click)="openFirst()" [disabled]="!store.readyIds().length">Retoucher</button>
      </div>

      @if (!store.collection()) {
        <div class="empty">
          <h2>Aucun dossier importé</h2>
          <p>Importe un dossier de photos (JPEG, PNG, HEIC ou RAW). Les originaux ne sont jamais modifiés.</p>
          <button class="primary" (click)="store.dialog.set('import')">Importer un dossier</button>
        </div>
      } @else {
        <div class="grid" role="listbox" aria-multiselectable="true" aria-label="Photos">
          @for (p of store.visiblePhotos(); track p.id) {
            <figure
              class="cell"
              role="option"
              [attr.aria-selected]="store.selection().selected.has(p.id)"
              [class.selected]="store.selection().selected.has(p.id)"
              [class.rejected]="p.flag === -1"
              [attr.data-photo]="p.filename"
              (click)="store.click(p.id, { toggle: $event.metaKey || $event.ctrlKey, range: $event.shiftKey })"
              (dblclick)="store.openEditor(p.id)"
            >
              <div class="thumb">
                @if (p.status === 'prete') {
                  <img [src]="api.thumbUrl(p)" [alt]="p.filename" loading="lazy" draggable="false" />
                } @else if (p.status === 'erreur') {
                  <span class="err" [title]="p.error ?? ''">Illisible</span>
                } @else {
                  <span class="spinner" aria-label="Préparation"></span>
                }
                @if (p.edited) { <span class="badge" title="Retouchée">●</span> }
                @if (p.flag === 1) { <span class="badge pick" title="Retenue">✓</span> }
              </div>
              <figcaption>
                <span class="name" [title]="p.filename">{{ p.filename }}</span>
                <span class="stars" aria-label="Note">
                  @for (s of stars; track s) {
                    <button
                      class="star"
                      [class.on]="p.rating >= s"
                      [attr.aria-label]="s + ' étoile(s)'"
                      (click)="rate($event, p, s)"
                    >★</button>
                  }
                </span>
              </figcaption>
            </figure>
          }
        </div>
      }
    </div>
  `,
})
export class Library {
  readonly store = inject(Store);
  readonly api = inject(ApiService);
  readonly stars = [1, 2, 3, 4, 5];
  readonly filters: { key: Filter; label: string }[] = [
    { key: 'toutes', label: 'Toutes' },
    { key: 'non-rejetees', label: 'Non rejetées' },
    { key: 'retenues', label: 'Retenues' },
    { key: 'retouchees', label: 'Retouchées' },
  ];

  rate(ev: MouseEvent, p: Photo, s: number): void {
    ev.stopPropagation();
    this.store.rate([p.id], { rating: p.rating === s ? 0 : s });
  }

  openFirst(): void {
    const id = this.store.selectedIds().find((i) => this.store.readyIds().includes(i)) ?? this.store.readyIds()[0];
    if (id) this.store.openEditor(id);
  }
}
