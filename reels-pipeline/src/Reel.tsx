import React, {useEffect, useState} from 'react';
import {AbsoluteFill, Audio, Sequence, interpolate, spring, staticFile,
  useCurrentFrame, useVideoConfig, delayRender, continueRender} from 'remotion';
import type {ReelProps, Scene} from './types';
import {FPS} from './types';
import {SceneBody} from './components/Scenes';
import {KaraokeCaptions} from './components/Captions';

const TRANS = 9; // transition frames (~0.3s, CapCut whip/flash length)

/** Entrance transition wrapper: whip / zoom-punch / flash / glitch / slide.
 * Applied to the incoming scene over TRANS frames; outgoing scene is
 * held underneath via Sequence overlap. */
const TransitionWrap: React.FC<{kind: string; children: React.ReactNode}> = ({kind, children}) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  const p = interpolate(frame, [0, TRANS], [0, 1],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const s = spring({frame, fps, config: {damping: 16, stiffness: 220}});
  let transform = 'none'; let filter = 'none'; let opacity = 1;
  if (kind === 'whip') {
    transform = `translateX(${(1 - p) * 1080}px) skewX(${(1 - p) * -8}deg)`;
    filter = `blur(${(1 - p) * 18}px)`;
  } else if (kind === 'zoom-punch') {
    transform = `scale(${interpolate(s, [0, 1], [1.45, 1])})`;
    opacity = Math.min(1, p * 2.5);
  } else if (kind === 'slide') {
    transform = `translateY(${(1 - s) * 500}px)`;
    opacity = s;
  } else if (kind === 'glitch') {
    const j = frame < TRANS ? (Math.random() - 0.5) * 36 * (1 - p) : 0;
    transform = `translateX(${j}px)`;
    filter = frame < TRANS ? `hue-rotate(${(1 - p) * 90}deg) saturate(2.2)` : 'none';
  } else if (kind === 'flash') {
    opacity = p;
  }
  return (
    <AbsoluteFill style={{transform, filter, opacity}}>
      {children}
      {kind === 'flash' && frame < TRANS && (
        <AbsoluteFill style={{background: '#fff', opacity: (1 - p) * 0.9}} />)}
      {kind === 'zoom-punch' && frame < 5 && (
        <AbsoluteFill style={{background: '#fff', opacity: (5 - frame) / 5 * 0.55}} />)}
    </AbsoluteFill>
  );
};

const Background: React.FC<{theme: ReelProps['theme']}> = ({theme}) => {
  const frame = useCurrentFrame();
  const drift = Math.sin(frame / 90) * 40;
  return (
    <AbsoluteFill style={{background: theme.bg, overflow: 'hidden'}}>
      <div style={{position: 'absolute', width: 1200, height: 1200, borderRadius: 600,
        background: `radial-gradient(circle, ${theme.accent}2E 0%, transparent 65%)`,
        top: -420 + drift, right: -420}} />
      <div style={{position: 'absolute', width: 1000, height: 1000, borderRadius: 500,
        background: `radial-gradient(circle, ${theme.accent2}24 0%, transparent 65%)`,
        bottom: -380 - drift, left: -380}} />
      <div style={{position: 'absolute', inset: 0, opacity: 0.05,
        backgroundImage: 'repeating-linear-gradient(0deg, #fff 0 1px, transparent 1px 6px)'}} />
    </AbsoluteFill>
  );
};

const Chrome: React.FC<{props: ReelProps; starts: number[]}> = ({props, starts}) => {
  const frame = useCurrentFrame(); const {durationInFrames} = useVideoConfig();
  const idx = starts.filter((s) => frame >= s).length - 1;
  const scene = props.scenes[Math.max(0, idx)];
  return (
    <>
      <div style={{position: 'absolute', top: 0, left: 0, height: 10, zIndex: 60,
        width: `${(frame / durationInFrames) * 100}%`, background: props.theme.accent}} />
      <div style={{position: 'absolute', top: 64, left: 48, zIndex: 60,
        fontFamily: 'Pretendard', fontWeight: 900, fontSize: 44, color: '#fff',
        background: 'rgba(0,0,0,.55)', padding: '10px 30px', borderRadius: 999,
        border: `3px solid ${props.theme.accent}`}}>{props.account}</div>
      <div style={{position: 'absolute', top: 64, right: 48, zIndex: 60,
        fontFamily: 'Pretendard', fontWeight: 800, fontSize: 40, color: '#fff',
        background: 'rgba(0,0,0,.55)', padding: '10px 26px', borderRadius: 999}}>
        {Math.max(0, idx) + 1}/{props.scenes.length}</div>
      {scene?.source && (
        <div style={{position: 'absolute', left: 48, right: 48, bottom: 96, zIndex: 60,
          fontFamily: 'Pretendard', fontWeight: 700, fontSize: 37, lineHeight: 1.4,
          color: 'rgba(255,255,255,.92)', background: 'rgba(0,0,0,.55)',
          borderRadius: 20, padding: '14px 28px',
          textAlign: 'center'}}>{scene.source}</div>
      )}
    </>
  );
};

