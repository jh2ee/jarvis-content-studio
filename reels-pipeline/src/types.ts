export type SfxCue = {at: number; name: string};
export type WordTiming = {w: string; start: number; end: number};
export type Scene = {
  dur: number; type: string; transition?: string; sfx?: SfxCue[];
  caption: string; emphasis?: string[]; source?: string | null;
  voice_text?: string; voice?: {src: string; at: number; dur: number};
  words?: WordTiming[];
  hook?: {lines: string[]; keyword: string; badge?: string; sub?: string};
  tier?: {ram: string; model: string; file: string; note: string; caution?: string};
  terminal?: {title: string; cmd: string; lines: string[]; highlight?: string; note?: string};
  chart?: {title: string; unit: string; bars: {label: string; value: number; danger?: boolean}[]; limit?: {value: number; label: string} | null};
  compare?: {left: {title: string; body: string}; right: {title: string; body: string}; verdict: string};
  counter?: {label: string; formula: string; from: number; to: number; suffix: string; sub: string};
  warning?: {title: string; items: string[]};
  cta?: {keyword: string; promise: string; badge?: string};
  media?: {src: string; kind: 'capture' | 'official' | 'stock' | 'generated'; rights: string; label?: string};
  grid?: {title?: string; cols: 2 | 3; cells: {label: string; sub?: string; src?: string;
    kind?: 'capture' | 'official' | 'stock' | 'generated'; highlight?: boolean}[]; note?: string};
  gridEffect?: GridEffectSpec;
  breakdown?: BreakdownSpec;
};
export type GridEffectSpec = {
  mode: 'crop-to-grid' | 'fit-to-grid' | 'crop-flash' | 'flash-release';
  src?: string; cols?: number; rows?: number; gap?: number; lineWidth?: number;
  offsetPattern?: 'diagonal' | 'row' | 'col' | 'seeded'; offsetFrames?: number;
  flashFrames?: number; title?: string;
  cells?: {src?: string; label?: string;
    kind?: 'capture' | 'official' | 'stock' | 'generated'}[];
};
export type TimelineTrack = {label: string; color: string;
  blocks: {start: number; dur: number; label?: string}[]};
export type BreakdownSpec = {
  title: string; note?: string; result: GridEffectSpec; tracks: TimelineTrack[];
  annotations?: {text: string; at: number; track: number}[];
};
export type ReelProps = {
  id: string; account: string; bpm: number; bgm?: string;
  voice?: {id: string; name: string; language: string; speed: number};
  theme: {bg: string; accent: string; accent2: string; danger: string; fg: string};
  scenes: Scene[];
};
export const FPS = 30;
export const totalFrames = (p: ReelProps) =>
  Math.round(p.scenes.reduce((a, s) => a + s.dur, 0) * FPS);
