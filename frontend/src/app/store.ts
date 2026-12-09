import { Injectable, computed, inject, signal } from '@angular/core';
import { ApiService } from './api.service';
import {
  Collection,
  CullResult,
  EditSettings,
  FacesInfo,
  EditState,
  ExportOptions,
  HarmonizeResult,
  Job,
  Lut,
  MODULE_LABELS,
  ModuleKey,
  Photo,
  Preset,
  SourceInfo,
  cloneSettings,
  isDefaultModule,
} from './models';
import { SelectionState, clickSelect } from './selection';

export type View = 'bibliotheque' | 'retouche';
export type Dialog = 'import' | 'export' | 'sync' | 'preset' | 'harmonize' | 'cull' | null;
export type Filter = 'toutes' | 'retenues' | 'non-rejetees' | 'retouchees';

/** État global de l'application (signaux Angular). */
@Injectable({ providedIn: 'root' })
export class Store {
  private api = inject(ApiService);

  readonly collections = signal<Collection[]>([]);
  readonly collectionId = signal<number | null>(null);
  readonly photos = signal<Photo[]>([]);
  readonly filter = signal<Filter>('toutes');
  readonly selection = signal<SelectionState>({ selected: new Set(), anchor: null });
  readonly currentId = signal<string | null>(null);
  readonly view = signal<View>('bibliotheque');
  readonly presets = signal<Preset[]>([]);
  readonly jobs = signal<Job[]>([]);
  readonly toast = signal<string | null>(null);
  readonly dialog = signal<Dialog>(null);

  /** Réglages enregistrés de la photo ouverte + historique. */
  readonly edit = signal<EditState | null>(null);
  /** Réglages en cours de modification (pas encore enregistrés). */
  readonly draft = signal<EditSettings | null>(null);
  /** Ce qu'on sait de l'original ouvert (HDR, RAW…). */
  readonly source = signal<SourceInfo | null>(null);
  /** Un curseur est en cours de glissement : aperçu allégé. */
  readonly interacting = signal(false);
  /** Affichage HDR (carte de gain) quand la photo et le serveur le permettent. */
  readonly hdrView = signal(true);
  /** Pipette de balance des blancs active. */
  readonly pipette = signal(false);
  readonly luts = signal<Lut[]>([]);
  /** Visages de la photo ouverte (réglages par personne). */
  readonly faces = signal<FacesInfo | null>(null);
  /** Pinceau d'effacement actif ; rayon rapporté au grand côté de l'image. */
  readonly eraseMode = signal(false);
  readonly brush = signal(0.02);
  /** Résultat du dernier tri automatique. */
  readonly cullResults = signal<CullResult[] | null>(null);
  readonly harmonizeResult = signal<HarmonizeResult | null>(null);

  readonly collection = computed(() => this.collections().find((c) => c.id === this.collectionId()) ?? null);
  readonly visiblePhotos = computed(() => {
    const f = this.filter();
    return this.photos().filter(
      (p) =>
        f === 'toutes' ||
        (f === 'retenues' && p.flag === 1) ||
        (f === 'non-rejetees' && p.flag !== -1) ||
        (f === 'retouchees' && p.edited === 1),
    );
  });
  readonly order = computed(() => this.visiblePhotos().map((p) => p.id));
  readonly current = computed(() => this.photos().find((p) => p.id === this.currentId()) ?? null);
  readonly selectedIds = computed(() => this.order().filter((id) => this.selection().selected.has(id)));
  readonly readyIds = computed(() => this.visiblePhotos().filter((p) => p.status === 'prete').map((p) => p.id));

  async init(): Promise<void> {
    await Promise.all([this.refreshCollections(), this.refreshPresets(), this.refreshLuts()]);
    const first = this.collections()[0];
    if (first) await this.openCollection(first.id);
  }

  notify(message: string): void {
    this.toast.set(message);
    setTimeout(() => this.toast() === message && this.toast.set(null), 4000);
  }

  // --- collections & import -------------------------------------------------
  async refreshCollections(): Promise<void> {
    this.collections.set(await this.api.collections());
  }

  async openCollection(id: number): Promise<void> {
    this.collectionId.set(id);
    this.selection.set({ selected: new Set(), anchor: null });
    this.view.set('bibliotheque');
    this.currentId.set(null);
    await this.refreshPhotos();
  }

  async refreshPhotos(): Promise<void> {
    const id = this.collectionId();
    this.photos.set(id === null ? [] : await this.api.photos(id));
  }

