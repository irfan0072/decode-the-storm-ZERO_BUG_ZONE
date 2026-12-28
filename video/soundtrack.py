"""Quiet original music bed, made in code (no samples, no licence), mixed under the voice.  python3 soundtrack.py -> audio/mix.wav"""
import json, pathlib, subprocess, wave
import numpy as np
R = pathlib.Path(__file__).resolve().parent; T = json.loads((R/'build/timing.js').read_text()[len('const TIMING='):])
SR, LEN = 48000, T['duration']; N = int(SR*LEN); music = np.zeros((N, 2)); fx = np.zeros((N, 2)); rng = np.random.default_rng(7)
hz = lambda m: 440*2**((m-69)/12); tt = lambda d: np.arange(int(SR*d))/SR
def add(bus, at, x, g, pan=0.):
    i = int(at*SR); x = x[:max(0, N-i)]
    if i >= 0 and len(x): bus[i:i+len(x), 0] += x*g*(1-pan)**.5; bus[i:i+len(x), 1] += x*g*(1+pan)**.5
def pad(m, d): t = tt(d); return sum(np.sin(2*np.pi*hz(m)*k*t*(1+e))/k**2 for k in (1, 2, 3) for e in (-.002, .002))*np.minimum(1, t/.8)*np.minimum(1, (d-t)/.9)
def pluck(m): t = tt(.9); return np.sin(2*np.pi*hz(m)*t)*np.exp(-5*t)*np.minimum(1, t/.004)
def whoosh():
    t = tt(.7); n = len(t); f = np.fft.rfft(rng.normal(size=n)); q = np.maximum(np.fft.rfftfreq(n, 1/SR), 1); f *= np.exp(-(np.log2(q/900)/1.6)**2); x = np.fft.irfft(f, n); return x/abs(x).max()*np.sin(np.pi*t/.7)**3
CH = [(57, 60, 64), (53, 57, 60), (48, 55, 64), (55, 59, 62)]
for b in range(int(LEN/4)+1):
    c = CH[b % 4]
    for i, m in enumerate(c): add(music, b*4., pad(m, 5.), .05, (i-1)*.4)
    add(music, b*4., pad(c[0]-12, 5.), .07)
    for s in range(8): add(music, b*4+s*.5, pluck(c[[0, 1, 2, 1, 2, 1, 0, 1][s]]+12), .045, .4 if s % 2 else -.4)
seen = set()
for l in T['lines']:
    if l['scene'] not in seen:
        if seen: add(fx, l['start']-.45, whoosh(), .10)
        seen.add(l['scene'])
t = np.arange(N)/SR; music *= (np.minimum(1, t/1.)*np.clip((LEN-t)/2.5, 0, 1))[:, None]
def save(p, x):
    with wave.open(str(p), 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1)*32767).astype('<i2').tobytes())
save(R/'build/bed.wav', music*.55+fx)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(R/'audio/voice.opus'), '-i', str(R/'build/bed.wav'), '-filter_complex',
 '[0:a]highpass=f=75,afftdn=nr=8:nf=-45,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=160,loudnorm=I=-16:TP=-2:LRA=9,aresample=48000,apad,asplit[v][k];'
 '[1:a]loudnorm=I=-31:TP=-9,aresample=48000[m];[m][k]sidechaincompress=threshold=0.04:ratio=4:attack=40:release=500[d];[v]aformat=channel_layouts=stereo[vs];[vs][d]amix=inputs=2:normalize=0,alimiter=limit=0.85',
 '-t', str(LEN), '-ar', '48000', str(R/'audio/mix.wav')], check=True)
