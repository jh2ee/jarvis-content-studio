import React from 'react';
import {spring, useCurrentFrame, useVideoConfig, interpolate, Img, staticFile, Easing} from 'remotion';
import type {Scene, ReelProps} from '../types';
import {BreakdownScene, GridEffectScene} from './GridGrammar';

type T = ReelProps['theme'];
const font = {fontFamily: 'Pretendard'} as const;

export const Badge: React.FC<{text: string; theme: T; delay?: number}> = ({text, theme, delay = 8}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const s = spring({frame: frame - delay, fps, config: {damping: 10, stiffness: 200}});
  return <div style={{...font, display: 'inline-block', background: theme.danger, color: '#fff',
    fontWeight: 900, fontSize: 54, padding: '14px 36px', borderRadius: 999,
    transform: `scale(${s}) rotate(-3deg)`, boxShadow: '0 12px 40px rgba(0,0,0,.5)',
    border: '5px solid #fff'}}>{text}</div>;
};

export const HookScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const h = scene.hook!;
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', alignItems: 'center', gap: 44, padding: '0 60px'}}>
      {h.lines.map((line, i) => {
        const s = spring({frame: frame - i * 10, fps, config: {damping: 11, stiffness: 220}});
        const parts = line.split(h.keyword);
        const units = (l: string) => [...l].reduce((a, ch) => a + (/[\uAC00-\uD7A3]/.test(ch) ? 1 : ch === ' ' ? 0.35 : /[0-9A-Za-z]/.test(ch) ? 0.58 : 0.4), 0);
        const fs = Math.min(164, Math.floor(900 / Math.max(...h.lines.map(units))));
        return (
          <div key={i} style={{...font, fontWeight: 900, fontSize: fs, lineHeight: 1.08,
            letterSpacing: -5, color: theme.fg, textAlign: 'center',
            transform: `scale(${interpolate(s, [0, 1], [1.6, 1])}) translateY(${interpolate(s, [0, 1], [60, 0])}px)`,
            opacity: s, textShadow: '0 8px 0 rgba(0,0,0,.6)'}}>
            {parts.map((p, j) => (
              <React.Fragment key={j}>{p}
                {j < parts.length - 1 && <span style={{color: theme.accent}}>{h.keyword}</span>}
              </React.Fragment>
            ))}
          </div>
        );
      })}
      {h.badge && <Badge text={h.badge} theme={theme} delay={26} />}
      {h.sub && (
        <div style={{...font, color: theme.fg, fontWeight: 800, fontSize: 46,
          lineHeight: 1.45, textAlign: 'center', maxWidth: 920,
          background: 'rgba(255,255,255,.10)', border: `3px solid ${theme.accent}`,
          borderRadius: 28, padding: '26px 36px',
          opacity: interpolate(frame, [24, 38], [0, 1],
            {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>{h.sub}</div>
      )}
    </div>
  );
};

export const TierScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const t = scene.tier!;
  const s1 = spring({frame, fps, config: {damping: 11, stiffness: 220}});
  const s2 = spring({frame: frame - 14, fps, config: {damping: 12, stiffness: 210}});
  const s3 = spring({frame: frame - 30, fps, config: {damping: 12, stiffness: 210}});
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', alignItems: 'center', gap: 30, padding: '0 56px 220px'}}>
      <div style={{...font, background: theme.accent, color: '#0A0A0A', fontWeight: 900,
        fontSize: 148, letterSpacing: -5, lineHeight: 1, padding: '22px 64px',
        borderRadius: 36, transform: `scale(${interpolate(s1, [0, 1], [1.5, 1])}) rotate(-2deg)`,
        opacity: s1, boxShadow: `0 24px 70px ${theme.accent}55`}}>{t.ram}</div>
      <div style={{...font, color: theme.accent2, fontWeight: 900, fontSize: 72,
        lineHeight: 0.9, opacity: s2}}>↓ 첫 후보</div>
      <div style={{...font, color: theme.fg, fontWeight: 900, fontSize: 118,
        letterSpacing: -4, lineHeight: 1.05, textAlign: 'center',
        transform: `translateY(${interpolate(s2, [0, 1], [70, 0])}px)`, opacity: s2,
        textShadow: '0 8px 0 rgba(0,0,0,.6)'}}>{t.model}</div>
      <div style={{...font, color: '#0A0A0A', background: theme.accent2, fontWeight: 900,
        fontSize: 56, letterSpacing: -2, padding: '14px 40px', borderRadius: 999,
        opacity: s3, transform: `scale(${s3})`}}>{t.file}</div>
      <div style={{...font, color: theme.fg, fontWeight: 700, fontSize: 48,
        textAlign: 'center', lineHeight: 1.4, whiteSpace: 'pre-line', opacity: s3}}>{t.note}</div>
      {t.caution && (
        <div style={{...font, color: '#fff', background: 'rgba(255,69,58,.16)',
          border: `3px solid ${theme.danger}`, fontWeight: 800, fontSize: 46,
          lineHeight: 1.4, textAlign: 'center', borderRadius: 24,
          padding: '22px 34px', maxWidth: 920, whiteSpace: 'pre-line',
          opacity: interpolate(frame, [52, 66], [0, 1],
            {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>{t.caution}</div>
      )}
    </div>
  );
};

export const TerminalScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const tm = scene.terminal!;
  const typed = Math.floor(interpolate(frame, [6, 36], [0, tm.cmd.length],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}));
  const s = spring({frame, fps, config: {damping: 14, stiffness: 160}});
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', padding: '0 48px', gap: 36}}>
      <div style={{...font, color: theme.accent, fontWeight: 900, fontSize: 56, letterSpacing: -2}}>{tm.title}</div>
      <div style={{background: '#0D1117', borderRadius: 28, border: '3px solid #30363D',
        padding: '44px 40px', transform: `translateY(${interpolate(s, [0, 1], [80, 0])}px) scale(${interpolate(s, [0, 1], [0.94, 1])})`,
        boxShadow: '0 30px 80px rgba(0,0,0,.7)'}}>
        <div style={{display: 'flex', gap: 14, marginBottom: 34}}>
          {['#FF5F57', '#FEBC2E', '#28C840'].map((c) => (
            <div key={c} style={{width: 26, height: 26, borderRadius: 13, background: c}} />))}
        </div>
        <div style={{fontFamily: 'JetBrainsMono', fontSize: 46, color: '#7EE787', marginBottom: 28}}>
          $ {tm.cmd.slice(0, typed)}<span style={{opacity: frame % 30 < 15 ? 1 : 0}}>▋</span>
        </div>
        {tm.lines.map((l, i) => {
          const o = interpolate(frame, [40 + i * 14, 52 + i * 14], [0, 1],
            {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
          const hl = tm.highlight && l.includes(tm.highlight);
          return <div key={i} style={{fontFamily: 'JetBrainsMono', fontSize: 44, lineHeight: 1.5,
            color: hl ? '#0A0A0A' : '#E6EDF3', background: hl ? theme.accent : 'transparent',
            borderRadius: 10, padding: '2px 12px', opacity: o, whiteSpace: 'pre-wrap'}}>{l}</div>;
        })}
      </div>
      {tm.note && <div style={{...font, color: '#fff', fontSize: 44, fontWeight: 800,
        lineHeight: 1.4, background: 'rgba(255,255,255,.10)',
        border: `3px solid ${theme.accent2}`, borderRadius: 24,
        padding: '22px 32px', textAlign: 'center'}}>{tm.note}</div>}
    </div>
  );
};

export const ChartScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const ch = scene.chart!;
  const max = Math.max(...ch.bars.map((b) => b.value), ch.limit?.value ?? 0) * 1.15;
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', padding: '0 64px', gap: 30}}>
      <div style={{...font, color: theme.fg, fontWeight: 900, fontSize: 72, letterSpacing: -3}}>{ch.title}</div>
      <div style={{position: 'relative', display: 'flex', flexDirection: 'column', gap: 34, marginTop: 20}}>
        {ch.bars.map((b, i) => {
          const s = spring({frame: frame - 14 - i * 16, fps, config: {damping: 16, stiffness: 130}});
          const w = (b.value / max) * 100 * s;
          const shown = (b.value * s);
          return (
            <div key={i}>
              <div style={{display: 'flex', justifyContent: 'space-between', marginBottom: 10}}>
                <span style={{...font, color: theme.fg, fontWeight: 800, fontSize: 50}}>{b.label}</span>
                <span style={{...font, color: b.danger ? theme.danger : theme.accent,
                  fontWeight: 900, fontSize: 58}}>
                  {shown % 1 ? shown.toFixed(1) : Math.round(shown)}{ch.unit}</span>
              </div>
              <div style={{height: 64, background: 'rgba(255,255,255,.12)', borderRadius: 16, overflow: 'hidden'}}>
                <div style={{height: '100%', width: `${w}%`, borderRadius: 16,
                  background: b.danger
                    ? `repeating-linear-gradient(45deg, ${theme.danger} 0 24px, #B71C1C 24px 48px)`
                    : `linear-gradient(90deg, ${theme.accent2}, ${theme.accent})`}} />
              </div>
            </div>
          );
        })}
        {ch.limit && (
          <div style={{position: 'absolute', top: -16, bottom: -16,
            left: `${(ch.limit.value / max) * 100}%`, width: 6,
            background: theme.danger, opacity: interpolate(frame, [50, 62], [0, 1],
              {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>
            <div style={{...font, position: 'absolute', top: 8, left: -90, width: 200,
              textAlign: 'center', color: theme.danger, fontWeight: 900, fontSize: 42}}>
              {ch.limit.label}</div>
          </div>
        )}
      </div>
    </div>
  );
};

export const CompareScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const c = scene.compare!;
  const card = (side: {title: string; body: string}, dir: number, delay: number, color: string) => {
    const s = spring({frame: frame - delay, fps, config: {damping: 13, stiffness: 180}});
    return (
      <div style={{flex: 1, background: 'rgba(255,255,255,.07)', border: `4px solid ${color}`,
        borderRadius: 32, padding: '40px 34px',
        transform: `translateX(${interpolate(s, [0, 1], [dir * 420, 0])}px) rotate(${interpolate(s, [0, 1], [dir * 4, 0])}deg)`,
        opacity: s}}>
        <div style={{...font, color, fontWeight: 900, fontSize: 52, lineHeight: 1.2, marginBottom: 22}}>{side.title}</div>
        <div style={{...font, color: theme.fg, fontWeight: 700, fontSize: 42, lineHeight: 1.45, whiteSpace: 'pre-line'}}>{side.body}</div>
      </div>
    );
  };
  const vs = spring({frame: frame - 30, fps, config: {damping: 9, stiffness: 240}});
  const verdict = spring({frame: frame - 48, fps, config: {damping: 12, stiffness: 200}});
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', padding: '0 48px', gap: 44}}>
      <div style={{display: 'flex', gap: 28, alignItems: 'stretch', position: 'relative'}}>
        {card(c.left, -1, 4, theme.accent2)}
        {card(c.right, 1, 14, theme.accent)}
        <div style={{...font, position: 'absolute', left: '50%', top: '50%', zIndex: 5,
          transform: `translate(-50%,-50%) scale(${vs}) rotate(-6deg)`,
          background: theme.danger, color: '#fff', fontWeight: 900, fontSize: 48,
          width: 108, height: 108, borderRadius: 54, display: 'flex',
          alignItems: 'center', justifyContent: 'center', border: '6px solid #fff',
          boxShadow: '0 16px 44px rgba(0,0,0,.55)'}}>VS</div>
      </div>
      <div style={{...font, textAlign: 'center', color: theme.fg, fontWeight: 900,
        fontSize: 64, letterSpacing: -2, opacity: verdict,
        transform: `translateY(${interpolate(verdict, [0, 1], [50, 0])}px)`}}>{c.verdict}</div>
    </div>
  );
};

export const CounterScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const c = scene.counter!;
  const p = interpolate(frame, [10, 62], [0, 1], {extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
  const val = c.from + (c.to - c.from) * p;
  const punch = spring({frame: frame - 62, fps, config: {damping: 8, stiffness: 260}});
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', alignItems: 'center', gap: 34, padding: '0 60px'}}>
      <div style={{...font, color: theme.accent2, fontWeight: 900, fontSize: 56}}>{c.label}</div>
      <div style={{...font, color: '#9BA3AB', fontWeight: 800, fontSize: 52}}>{c.formula}</div>
      <div style={{...font, color: theme.accent, fontWeight: 900, fontSize: 230,
        letterSpacing: -8, lineHeight: 1,
        transform: `scale(${1 + punch * 0.12})`,
        textShadow: `0 0 70px ${theme.accent}66`}}>
        {c.to % 1 ? val.toFixed(1) : Math.round(val)}
        <span style={{fontSize: 92, letterSpacing: -3}}>{c.suffix}</span>
      </div>
      <div style={{...font, color: theme.fg, fontWeight: 800, fontSize: 46, textAlign: 'center',
        lineHeight: 1.45, maxWidth: 920,
        background: 'rgba(255,255,255,.10)', border: `3px solid ${theme.accent}`,
        borderRadius: 28, padding: '24px 36px',
        opacity: interpolate(frame, [40, 56], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>
        {c.sub}</div>
    </div>
  );
};

export const WarningScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const w = scene.warning!;
  const shake = frame < 18 ? Math.sin(frame * 2.4) * (18 - frame) * 0.7 : 0;
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', padding: '0 64px', gap: 40, transform: `translateX(${shake}px)`}}>
      <div style={{...font, color: theme.danger, fontWeight: 900, fontSize: 84, letterSpacing: -4}}>
        ⚠ {w.title}</div>
      {w.items.map((it, i) => {
        const s = spring({frame: frame - 14 - i * 16, fps, config: {damping: 13, stiffness: 210}});
        return (
          <div key={i} style={{display: 'flex', alignItems: 'center', gap: 26,
            background: 'rgba(255,69,58,.13)', border: `3px solid ${theme.danger}`,
            borderRadius: 24, padding: '30px 36px', opacity: s,
            transform: `translateX(${interpolate(s, [0, 1], [-160, 0])}px)`}}>
            <span style={{...font, color: theme.danger, fontWeight: 900, fontSize: 60}}>✕</span>
            <span style={{...font, color: theme.fg, fontWeight: 800, fontSize: 50, letterSpacing: -2, lineHeight: 1.35}}>{it}</span>
          </div>
        );
      })}
    </div>
  );
};

export const CtaScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const c = scene.cta!;
  const s = spring({frame, fps, config: {damping: 11, stiffness: 200}});
  const bounce = Math.sin(frame / 7) * 10;
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', alignItems: 'center', gap: 46, padding: '0 60px'}}>
      {c.badge && <Badge text={c.badge} theme={theme} delay={20} />}
      <div style={{...font, color: theme.fg, fontWeight: 900, fontSize: 84, letterSpacing: -3}}>댓글에</div>
      <div style={{...font, background: theme.accent, color: '#0A0A0A', fontWeight: 900,
        fontSize: 170, letterSpacing: -6, padding: '18px 70px', borderRadius: 36,
        transform: `scale(${s}) rotate(-2deg)`, boxShadow: `0 24px 70px ${theme.accent}55`}}>
        ‘{c.keyword}’</div>
      <div style={{...font, color: theme.fg, fontWeight: 800, fontSize: 58, textAlign: 'center', lineHeight: 1.4, whiteSpace: 'pre-line'}}>{c.promise}</div>
      <div style={{fontSize: 92, transform: `translateY(${bounce}px)`}}>👇</div>
    </div>
  );
};

export const MediaScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const m = scene.media!;
  const dur = scene.dur * fps;
  const zoom = interpolate(frame, [0, dur], [1.04, 1.14]);
  const punch = spring({frame: frame - Math.round(dur * 0.55), fps,
    config: {damping: 14, stiffness: 160}});
  return (
    <div style={{position: 'absolute', inset: 0, overflow: 'hidden'}}>
      <Img src={staticFile(m.src)} style={{width: '100%', height: '100%', objectFit: 'cover',
        transform: `scale(${zoom + punch * 0.08})`}} />
      {m.label && <div style={{...font, position: 'absolute', top: 170, left: 48,
        background: 'rgba(0,0,0,.72)', color: '#fff', fontWeight: 800, fontSize: 40,
        padding: '12px 28px', borderRadius: 999}}>{m.label}</div>}
      <div style={{...font, position: 'absolute', top: 170, right: 48,
        background: m.kind === 'generated' ? theme.danger : theme.accent2,
        color: '#0A0A0A', fontWeight: 900, fontSize: 34,
        padding: '10px 24px', borderRadius: 999}}>
        {m.kind === 'generated' ? 'AI 생성' : m.kind === 'capture' ? '실제 캡처' : m.kind === 'official' ? '공식 이미지' : '스톡'}</div>
    </div>
  );
};

/** Grid-cut scene: 2x2 / 3x3 cells pop in staggered, one cell highlighted.
 *  Cells are real media (src) when present, else label cards. */
export const GridScene: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const g = scene.grid!;
  const gap = 18;
  return (
    <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
      justifyContent: 'center', padding: '150px 48px 330px', gap: 36}}>
      {g.title && <div style={{...font, color: theme.fg, fontWeight: 900, fontSize: 76,
        letterSpacing: -3, textAlign: 'center'}}>{g.title}</div>}
      <div style={{display: 'grid', gridTemplateColumns: `repeat(${g.cols}, 1fr)`, gap}}>
        {g.cells.map((c, i) => {
          const s = spring({frame: frame - i * 7, fps, config: {damping: 12, stiffness: 230}});
          const hi = c.highlight;
          const pulse = hi ? 1 + 0.03 * Math.sin((frame - i * 7) / 6) : 1;
          return (
            <div key={i} style={{position: 'relative', aspectRatio: '1 / 1', overflow: 'hidden',
              borderRadius: 28, background: hi ? theme.accent : 'rgba(255,255,255,.08)',
              border: hi ? `6px solid ${theme.accent}` : '3px solid rgba(255,255,255,.18)',
              transform: `scale(${interpolate(s, [0, 1], [0.6, 1]) * pulse})`, opacity: s,
              boxShadow: hi ? `0 18px 60px ${theme.accent}66` : 'none'}}>
              {c.src && <Img src={staticFile(c.src)} style={{position: 'absolute', inset: 0,
                width: '100%', height: '100%', objectFit: 'cover'}} />}
              <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
                justifyContent: c.src ? 'flex-end' : 'center', alignItems: 'center', gap: 8,
                padding: 24, background: c.src ? 'linear-gradient(transparent 45%, rgba(0,0,0,.78))' : 'none'}}>
                <div style={{...font, fontWeight: 900, textAlign: 'center', lineHeight: 1.12,
                  fontSize: g.cols === 2 ? 64 : 48,
                  color: hi && !c.src ? '#0A0A0A' : '#fff',
                  textShadow: c.src ? '0 4px 0 rgba(0,0,0,.6)' : 'none'}}>{c.label}</div>
                {c.sub && <div style={{...font, fontWeight: 700, textAlign: 'center',
                  fontSize: g.cols === 2 ? 40 : 32,
                  color: hi && !c.src ? '#0A0A0A' : theme.accent}}>{c.sub}</div>}
              </div>
              {c.kind === 'generated' && <div style={{...font, position: 'absolute', top: 14, right: 14,
                background: theme.danger, color: '#fff', fontWeight: 900, fontSize: 26,
                padding: '6px 16px', borderRadius: 999}}>AI 생성</div>}
            </div>
          );
        })}
      </div>
      {g.note && <div style={{...font, color: theme.fg, fontWeight: 700, fontSize: 42,
        textAlign: 'center', opacity: interpolate(frame, [g.cells.length * 7 + 8, g.cells.length * 7 + 22],
          [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>{g.note}</div>}
    </div>
  );
};

export const SceneBody: React.FC<{scene: Scene; theme: T}> = ({scene, theme}) => {
  switch (scene.type) {
    case 'studio-note':
    case 'hook': return <HookScene scene={scene} theme={theme} />;
    case 'tier': return <TierScene scene={scene} theme={theme} />;
    case 'terminal': return <TerminalScene scene={scene} theme={theme} />;
    case 'chart': return <ChartScene scene={scene} theme={theme} />;
    case 'compare': return <CompareScene scene={scene} theme={theme} />;
    case 'counter': return <CounterScene scene={scene} theme={theme} />;
    case 'warning': return <WarningScene scene={scene} theme={theme} />;
    case 'cta': return <CtaScene scene={scene} theme={theme} />;
    case 'media': return <MediaScene scene={scene} theme={theme} />;
    case 'grid': return <GridScene scene={scene} theme={theme} />;
    case 'grid-effect': return <GridEffectScene scene={scene} theme={theme} />;
    case 'breakdown': return <BreakdownScene scene={scene} theme={theme} />;
    default: return <HookScene scene={scene} theme={theme} />;
  }
};