  /** Lance l'import (erreur levée tout de suite si le dossier est invalide) ; `done` suit la fin. */
  async importFolder(path: string, recursive: boolean): Promise<{ done: Promise<Job> }> {
    const res = await this.api.importFolder(path, recursive);
    await this.refreshCollections();
    await this.openCollection(res.collection_id);
    const done = this.follow(res.job, async () => {
      await this.refreshPhotos();
      await this.refreshCollections();
    });
    return { done };
  }

  async deleteCollection(id: number): Promise<void> {
    await this.api.deleteCollection(id);
    await this.refreshCollections();
    const next = this.collections()[0];
    if (next) await this.openCollection(next.id);
    else {
      this.collectionId.set(null);
      this.photos.set([]);
    }
  }

  /** Suit une tâche de fond jusqu'à la fin, en rafraîchissant l'affichage. */
  async follow(job: Job, onTick?: () => Promise<void>): Promise<Job> {
    this.upsertJob(job);
    while (job.status === 'en_cours') {
      await new Promise((r) => setTimeout(r, 500));
      job = await this.api.job(job.id);
      this.upsertJob(job);
      if (onTick) await onTick();
    }
    if (onTick) await onTick();
    this.notify(job.status === 'termine' ? job.message || job.label : `Erreur : ${job.message}`);
    setTimeout(() => this.jobs.update((js) => js.filter((j) => j.id !== job.id)), 6000);
    return job;
  }

  private upsertJob(job: Job): void {
    this.jobs.update((js) => [...js.filter((j) => j.id !== job.id), job]);
  }

  // --- sélection & navigation -----------------------------------------------
  click(id: string, mods: { toggle: boolean; range: boolean }): void {
    this.selection.set(clickSelect(this.selection(), this.order(), id, mods));
  }

  selectAll(): void {
    const order = this.order();
    this.selection.set({ selected: new Set(order), anchor: order[0] ?? null });
  }

  selectNone(): void {
    this.selection.set({ selected: new Set(), anchor: null });
  }

  async openEditor(id: string): Promise<void> {
    const photo = this.photos().find((p) => p.id === id);
    if (!photo || photo.status !== 'prete') return;
    this.currentId.set(id);
    if (!this.selection().selected.has(id)) this.selection.set({ selected: new Set([id]), anchor: id });
    this.view.set('retouche');
    this.pipette.set(false);
    this.eraseMode.set(false);
    this.faces.set(null);
    const [data, source] = await Promise.all([this.api.photo(id), this.api.source(id).catch(() => null)]);
    if (this.currentId() !== id) return;
    this.source.set(source);
    this.setEdit(data);
    // analyse des visages en arrière-plan (calculée une fois, gardée en cache)
    this.api
      .faces(id)
      .then((f) => this.currentId() === id && this.faces.set(f))
      .catch(() => null);
  }

  async step(delta: number): Promise<void> {
    const order = this.visiblePhotos().filter((p) => p.status === 'prete').map((p) => p.id);
    const i = order.indexOf(this.currentId() ?? '');
    const next = order[Math.min(Math.max(i + delta, 0), order.length - 1)];
    if (next && next !== this.currentId()) {
      this.selection.set({ selected: new Set([next]), anchor: next });
      await this.openEditor(next);
    }
  }

  private setEdit(state: EditState): void {
    this.edit.set(state);
    this.draft.set(cloneSettings(state.settings));
    const id = this.currentId();
    if (id) this.patchLocal(id, { revision: state.revision, edited: this.isEdited(state.settings) ? 1 : 0 });
  }

  private isEdited(s: EditSettings): boolean {
    return (Object.keys(MODULE_LABELS) as ModuleKey[]).some((m) => !isDefaultModule(s, m));
  }

  private patchLocal(id: string, patch: Partial<Photo>): void {
    this.photos.update((ps) => ps.map((p) => (p.id === id ? { ...p, ...patch } : p)));
  }

  // --- réglages & historique -------------------------------------------------
  updateDraft(fn: (s: EditSettings) => void): void {
    const d = this.draft();
    if (!d) return;
    const next = cloneSettings(d);
    fn(next);
    this.draft.set(next);
  }

  async commit(label: string): Promise<void> {
    const id = this.currentId();
    const draft = this.draft();
    if (!id || !draft) return;
    const state = await this.api.saveSettings(id, draft, label);
    if (this.currentId() === id) this.setEdit(state);
  }

  async history(move: { step?: number; to?: number }): Promise<void> {
    const id = this.currentId();
    if (!id) return;
    const state = await this.api.moveHistory(id, move);
    if (this.currentId() === id) this.setEdit(state);
  }

  // --- balance des blancs & cohérence du lot -----------------------------------
  async autoWb(): Promise<void> {
    const id = this.currentId();
    if (!id) return;
    const wb = await this.api.autoWb(id);
    this.updateDraft((s) => (s.wb = wb));
    await this.commit('Balance des blancs auto');
  }

