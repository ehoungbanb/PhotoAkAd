import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, firstValueFrom } from 'rxjs';
import {
  Collection,
  EditSettings,
  EditState,
  ExportOptions,
  Job,
  ModuleKey,
  Photo,
  Preset,
} from './models';

const API = '/api';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  private get<T>(url: string): Promise<T> {
    return firstValueFrom(this.http.get<T>(API + url));
  }
  private send<T>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', url: string, body?: unknown): Promise<T> {
    return firstValueFrom(this.http.request<T>(method, API + url, { body }));
  }

  collections(): Promise<Collection[]> {
    return this.get('/collections');
  }
  importFolder(path: string, recursive: boolean): Promise<{ collection_id: number; job: Job }> {
    return this.send('POST', '/collections/import', { path, recursive });
  }
  deleteCollection(id: number): Promise<unknown> {
    return this.send('DELETE', `/collections/${id}`);
  }
  photos(collectionId: number): Promise<Photo[]> {
    return this.get(`/collections/${collectionId}/photos`);
  }
  photo(id: string): Promise<{ photo: Photo } & EditState> {
    return this.get(`/photos/${id}`);
  }
  patchPhoto(id: string, patch: { rating?: number; flag?: -1 | 0 | 1 }): Promise<Photo> {
    return this.send('PATCH', `/photos/${id}`, patch);
  }
  saveSettings(id: string, settings: EditSettings, label: string): Promise<EditState> {
    return this.send('PUT', `/photos/${id}/reglages`, { settings, label });
  }
  moveHistory(id: string, move: { step?: number; to?: number }): Promise<EditState> {
    return this.send('POST', `/photos/${id}/historique`, move);
  }
  /** Aperçu de réglages non enregistrés (JPEG). */
  livePreview(id: string, settings: EditSettings, size: number, crop = true, before = false): Observable<Blob> {
    return this.http.post(
      `${API}/photos/${id}/apercu`,
      { settings, size, crop, avant: before },
      { responseType: 'blob' },
    );
  }
  presets(): Promise<Preset[]> {
    return this.get('/presets');
  }
  createPreset(name: string, photoId: string, modules: ModuleKey[]): Promise<Preset> {
    return this.send('POST', '/presets', { name, photo_id: photoId, modules });
  }
  deletePreset(id: string): Promise<unknown> {
    return this.send('DELETE', `/presets/${id}`);
  }
  apply(body: {
    photo_ids: string[];
    modules?: ModuleKey[] | null;
    source_id?: string;
    preset_id?: string;
  }): Promise<{ updated: string[]; modules: ModuleKey[] }> {
    return this.send('POST', '/appliquer', body);
  }
  export(photoIds: string[], options: ExportOptions): Promise<Job> {
    return this.send('POST', '/export', { photo_ids: photoIds, options });
  }
  job(id: string): Promise<Job> {
    return this.get(`/taches/${id}`);
  }
  chooseFolder(): Promise<{ path: string | null }> {
    return this.send('POST', '/fs/choisir-dossier');
  }

  thumbUrl(p: Photo): string {
    return `${API}/photos/${p.id}/vignette?v=${p.revision}-${p.status}`;
  }
  previewUrl(id: string, opts: { before?: boolean; size?: number; crop?: boolean; v?: number | string }): string {
    const q = new URLSearchParams();
    if (opts.before) q.set('avant', 'true');
    if (opts.size !== undefined) q.set('size', String(opts.size));
    if (opts.crop === false) q.set('crop', 'false');
    q.set('v', String(opts.v ?? Date.now()));
    return `${API}/photos/${id}/apercu?${q}`;
  }
}
