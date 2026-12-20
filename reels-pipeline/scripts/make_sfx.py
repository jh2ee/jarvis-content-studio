#!/usr/bin/env python3
"""Synthesize license-free SFX + BGM loop (own synthesis, no samples).

CapCut-style cue library: pop, whoosh, ding, tick, boom, riser, click,
error buzz, cash register-ish cha-ching (synth arpeggio), shutter.
BGM: 8-bar minor arp loop at 120 BPM so cuts can snap to the beat grid.
"""
import numpy as np, wave, os

SR = 48000
OUT = os.path.join(os.path.dirname(__file__), "..", "public")
rng = np.random.default_rng(7)

def save(name, x, folder="sfx"):
    x = np.clip(x, -1, 1)
    stereo = np.stack([x, x], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    path = os.path.join(OUT, folder, name + ".wav")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(path, f"{len(x)/SR:.2f}s")

def t(dur): return np.arange(int(SR*dur))/SR
def env(x, a=0.005, d=None):
    n=len(x); e=np.ones(n)
    ai=int(SR*a); e[:ai]=np.linspace(0,1,ai)
    if d: 
        di=int(SR*d); e[-di:]*=np.linspace(1,0,di)
    return x*e
def tone(freq, dur, kind="sine"):
    tt=t(dur)
    if kind=="sine": x=np.sin(2*np.pi*freq*tt)
    elif kind=="square": x=np.sign(np.sin(2*np.pi*freq*tt))*0.6
    elif kind=="saw": x=2*((freq*tt)%1)-1
    return x
def sweep(f0,f1,dur):
    tt=t(dur); f=np.linspace(f0,f1,len(tt)); ph=np.cumsum(f)/SR
    return np.sin(2*np.pi*ph)
def noise(dur, lp=0.2):
    x=rng.standard_normal(int(SR*dur)); y=np.zeros_like(x); a=lp
    for i in range(1,len(x)): y[i]=y[i-1]+a*(x[i]-y[i-1])
    return y/ (np.max(np.abs(y))+1e-9)

# pop: caption word pop / sticker
save("pop", env(sweep(500,150,0.12),0.002,0.08)*0.9)
# whoosh: whip transition
w=noise(0.35,0.08); save("whoosh", w*np.sin(np.pi*np.arange(len(w))/len(w))**2*0.8)
# ding: correct / highlight
save("ding", env(tone(1568,0.5)+0.5*tone(2093,0.5),0.002,0.45)*0.5)
# tick: counter / typing
save("tick", env(noise(0.03,0.9),0.001,0.02)*0.7)
# boom: hook impact
save("boom", env(sweep(120,35,0.6)+0.4*noise(0.6,0.05),0.003,0.5)*0.95)
# riser: build-up to reveal
save("riser", env(sweep(300,1800,0.8),0.05,0.05)*0.35)
# click: UI tap
save("click", env(tone(2200,0.04),0.001,0.03)*0.6)
# error buzz
save("error", env(tone(160,0.35,"square"),0.005,0.05)*0.45)
# cha-ching: money reveal arpeggio
x=np.zeros(int(SR*0.7))
for i,f in enumerate([1319,1568,2093,2637]):
    s=int(SR*0.07*i); seg=env(tone(f,0.4),0.002,0.35)*0.45
    x[s:s+len(seg)]+=seg[:len(x)-s]
save("chaching", x)
# shutter
x=np.zeros(int(SR*0.2)); x[:int(SR*0.03)]=noise(0.03,0.9)*0.8
x[int(SR*0.08):int(SR*0.11)]=noise(0.03,0.9)*0.6
save("shutter", x)
# scratch / record stop for warning
save("scratch", env(sweep(900,200,0.3)*np.sign(np.sin(2*np.pi*30*t(0.3))),0.005,0.1)*0.5)

# BGM: 120 BPM, 16s loop, Am - F - C - G arp + kick/hat, sidechain-ready
bpm=120; beat=60/bpm; dur=16.0; n=int(SR*dur); bgm=np.zeros(n)
chords=[[220,261.6,329.6],[174.6,220,261.6],[261.6,329.6,392],[196,246.9,293.7]]
for bar in range(8):
    ch=chords[bar%4]
    for step in range(8):  # 8th notes
        f=ch[step%3]*(2 if step>=6 else 1)
        s=int(SR*(bar*4*beat+step*beat/2))
        seg=env(tone(f,0.22)+0.3*tone(f*2,0.22),0.005,0.18)*0.16
        bgm[s:s+len(seg)]+=seg[:n-s]
    for b in range(4):  # kick on beats
        s=int(SR*(bar*4*beat+b*beat))
        seg=env(sweep(130,45,0.18),0.002,0.14)*0.5
        bgm[s:s+len(seg)]+=seg[:n-s]
        s2=s+int(SR*beat/2)  # hat offbeat
        seg=env(noise(0.05,0.95),0.001,0.04)*0.12
        if s2<n: bgm[s2:s2+len(seg)]+=seg[:n-s2]
    # bass root
    s=int(SR*bar*4*beat); seg=env(tone(ch[0]/2,4*beat),0.01,0.2)*0.22
    bgm[s:s+len(seg)]+=seg[:n-s]
save("loop-120bpm", bgm*0.8, folder="bgm")
print("done")