  /** Pipette : (x, y) normalisés dans l'image affichée. */
  async pickWb(x: number, y: number, crop: boolean): Promise<void> {
    const id = this.currentId();
    const d = this.draft();
    if (!id || !d) return;
    const wb = await this.api.pipette(id, d, x, y, crop);
    this.updateDraft((s) => (s.wb = wb));
    this.pipette.set(false);
    await this.commit('Pipette (balance des blancs)');
  }

  async harmonize(photoIds: string[]): Promise<HarmonizeResult | null> {
    const ref = this.currentId();
    if (!ref) return null;
    await this.commit('Réglage');
    const res = await this.api.harmonize(ref, photoIds);
    this.harmonizeResult.set(res);
    await this.afterBulk(res.updated);
    const doubtful = res.results.filter((r) => !r.fiable).length;
    this.notify(
      `Lot harmonisé : ${res.results.length} photo(s)` + (doubtful ? ` · ${doubtful} à vérifier (fond peu visible)` : ''),
    );
    return res;
  }

  async refreshLuts(): Promise<void> {
    this.luts.set(await this.api.luts().catch(() => []));
  }

  async importLut(): Promise<void> {
    const res = await this.api.chooseLut();
    if (!res.path) return;
    try {
      const lut = await this.api.addLut(res.path);
      await this.refreshLuts();
      this.updateDraft((s) => (s.look = { lut_id: lut.id, lut_name: lut.name, amount: 100 }));
      await this.commit(`Look « ${lut.name} »`);
    } catch (e: unknown) {
      this.notify((e as { error?: { detail?: string } }).error?.detail ?? 'LUT illisible');
    }
  }

  // --- notes & drapeaux -------------------------------------------------------
  async rate(ids: string[], patch: { rating?: number; flag?: -1 | 0 | 1 }): Promise<void> {
    await Promise.all(ids.map((id) => this.api.patchPhoto(id, patch)));
    ids.forEach((id) => this.patchLocal(id, patch as Partial<Photo>));
  }

  // --- tri automatique -------------------------------------------------------
  async cull(photoIds: string[]): Promise<void> {
    this.cullResults.set(null);
    const job = await this.api.cull(photoIds);
    const done = await this.follow(job);
    const photos = (done.result as { photos?: CullResult[] }).photos ?? [];
    this.cullResults.set(photos);
  }

  /** Applique les suggestions du tri : rejette les photos choisies, retient les meilleures. */
  async applyCull(reject: string[], pick: string[]): Promise<void> {
    if (reject.length) await this.rate(reject, { flag: -1 });
    if (pick.length) await this.rate(pick, { flag: 1 });
    this.notify(`${reject.length} rejetée(s), ${pick.length} retenue(s)`);
  }

  // --- presets & synchronisation ---------------------------------------------
  async refreshPresets(): Promise<void> {
    this.presets.set(await this.api.presets());
  }

  async createPreset(name: string, modules: ModuleKey[]): Promise<void> {
    const id = this.currentId();
    if (!id) return;
    await this.commit('Réglage');
    await this.api.createPreset(name, id, modules);
    await this.refreshPresets();
    this.notify(`Preset « ${name} » enregistré`);
  }

  async deletePreset(id: string): Promise<void> {
    await this.api.deletePreset(id);
    await this.refreshPresets();
  }

  async applyPreset(presetId: string, photoIds: string[]): Promise<void> {
    await this.commit('Réglage');
    const res = await this.api.apply({ preset_id: presetId, photo_ids: photoIds });
    await this.afterBulk(res.updated);
    const doubtful = (res.fond ?? []).filter((f) => !f.fiable).length;
    this.notify(
      `Preset appliqué à ${res.updated.length} photo(s)` + (doubtful ? ` · fond peu visible sur ${doubtful}, à vérifier` : ''),
    );
  }

  async sync(modules: ModuleKey[], photoIds: string[]): Promise<void> {
    const source = this.currentId();
    if (!source) return;
    await this.commit('Réglage');
    const res = await this.api.apply({ source_id: source, modules, photo_ids: photoIds });
    await this.afterBulk(res.updated);
    this.notify(`Réglages synchronisés sur ${res.updated.length} photo(s)`);
  }

  private async afterBulk(updated: string[]): Promise<void> {
    await this.refreshPhotos();
    const id = this.currentId();
    if (id && updated.includes(id)) this.setEdit(await this.api.photo(id));
  }

  // --- export ----------------------------------------------------------------
  async export(photoIds: string[], options: ExportOptions): Promise<{ done: Promise<Job> }> {
    await this.commit('Réglage');
    const job = await this.api.export(photoIds, options);
    return { done: this.follow(job) };
  }
}
