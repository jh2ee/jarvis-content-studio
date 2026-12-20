import React, {useEffect, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Player, PlayerRef} from '@remotion/player';
import {Reel} from './Reel';
import {FPS, totalFrames, ReelProps} from './types';

const PROJECTS = [
  {label: 'RAM v6 (@example-ai)', url: '../examples/ram-v6.json'},
  {label: '연금 v6 (@example-money)', url: '../examples/pension-v6.json'},
  {label: 'RAM v7 (보이스)', url: '../examples/ram-v7.json'},
  {label: '연금 v7 (보이스)', url: '../examples/pension-v7.json'},
  {label: '그리드 데모', url: '../examples/grid-demo.json'},
  {label: 'S4 검증 (그리드+다음 컷, 보이스)', url: '../examples/verify-s4.json'},
  {label: '그리드 문법 (breakdown/fit/flash/release)', url: '../examples/grid-grammar.json'},
];
const GRID_MODES = ['crop-to-grid', 'fit-to-grid', 'crop-flash', 'flash-release'];
const TRANS = ['whip', 'zoom-punch', 'flash', 'glitch', 'slide'];

const App: React.FC = () => {
  const [proj, setProj] = useState<ReelProps | null>(null);
  const [sel, setSel] = useState(0);
  const [history, setHistory] = useState<ReelProps[]>([]);
  const [future, setFuture] = useState<ReelProps[]>([]);
  const playerRef = useRef<PlayerRef>(null);

  const load = async (url: string) => {
    const r = await fetch(url);
    setProj(await r.json());
    setSel(0); setHistory([]); setFuture([]);
  };
  useEffect(() => { load(PROJECTS[0].url); }, []);

  const frames = useMemo(() => (proj ? totalFrames(proj) : 1), [proj]);
  if (!proj) return <div style={{color: '#fff', padding: 24}}>불러오는 중…</div>;
  const scene = proj.scenes[sel];
  const patch = (p: Partial<ReelProps['scenes'][number]>) => {
    setHistory((h) => [...h.slice(-29), proj]);
    setFuture([]);
    const scenes = proj.scenes.map((s, i) => (i === sel ? {...s, ...p} : s));
    setProj({...proj, scenes});
  };
  const undo = () => {
    const prev = history[history.length - 1];
    if (!prev) return;
    setHistory(history.slice(0, -1));
    setFuture((f) => [proj, ...f]);
    setProj(prev);
  };
  const redo = () => {
    const next = future[0];
    if (!next) return;
    setFuture(future.slice(1));
    setHistory((h) => [...h.slice(-29), proj]);
    setProj(next);
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey)) return;
      const k = e.key.toLowerCase();
      if (k === 'z' && !e.shiftKey) { e.preventDefault(); undo(); }
      else if ((k === 'z' && e.shiftKey) || k === 'y') { e.preventDefault(); redo(); }
    };
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  });
  const seekScene = (i: number) => {
    setSel(i);
    const from = proj.scenes.slice(0, i).reduce((a, s) => a + s.dur, 0);
    playerRef.current?.seekTo(Math.round(from * FPS) + 2);
  };
  const exportJson = () => {
    const blob = new Blob([JSON.stringify(proj, null, 2)], {type: 'application/json'});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${proj.id}-edited.json`;
    a.click();
  };

  return (
    <div style={{display: 'grid', gridTemplateColumns: '300px 1fr 320px', gap: 14,
      padding: 14, alignItems: 'start', fontFamily: 'Pretendard, sans-serif'}}>
      <section className="panel">
        <h2>장면 그리드 컷</h2>
        <select onChange={(e) => load(e.target.value)} style={{width: '100%', marginBottom: 12}}>
          {PROJECTS.map((p) => <option key={p.url} value={p.url}>{p.label}</option>)}
        </select>
        <div style={{display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10}}>
          {proj.scenes.map((s, i) => (
            <div key={i} onClick={() => seekScene(i)} className={'card' + (i === sel ? ' sel' : '')}>
              <div className="t">{i + 1}. {s.type} · {s.transition ?? 'slide'}</div>
              <div className="cap">{s.caption}</div>
              <div className="meta">{s.dur}s · SFX {(s.sfx ?? []).length}개{s.voice ? ' · 🎙 보이스' : ''}</div>
            </div>
          ))}
        </div>
      </section>
      <section className="panel" style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12}}>
        <h2 style={{alignSelf: 'flex-start'}}>실제 컴포지션 프리뷰 (@remotion/player)</h2>
        <div style={{width: 'min(360px,88vw)', borderRadius: 26, overflow: 'hidden',
          border: '3px solid #333', boxShadow: '0 24px 70px rgba(0,0,0,.6)'}}>
          <Player ref={playerRef} component={Reel} inputProps={proj}
            durationInFrames={frames} fps={FPS} compositionWidth={1080} compositionHeight={1920}
            style={{width: '100%'}} controls loop clickToPlay doubleClickToFullscreen />
        </div>
        <div style={{fontSize: 12, color: '#8b98a9'}}>
          프리뷰와 렌더가 같은 JSON·장면 컴포넌트·폰트·소스를 공유한다.
          편집하면 즉시 반영된다.
        </div>
        <div style={{width: '100%'}}>
          <div style={{position: 'relative', height: 56, background: '#1c2330',
            border: '1px solid #2a3342', borderRadius: 10, overflow: 'hidden'}}>
            {(() => { let acc = 0; const T = proj.scenes.reduce((a, s) => a + s.dur, 0);
              return proj.scenes.map((s, i) => { const left = acc / T * 100; acc += s.dur;
                return <div key={i} title="드래그: 컷 길이 조정"
                  onClick={() => seekScene(i)}
                  onPointerDown={(ev) => { const x0 = ev.clientX; const d0 = s.dur;
                    setHistory((h) => [...h.slice(-29), proj]); setFuture([]);
                    const W = (ev.currentTarget.parentElement as HTMLElement).clientWidth;
                    const mv = (e2: PointerEvent) => {
                      const dur = Math.max(1.5, Math.round((d0 + (e2.clientX - x0) / W * T) * 2) / 2);
                      setProj((p) => p && {...p, scenes: p.scenes.map((x, j) => j === i ? {...x, dur} : x)});
                    };
                    const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); };
                    addEventListener('pointermove', mv); addEventListener('pointerup', up); }}
                  style={{position: 'absolute', top: 5, bottom: 18, left: left + '%',
                    width: s.dur / T * 100 + '%', borderRadius: 7, cursor: 'ew-resize',
                    background: i === sel ? '#b6f09c' : '#2c4a2e', color: i === sel ? '#0a0a0a' : '#e6edf3',
                    border: '1px solid #b6f09c', fontSize: 10, padding: '3px 5px',
                    overflow: 'hidden', whiteSpace: 'nowrap'}}>{i + 1} {s.type}</div>; }); })()}
          </div>
          <div style={{display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#8b98a9', marginTop: 4}}>
            <span>타임라인 — 블록 드래그로 길이 조정</span>
            <span>{proj.scenes.reduce((a, s) => a + s.dur, 0).toFixed(1)}s</span>
          </div>
        </div>
        <div style={{display: 'flex', gap: 8}}>
          <button onClick={undo} disabled={!history.length}>↩ 실행 취소 ({history.length})</button>
          <button onClick={redo} disabled={!future.length}>↪ 재적용 ({future.length})</button>
          <button onClick={exportJson}>JSON 내보내기</button>
        </div>
      </section>
      <aside className="panel">
        <h2>인스펙터 — 컷 {sel + 1} ({scene.type})</h2>
        <label>자막 (대본)</label>
        <textarea value={scene.caption} onChange={(e) => patch({caption: e.target.value})} />
        <label>길이 {scene.dur}s</label>
        <input type="range" min={1.5} max={9} step={0.5} value={scene.dur}
          onChange={(e) => patch({dur: Number(e.target.value)})} style={{width: '100%'}} />
        <label>전환 효과</label>
        <select value={scene.transition ?? 'slide'} style={{width: '100%'}}
          onChange={(e) => { patch({transition: e.target.value}); seekScene(sel); }}>
          {TRANS.map((t) => <option key={t}>{t}</option>)}
        </select>
        <label>강조어 (쉼표 구분)</label>
        <input value={(scene.emphasis ?? []).join(', ')} style={{width: '100%'}}
          onChange={(e) => patch({emphasis: e.target.value.split(',').map((x) => x.trim()).filter(Boolean)})} />
        {scene.grid && <>
          <label>그리드 셀 편집 (이미지 교체 포함)</label>
          {scene.grid.cells.map((c, ci) => (
            <div key={ci} style={{border: '1px solid #2a3342', borderRadius: 10, padding: 8, marginBottom: 8}}>
              <input value={c.label} style={{width: '100%', marginBottom: 6}} placeholder="라벨"
                onChange={(e) => patch({grid: {...scene.grid!, cells: scene.grid!.cells.map((x, j) => j === ci ? {...x, label: e.target.value} : x)}})} />
              <input value={c.sub ?? ''} style={{width: '100%', marginBottom: 6}} placeholder="설명"
                onChange={(e) => patch({grid: {...scene.grid!, cells: scene.grid!.cells.map((x, j) => j === ci ? {...x, sub: e.target.value} : x)}})} />
              <select value={c.src ?? ''} style={{width: '100%'}}
                onChange={(e) => patch({grid: {...scene.grid!, cells: scene.grid!.cells.map((x, j) => j === ci
                  ? {...x, src: e.target.value || undefined, kind: e.target.value ? 'capture' as const : undefined} : x)}})}>
                <option value="">이미지 없음 (라벨 카드)</option>
                <option value="assets/ram-taskmanager-capture.png">실제 캡처: 작업 관리자</option>
              </select>
              <label style={{display: 'flex', gap: 6, alignItems: 'center'}}>
                <input type="checkbox" checked={!!c.highlight}
                  onChange={(e) => patch({grid: {...scene.grid!, cells: scene.grid!.cells.map((x, j) => j === ci ? {...x, highlight: e.target.checked} : x)}})} />
                하이라이트 셀</label>
            </div>
          ))}
        </>}
        {(scene.gridEffect || scene.breakdown) && (() => {
          const spec = scene.gridEffect ?? scene.breakdown!.result;
          const setSpec = (p: object) => scene.gridEffect
            ? patch({gridEffect: {...spec, ...p}})
            : patch({breakdown: {...scene.breakdown!, result: {...spec, ...p}}});
          return <>
            <label>그리드 이펙트 모드</label>
            <select value={spec.mode} style={{width: '100%'}}
              onChange={(e) => { setSpec({mode: e.target.value}); seekScene(sel); }}>
              {GRID_MODES.map((m) => <option key={m}>{m}</option>)}
            </select>
            <label>셀 간격 gap {spec.gap ?? 0}px</label>
            <input type="range" min={0} max={24} step={2} value={spec.gap ?? 0}
              onChange={(e) => setSpec({gap: Number(e.target.value)})} style={{width: '100%'}} />
            <label>셀 오프셋 {spec.offsetFrames ?? 4}f · 플래시 {spec.flashFrames ?? 3}f</label>
            <input type="range" min={0} max={12} step={1} value={spec.offsetFrames ?? 4}
              onChange={(e) => setSpec({offsetFrames: Number(e.target.value)})} style={{width: '100%'}} />
            <input type="range" min={0} max={8} step={1} value={spec.flashFrames ?? 3}
              onChange={(e) => setSpec({flashFrames: Number(e.target.value)})} style={{width: '100%'}} />
            <label>오프셋 패턴</label>
            <select value={spec.offsetPattern ?? 'diagonal'} style={{width: '100%'}}
              onChange={(e) => setSpec({offsetPattern: e.target.value})}>
              {['diagonal', 'row', 'col', 'seeded'].map((m) => <option key={m}>{m}</option>)}
            </select>
          </>;
        })()}
        {scene.voice && <>
          <label>보이스 (v7)</label>
          <div style={{fontSize: 13, color: '#8b98a9'}}>
            {scene.voice.src} · {scene.voice.at}s 시작 · {scene.voice.dur}s
            {scene.words ? ` · 단어 타이밍 ${scene.words.length}개 (카라오케 동기화)` : ''}
          </div>
        </>}
        <label>효과음 큐</label>
        <div style={{fontSize: 13, color: '#8b98a9'}}>
          {(scene.sfx ?? []).map((c) => `${c.at}s ${c.name}`).join(' · ') || '없음'}
          {' '}(재생하면 실제 소리로 확인)
        </div>
        <label>출처</label>
        <div style={{fontSize: 13, color: '#8b98a9'}}>{scene.source ?? '—'}</div>
      </aside>
    </div>
  );
};

createRoot(document.getElementById('root')!).render(<App />);
