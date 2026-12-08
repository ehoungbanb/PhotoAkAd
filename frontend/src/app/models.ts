export type Aspect = 'original' | 'libre' | '1:1' | '4:5' | '5:4' | '2:3' | '3:2' | '9:16' | '16:9';

export interface CropRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface BaseSettings {
  exposure: number;
  contrast: number;
  temperature: number;
  tint: number;
  saturation: number;
}

export interface GeometrySettings {
  angle: number;
  quarter_turns: number;
  flip_h: boolean;
  aspect: Aspect;
  crop: CropRect | null;
}

export interface EditSettings {
  version: number;
  base: BaseSettings;
  geometry: GeometrySettings;
}

export type ModuleKey = 'base' | 'geometry';

export const MODULE_LABELS: Record<ModuleKey, string> = {
  base: 'Réglages de base',
  geometry: 'Recadrage et rotation',
};

export const DEFAULT_SETTINGS: EditSettings = {
  version: 1,
  base: { exposure: 0, contrast: 0, temperature: 0, tint: 0, saturation: 0 },
  geometry: { angle: 0, quarter_turns: 0, flip_h: false, aspect: 'original', crop: null },
};

export interface Collection {
  id: number;
  name: string;
  source_path: string;
  created_at: string;
  count: number;
  ready: number;
}

export interface Photo {
  id: string;
  collection_id: number;
  path: string;
  filename: string;
  kind: string;
  width: number | null;
  height: number | null;
  taken_at: string | null;
  camera: string | null;
  rating: number;
  flag: -1 | 0 | 1;
  status: 'en_attente' | 'prete' | 'erreur';
  error: string | null;
  edited: number;
  revision: number;
}

export interface HistoryEntry {
  label: string;
  at: string;
}

export interface EditState {
  settings: EditSettings;
  history: HistoryEntry[];
  cursor: number;
  revision: number;
}

export interface Preset {
  id: string;
  name: string;
  modules: Partial<Pick<EditSettings, ModuleKey>>;
  created_at: string;
}

export interface Job {
  id: string;
  kind: string;
  label: string;
  total: number;
  done: number;
  failed: number;
  status: 'en_cours' | 'termine' | 'erreur';
  message: string;
  result: Record<string, unknown>;
  errors: string[];
}

export interface ExportOptions {
  dest: string;
  format: 'jpeg' | 'png';
  quality: number;
  png_bits: 8 | 16;
  long_edge: number | null;
  social: 'aucun' | '1:1' | '4:5' | '9:16';
  template: string;
  keep_exif: boolean;
}

export function cloneSettings(s: EditSettings): EditSettings {
  return structuredClone(s);
}