export const Reel: React.FC<ReelProps> = (props) => {
  const [handle] = useState(() => delayRender('fonts'));
  useEffect(() => {
    const faces = [
      new FontFace('Pretendard', `url(${staticFile('fonts/Pretendard-Black.otf')})`, {weight: '900'}),
      new FontFace('Pretendard', `url(${staticFile('fonts/Pretendard-ExtraBold.otf')})`, {weight: '800'}),
      new FontFace('Pretendard', `url(${staticFile('fonts/Pretendard-Bold.otf')})`, {weight: '700'}),
      new FontFace('JetBrainsMono', `url(${staticFile('fonts/JetBrainsMono-Bold.ttf')})`, {weight: '700'}),
    ];
    Promise.all(faces.map((f) => f.load().then((l) => document.fonts.add(l))))
      .then(() => continueRender(handle))
      .catch(() => continueRender(handle));
  }, [handle]);

  const starts: number[] = [];
  let acc = 0;
  for (const s of props.scenes) { starts.push(Math.round(acc * FPS)); acc += s.dur; }
  const totalSec = acc;

  // BGM ducking: dip under every SFX cue and scene-change impact,
  // sidechain-style envelope computed from the cue sheet.
  const duckPoints: number[] = [];
  props.scenes.forEach((s, i) => {
    duckPoints.push(starts[i] / FPS);
    (s.sfx ?? []).forEach((c) => duckPoints.push(starts[i] / FPS + c.at));
  });
  const bgmVolume = (f: number) => {
    const t = f / FPS;
    let v = props.voice ? 0.13 : 0.32;
    for (const d of duckPoints) {
      const dt = t - d;
      if (dt >= 0 && dt < 0.45) v = Math.min(v, (props.voice ? 0.13 : 0.32) - 0.08 * Math.exp(-dt * 7));
    }
    if (t > totalSec - 1) v *= Math.max(0, totalSec - t);
    return v;
  };

  return (
    <AbsoluteFill style={{background: props.theme.bg}}>
      <Background theme={props.theme} />
      {props.scenes.map((scene: Scene, i: number) => {
        const from = starts[i];
        const durF = Math.round(scene.dur * FPS) + (i < props.scenes.length - 1 ? TRANS : 0);
        return (
          <Sequence key={i} from={from} durationInFrames={durF}>
            <TransitionWrap kind={i === 0 ? 'zoom-punch' : scene.transition ?? 'slide'}>
              <div style={{position:'absolute',inset:0,transform:'translateY(-30px) scale(1.03)'}}><SceneBody scene={scene} theme={props.theme} /></div>
            </TransitionWrap>
            <KaraokeCaptions text={scene.caption} emphasis={scene.emphasis}
              durFrames={Math.round(scene.dur * FPS)} timings={scene.words}
              accent={props.theme.accent} fg={props.theme.fg} />
            {scene.voice && (
              <Sequence from={Math.round(scene.voice.at * FPS)}>
                <Audio src={staticFile(scene.voice.src)} volume={1} />
              </Sequence>
            )}
            {(scene.sfx ?? []).map((cue, j) => (
              <Sequence key={j} from={Math.round(cue.at * FPS)}>
                <Audio src={staticFile(`sfx/${cue.name}.wav`)} volume={props.voice ? 0.45 : 0.9} />
              </Sequence>
            ))}
          </Sequence>
        );
      })}
      <Chrome props={props} starts={starts} />
      {props.bgm && <Audio src={staticFile(props.bgm)} volume={bgmVolume} loop />}
    </AbsoluteFill>
  );
};
