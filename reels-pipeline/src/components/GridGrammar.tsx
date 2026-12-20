import React from 'react';
import {Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import type {GridEffectSpec, ReelProps, Scene, TimelineTrack} from '../types';

type T = ReelProps['theme'];
const serif = {fontFamily: 'Georgia, "Times New Roman", serif'} as const;
const font = {fontFamily: 'Pretendard'} as const;

/** Deterministic per-cell order for offset patterns (diagonal/row/col/seeded). */
export const cellOrder = (cols: number, rows: number, pattern = 'diagonal') => {
  const cells = Array.from({length: cols * rows}, (_, i) => i);
  const key = (i: number) => {
    const c = i % cols, r = Math.floor(i / cols);
    if (pattern === 'row') return r * cols + c;
    if (pattern === 'col') return c * rows + r;
    if (pattern === 'seeded') return ((i * 2654435761) >>> 0) % 1000;
    return (r + c) * 10 + r; // diagonal wave
  };
  const sorted = [...cells].sort((a, b) => key(a) - key(b));
  const rank = new Array(cells.length).fill(0);
  sorted.forEach((cell, r) => { rank[cell] = r; });
  return rank;
};

/** GridEffect primitive (reference grammar: viral grid-effect breakdown).
 *  crop-to-grid: one source duplicated per cell, inner media sized to the
 *  full viewport and translated so cells tile one continuous shot; cells
 *  reveal with per-cell frame offsets + a short white flash.
 *  fit-to-grid: different source per cell, staggered pop-in.
 *  crop-flash: dim base shot, cells flash bright in staircase order.
 *  flash-release: grid lines dissolve and the shot releases to full frame. */
export const GridEffectView: React.FC<{
  spec: GridEffectSpec; width: number; height: number; theme: T; durFrames: number;
}> = ({spec, width, height, theme, durFrames}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const cols = spec.cols ?? 3, rows = spec.rows ?? 3;
  const gap = spec.gap ?? 0, line = spec.lineWidth ?? 3;
  const offset = spec.offsetFrames ?? 4, flashF = spec.flashFrames ?? 3;
  const rank = cellOrder(cols, rows, spec.offsetPattern);
  const cellW = (width - gap * (cols - 1)) / cols;
  const cellH = (height - gap * (rows - 1)) / rows;
  const releaseAt = Math.round(durFrames * 0.55);
  const release = spec.mode === 'flash-release'
    ? interpolate(frame, [releaseAt, releaseAt + 10], [0, 1],
        {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 0;

  return (
    <div style={{position: 'relative', width, height, background: '#000', overflow: 'hidden',
      transform: `scale(${1 + release * 0.05})`}}>
      {spec.mode === 'crop-flash' && spec.src && (
        <Img src={staticFile(spec.src)} style={{position: 'absolute', inset: 0,
          width: '100%', height: '100%', objectFit: 'cover', opacity: 0.32}} />)}
      {Array.from({length: cols * rows}, (_, i) => {
        const c = i % cols, r = Math.floor(i / cols);
        const delay = rank[i] * offset;
        const cell = spec.cells?.[i];
        const src = spec.mode === 'fit-to-grid' ? cell?.src ?? spec.src : spec.src;
        let opacity = 1, scale = 1, flash = 0;
        if (spec.mode === 'crop-to-grid') {
          const s = spring({frame: frame - delay, fps, config: {damping: 16, stiffness: 240}});
          opacity = s; scale = interpolate(s, [0, 1], [1.12, 1]);
          flash = frame >= delay && frame < delay + flashF ? 0.85 * (1 - (frame - delay) / flashF) : 0;
        } else if (spec.mode === 'fit-to-grid') {
          const s = spring({frame: frame - delay, fps, config: {damping: 12, stiffness: 230}});
          opacity = s; scale = interpolate(s, [0, 1], [0.7, 1]);
        } else if (spec.mode === 'crop-flash') {
          const local = frame - delay;
          const cycle = cols * rows * offset + 18;
          const ph = ((local % cycle) + cycle) % cycle;
          opacity = ph < flashF + 6 ? interpolate(ph, [0, flashF, flashF + 6], [0, 1, 0],
            {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 0;
          flash = ph < flashF ? 0.5 * (1 - ph / flashF) : 0;
        } else if (spec.mode === 'flash-release') {
          const s = spring({frame: frame - delay, fps, config: {damping: 16, stiffness: 240}});
          opacity = Math.max(s, release);
          flash = frame >= releaseAt && frame < releaseAt + flashF + 2
            ? 0.8 * (1 - (frame - releaseAt) / (flashF + 2)) : 0;
        }
        const inner = spec.mode === 'fit-to-grid'
          ? {width: '100%', height: '100%', objectFit: 'cover' as const}
          : {width, height, objectFit: 'cover' as const,
             transform: `translate(${-c * (cellW + gap)}px, ${-r * (cellH + gap)}px)`};
        return (
          <div key={i} style={{position: 'absolute', left: c * (cellW + gap), top: r * (cellH + gap),
            width: cellW, height: cellH, overflow: 'hidden', opacity,
            transform: `scale(${scale})`, background: '#000'}}>
            {src && <Img src={staticFile(src)} style={{position: 'absolute', left: 0, top: 0, ...inner}} />}
            {spec.mode === 'fit-to-grid' && cell?.label && (
              <div style={{...font, position: 'absolute', left: 0, right: 0, bottom: 0,
                padding: '26px 18px 14px', color: '#fff', fontWeight: 900, fontSize: 40,
                textAlign: 'center', background: 'linear-gradient(transparent, rgba(0,0,0,.8))',
                textShadow: '0 3px 0 rgba(0,0,0,.6)'}}>{cell.label}</div>)}
            {cell?.kind === 'generated' && (
              <div style={{...font, position: 'absolute', top: 12, right: 12, background: theme.danger,
                color: '#fff', fontWeight: 900, fontSize: 24, padding: '5px 14px',
                borderRadius: 999}}>AI 생성</div>)}
            {flash > 0 && <div style={{position: 'absolute', inset: 0, background: '#fff', opacity: flash}} />}
          </div>
        );
      })}
      {/* seamless grid lines (gap 0 grammar); dissolve on flash-release */}
      {line > 0 && Array.from({length: cols - 1}, (_, i) => (
        <div key={`v${i}`} style={{position: 'absolute', top: 0, bottom: 0,
          left: (i + 1) * (cellW + gap) - gap / 2 - line / 2, width: line,
          background: '#000', opacity: 1 - release}} />))}
      {line > 0 && Array.from({length: rows - 1}, (_, i) => (
        <div key={`h${i}`} style={{position: 'absolute', left: 0, right: 0,
          top: (i + 1) * (cellH + gap) - gap / 2 - line / 2, height: line,
          background: '#000', opacity: 1 - release}} />))}
    </div>
  );
};

export const GridEffectScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const {fps} = useVideoConfig();
  const spec = scene.gridEffect!;
  return (
    <div style={{position: 'absolute', inset: 0, background: '#000', display: 'flex',
      flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-start', gap: 64,
      paddingTop: 270}}>
      <GridEffectView spec={spec} width={1008} height={567} theme={theme}
        durFrames={Math.round(scene.dur * fps)} />
      {spec.title && <div style={{...serif, color: '#fff', fontSize: 64, fontStyle: 'italic',
        textAlign: 'center', padding: '0 60px'}}>{spec.title}</div>}
    </div>
  );
};

/** TimelineView: editing timeline auto-rendered from the same scene JSON —
 *  ruler, colored track blocks, red playhead sweeping with the frame,
 *  serif annotations with curved arrows pointing at what they name. */
export const TimelineView: React.FC<{
  tracks: TimelineTrack[]; totalDur: number; width: number; theme: T;
  annotations?: {text: string; at: number; track: number}[];
}> = ({tracks, totalDur, width, annotations = []}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const now = frame / fps;
  const labelW = 118, trackW = width - labelW;
  const rowH = 58, rulerH = 44;
  const height = rulerH + tracks.length * rowH + 8;
  const x = (t: number) => labelW + (t / totalDur) * trackW;
  const ticks = Array.from({length: Math.floor(totalDur / 2) + 1}, (_, i) => i * 2);
  return (
    <div style={{position: 'relative', width, height, background: '#101014',
      border: '2px solid #2a2a30', borderRadius: 14, overflow: 'hidden'}}>
      {ticks.map((t) => (
        <React.Fragment key={t}>
          <div style={{position: 'absolute', left: x(t), top: rulerH - 12, width: 2, height: 12,
            background: '#55555e'}} />
          <div style={{...font, position: 'absolute', left: x(t) - 24, top: 8, width: 48,
            textAlign: 'center', color: '#9a9aa3', fontSize: 24, fontWeight: 700}}>{t}s</div>
        </React.Fragment>))}
      {tracks.map((tr, ti) => (
        <React.Fragment key={ti}>
          <div style={{...font, position: 'absolute', left: 0, top: rulerH + ti * rowH, width: labelW,
            height: rowH, display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: '#c9c9d1', fontSize: 26, fontWeight: 800, borderRight: '2px solid #2a2a30',
            borderTop: '1px solid #232329'}}>{tr.label}</div>
          {tr.blocks.map((b, bi) => {
            const active = now >= b.start && now < b.start + b.dur;
            return (
              <div key={bi} style={{position: 'absolute', left: x(b.start) + 2,
                top: rulerH + ti * rowH + 7, width: Math.max(10, (b.dur / totalDur) * trackW - 4),
                height: rowH - 14, borderRadius: 8, background: tr.color,
                opacity: active ? 1 : 0.55, overflow: 'hidden',
                border: active ? '3px solid #fff' : '3px solid transparent',
                boxShadow: active ? '0 0 24px rgba(255,255,255,.35)' : 'none'}}>
                {b.label && <div style={{...font, color: 'rgba(0,0,0,.75)', fontWeight: 800,
                  fontSize: 23, padding: '6px 10px', whiteSpace: 'nowrap'}}>{b.label}</div>}
              </div>);
          })}
        </React.Fragment>))}
      {annotations.map((a, i) => {
        const ax = x(a.at), ay = rulerH + a.track * rowH + rowH / 2;
        const appear = interpolate(frame, [12 + i * 14, 24 + i * 14], [0, 1],
          {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        return (
          <div key={i} style={{position: 'absolute', left: Math.min(ax - 40, width - 430),
            top: Math.max(2, ay - 118), opacity: appear, pointerEvents: 'none'}}>
            <div style={{...serif, color: '#fff', fontSize: 36, fontStyle: 'italic',
              textShadow: '0 2px 10px #000', whiteSpace: 'nowrap'}}>{a.text}</div>
            <svg width="90" height="62" style={{display: 'block', marginLeft: 26}}>
              <path d="M6 4 Q 60 10 52 52" fill="none" stroke="#fff" strokeWidth="3.5" />
              <path d="M40 42 L52 56 L64 40" fill="none" stroke="#fff" strokeWidth="3.5" />
            </svg>
          </div>);
      })}
      <div style={{position: 'absolute', left: x(Math.min(now, totalDur)), top: 0, bottom: 0,
        width: 4, background: '#FF3B30', boxShadow: '0 0 16px rgba(255,59,48,.8)'}}>
        <div style={{position: 'absolute', top: 0, left: -11, width: 26, height: 20,
          background: '#FF3B30', clipPath: 'polygon(0 0, 100% 0, 50% 100%)'}} />
      </div>
    </div>
  );
};

/** BreakdownLayout: result viewport (top) + process timeline (middle) +
 *  serif title (bottom) on black — the reference reel's layout grammar.
 *  The timeline is derived from this scene's own track spec, so the render
 *  shows its own edit structure. */
export const BreakdownScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const {fps} = useVideoConfig();
  const b = scene.breakdown!;
  return (
    <div style={{position: 'absolute', inset: 0, background: '#000', display: 'flex',
      flexDirection: 'column', alignItems: 'center', paddingTop: 190, gap: 46}}>
      <GridEffectView spec={b.result} width={984} height={554} theme={theme}
        durFrames={Math.round(scene.dur * fps)} />
      {b.note && <div style={{...serif, color: '#b9b9c2', fontSize: 36, fontStyle: 'italic'}}>
        ({b.note})</div>}
      <TimelineView tracks={b.tracks} totalDur={scene.dur} width={984} theme={theme}
        annotations={b.annotations} />
      <div style={{...serif, color: '#fff', fontSize: 72, textAlign: 'center',
        padding: '6px 60px 0'}}>{b.title}</div>
    </div>
  );
};
