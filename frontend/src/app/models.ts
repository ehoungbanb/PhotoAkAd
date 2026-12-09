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
  /** Cadrage qui suit le visage : recalculé sur chaque photo (synchronisable sur un lot). */
  follow_face: boolean;
  face_size: number;
  face_x: number;
  face_y: number;
}

// --- Phase 3 : retouche du visage, cheveux, effacement --------------------------
export interface Skin {
  blemishes: number;
  keep_moles: boolean;
  smooth: number;
  texture: number;
  shine: number;
  dark_circles: number;
  wrinkles: number;
  folds: number;
  neck: number;
  glow: number;
  body: number;
  even: number;
}

export interface EyesTeeth {
  whites: number;
  iris: number;
  teeth: number;
}

export interface Makeup {
  lips: number;
  lips_color: string;
  shadow: number;
  shadow_color: string;
  liner: number;
  blush: number;
  blush_color: string;
  contour: number;
  highlight: number;
}

export interface FaceAdjust {
  skin: Skin;
  eyes: EyesTeeth;
  makeup: Makeup;
}

/** Mêmes réglages pour tous les visages ; par personne seulement si `per_person`. */
export interface PortraitSettings {
  everyone: FaceAdjust;
  per_person: boolean;
  people: Record<string, FaceAdjust>;
}

export interface HairSettings {
  flyaways: number;
  smooth: number;
  shine: number;
  grey: number;
}

export interface Stroke {
  /** Points normalisés dans l'original (avant rotation et recadrage). */
  points: Point[];
  /** Rayon rapporté au grand côté de l'image. */
  radius: number;
}

export interface EraseSettings {
  strokes: Stroke[];
}

// --- Phase 4 : visage et corps, fond -------------------------------------------
export interface ReshapeSettings {
  eyes: number;
  nose: number;
  jaw: number;
  chin: number;
  face: number;
  shoulders: number;
  waist: number;
  hips: number;
  arms: number;
  legs: number;
}

export interface BackgroundSettings {
  clean: number;
  lum: number;
  sat: number;
  replace: boolean;
  color: string;
  shadows: number;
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
  portrait: PortraitSettings;
  hair: HairSettings;
  erase: EraseSettings;
  reshape: ReshapeSettings;
  background: BackgroundSettings;
}

export type ModuleKey =
  | 'wb'
  | 'light'
  | 'color'
  | 'curves'
  | 'grading'
  | 'look'
  | 'detail'
  | 'grain'
  | 'geometry'
  | 'portrait'
  | 'hair'
  | 'erase'
  | 'reshape'
  | 'background';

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
  portrait: 'Retouche du visage',
  hair: 'Cheveux',
  erase: 'Effacement',
  reshape: 'Visage et corps',
  background: 'Fond',
};

export function defaultFace(): FaceAdjust {
  return {
    skin: {
      blemishes: 0, keep_moles: true, smooth: 0, texture: 0, shine: 0, dark_circles: 0,
      wrinkles: 0, folds: 0, neck: 0, glow: 0, even: 0, body: 100,
    },
    eyes: { whites: 0, iris: 0, teeth: 0 },
    makeup: {
      lips: 0, lips_color: '#a33a3f', shadow: 0, shadow_color: '#8a6650', liner: 0,
      blush: 0, blush_color: '#c96a5a', contour: 0, highlight: 0,
    },
  };
}

const tone = (): Tone => ({ hue: 0, sat: 0, lum: 0 });
const identity = (): Point[] => [
  [0, 0],
  [1, 1],
];

export const DEFAULT_SETTINGS: EditSettings = {
  version: 3,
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
  geometry: {
    angle: 0, quarter_turns: 0, flip_h: false, aspect: 'original', crop: null,
    follow_face: false, face_size: 30, face_x: 0.5, face_y: 0.3,
  },
  portrait: { everyone: defaultFace(), per_person: false, people: {} },
  hair: { flyaways: 0, smooth: 0, shine: 0, grey: 0 },
  erase: { strokes: [] },
  reshape: { eyes: 0, nose: 0, jaw: 0, chin: 0, face: 0, shoulders: 0, waist: 0, hips: 0, arms: 0, legs: 0 },
  background: { clean: 0, lum: 0, sat: 0, replace: false, color: '#f3f0ea', shadows: 70 },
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

export interface FaceInfo {
  index: number;
  /** Cadre normalisé dans l'original : x0, y0, x1, y1. */
  box: [number, number, number, number];
  eyes_closed: boolean;
}

export interface FacesInfo {
  available: boolean;
  faces: FaceInfo[];
  people: number;
}

export interface CullResult {
  pid: string;
  sharpness: number;
  eyes_closed: boolean;
  faces: number;
  group: number;
  best: boolean;
  reasons: string[];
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
