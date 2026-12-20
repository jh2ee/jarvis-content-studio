#!/usr/bin/env python3
"""소재 원고(간단 JSON) -> 템플릿 시퀀스 적용 원고 스캐폴드 생성.
사용: python3 scripts/new_reel.py tool-failure my-topic.json examples/my.json
입력 형식: {account, theme?, scenes:[{caption, source, ...장면 필드}]} — 장면 수는 시퀀스와 같아야 함.
템플릿이 transition/sfx/dur 기본값을 채우고, 원고가 덮어쓸 수 있다."""
import json, sys
reg = json.load(open('templates/templates.json'))
seq_name, inp, out = sys.argv[1:4]
seq = reg['sequences'][seq_name]
m = json.load(open(inp))
assert len(m['scenes']) == len(seq), f"장면 {len(m['scenes'])} != 시퀀스 {len(seq)}"
for scene, tname in zip(m['scenes'], seq):
    t = reg['templates'][tname]
    scene.setdefault('type', t['scene'].split('|')[0])
    scene.setdefault('transition', t['transition'])
    scene.setdefault('dur', sum(t['dur'])/2)
    if 'sfx' not in scene:
        scene['sfx'] = [{'at': round(i*0.8,1), 'name': n.split('|')[0]} for i,n in enumerate(t['sfx'])]
    scene['template'] = tname
m.setdefault('caption_style','karaoke-pop'); m.setdefault('bpm',120)
m.setdefault('bgm','bgm/loop-120bpm.wav'); m['sequence']=seq_name
json.dump(m, open(out,'w'), ensure_ascii=False, indent=1)
print(f"{out} 생성 ({seq_name}: {' -> '.join(seq)})")
