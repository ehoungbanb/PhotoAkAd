export type Aspect = 'original' | 'libre' | '1:1' | '4:5' | '5:4' | '2:3' | '3:2' | '9:16' | '16:9';

export interface CropRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export type Profile = 'auto' | 'neutre' | 'standard' | 'vif' | 'portrait';
export const HUES = ['rouge', 'orange', 'jaune', 'vert', 'turquoise', 'bleu', 'violet', 'magenta'] as const;
export type Hue = (typeof HUES)[number];
export type Point = [number, number];

export interface WhiteBalance {
  temperature: number;
  tint: number;
}

export interface Light {
  profile: Profile;
  exposure: number;
  contrast: number;
  highlights: number;
  shadows: number;
  whites: number;
  blacks: number;
}

export interface HueAdjust {
  hue: number;
  sat: number;
  lum: number;
}

export interface ColorSettings {
  vibrance: number;
  saturation: number;
  hsl: Record<Hue, HueAdjust>;
}

export interface CurvesSettings {
  rgb: Point[];
  r: Point[];
  g: Point[];
  b: Point[];
}

export interface Tone {
  hue: number;
  sat: number;
  lum: number;
}

export interface Grading {
  shadows: Tone;
  midtones: Tone;
  highlights: Tone;
  global: Tone;
  blending: number;
  balance: number;
}

export interface Look {
  lut_id: string | null;
  lut_name: string | null;
  amount: number;
}

export interface Detail {
  sharpen: number;
  radius: number;
  masking: number;
  noise: number;
  color_noise: number;
}

export interface GrainSettings {
  amount: number;
  size: number;
  roughness: number;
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
  wb: WhiteBalance;
  light: Light;
  color: ColorSettings;
  curves: CurvesSettings;
  grading: Grading;
  look: Look;
  detail: Detail;
  grain: GrainSettings;
  geometry: GeometrySettings;
}

export type ModuleKey = 'wb' | 'light' | 'color' | 'curves' | 'grading' | 'look' | 'detail' | 'grain' | 'geometry';

export const MODULE_LABELS: Record<ModuleKey, string> = {
  wb: 'Balance des blancs',
  light: 'Lumière',
  color: 'Couleur',
  curves: 'Courbes',
  grading: 'Étalonnage',
  look: 'Look (LUT)',
  detail: 'Détail',
  grain: 'Grain',
  geometry: 'Recadrage et rotation',
};

const tone = (): Tone => ({ hue: 0, sat: 0, lum: 0 });
const identity = (): Point[] => [
  [0, 0],
  [1, 1],
];

export const DEFAULT_SETTINGS: EditSettings = {
  version: 2,
  wb: { temperature: 0, tint: 0 },
  light: { profile: 'auto', exposure: 0, contrast: 0, highlights: 0, shadows: 0, whites: 0, blacks: 0 },
  color: {
    vibrance: 0,
    saturation: 0,
    hsl: Object.fromEntries(HUES.map((h) => [h, { hue: 0, sat: 0, lum: 0 }])) as Record<Hue, HueAdjust>,
  },
  curves: { rgb: identity(), r: identity(), g: identity(), b: identity() },
  grading: { shadows: tone(), midtones: tone(), highlights: tone(), global: tone(), blending: 50, balance: 0 },
  look: { lut_id: null, lut_name: null, amount: 100 },
  detail: { sharpen: 0, radius: 1, masking: 0, noise: 0, color_noise: 0 },
  grain: { amount: 0, size: 25, roughness: 50 },
  geometry: { angle: 0, quarter_turns: 0, flip_h: false, aspect: 'original', crop: null },
};

/** Un module est-il resté à ses valeurs par défaut ? */
export function isDefaultModule(s: EditSettings, m: ModuleKey): boolean {
  return JSON.stringify(s[m]) === JSON.stringify(DEFAULT_SETTINGS[m]);
}

export interface SourceInfo {
  kind: string;
  hdr: boolean;
  raw_auto: boolean;
  de_standard: number | null;
  de_auto: number | null;
}

export interface Lut {
  id: string;
  name: string;
  size: number;
}

export interface HarmonizeResult {
  reference: { id: string; lab: number[]; fiable: boolean };
  updated: string[];
  results: { id: string; filename: string; ecart: number; fiable: boolean }[];
}

export interface Collection {
  id: number;
  name: string;
  source_path: string;
  created_at: string;
  count: number;
  ready: number;
  export_dir: string;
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
  builtin?: boolean;
  description?: string;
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
  format: 'jpeg' | 'heic' | 'png';
  space: 'p3' | 'srgb';
  hdr: boolean;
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
