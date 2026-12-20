import React from 'react';
import {spring, useCurrentFrame, useVideoConfig, interpolate} from 'remotion';

/** CapCut-style karaoke-pop captions: words chunked 4 at a time,
 * active word scales up with accent pill, emphasis words colored.
 * Timing: real word timings from the voice track when scene.words is
 * present (scripts/make_voice.py); even split as fallback. */
export const KaraokeCaptions: React.FC<{
  text: string; emphasis?: string[]; durFrames: number;
  accent: string; fg: string;
  timings?: {w: string; start: number; end: number}[];
}> = ({text, emphasis = [], durFrames, accent, fg, timings}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const words = timings?.map((t) => t.w) ?? text.split(/\s+/).filter(Boolean);
  const per = durFrames / words.length;
  const now = frame / fps;
  const active = timings
    ? Math.max(0, timings.findIndex((t) => now < t.end) === -1
        ? words.length - 1
        : timings.findIndex((t) => now < t.end))
    : Math.min(words.length - 1, Math.floor(frame / per));
  const chunkStart = Math.floor(active / 4) * 4;
  const chunk = words.slice(chunkStart, chunkStart + 4);
  return (
    <div style={{
      position: 'absolute', left: 40, right: 40, bottom: 300,
      display: 'flex', flexWrap: 'wrap', justifyContent: 'center',
      gap: '10px 14px', zIndex: 40,
    }}>
      {chunk.map((w, i) => {
        const idx = chunkStart + i;
        const isActive = idx === active;
        const isEmph = emphasis.some((e) => w.includes(e));
        const pop = spring({frame: frame - (timings ? timings[idx].start * fps : idx * per), fps,
          config: {damping: 12, stiffness: 260, mass: 0.6}});
        const scale = isActive ? interpolate(pop, [0, 1], [1.35, 1.18]) : 1;
        return (
          <span key={idx} style={{
            fontFamily: 'Pretendard', fontWeight: 900, fontSize: 76,
            lineHeight: 1.15, letterSpacing: -2,
            color: isActive ? '#0A0A0A' : isEmph ? accent : fg,
            background: isActive ? accent : 'transparent',
            padding: isActive ? '2px 18px' : '2px 4px',
            borderRadius: 18, transform: `scale(${scale}) rotate(${isActive ? -1.5 : 0}deg)`,
            textShadow: isActive ? 'none' : '0 4px 0 rgba(0,0,0,.85), 0 0 24px rgba(0,0,0,.6)',
            WebkitTextStroke: isActive ? '0' : '2px rgba(0,0,0,.55)',
          }}>{w}</span>
        );
      })}
    </div>
  );
};
