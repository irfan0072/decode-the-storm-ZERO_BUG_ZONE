"""Makes build/viewer.html: the official Viewer, unmodified in how it draws, but stepped by time instead of the clock."""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent
s = (R.parent / 'viewer/index.html').read_text(encoding='utf-8')
def swap(a, b):
    global s
    assert s.count(a) == 1, a
    s = s.replace(a, b)
s = s.replace('<head>', '<head><base href="../../viewer/">', 1)
i = s.index('state.lastFrameTime = performance.now();\n      state.rafId = requestAnimationFrame(tickLoop);\n    })();')
s = s[:i] + '''
      const draw0 = renderSlotCanvas; let quiet = false, rnd = mulberry32(5), now = 0, key = null, frameNo = 0;
      Math.random = () => rnd();
      window.requestAnimationFrame = () => 0;
      renderSlotCanvas = (c, slot) => { if (!quiet) draw0(c, slot); };
      state.videoMode = true;
      const FPS = 30;
      // clip: {map, keys: [[seconds, tick], ...], id, cy, zoom}. The map fills the space right of the text panel.
      const slope = (c, t) => { for (let i = 1; i < c.keys.length; i++) { const [t0, k0] = c.keys[i - 1], [t1, k1] = c.keys[i]; if (t < t1) return (k1 - k0) / (t1 - t0); } return 0; };
      const start = (c) => {
        loadReplayIntoSlot("A", window.parent.REPLAYS[c.map]);
        rnd = mulberry32(5); now = 0; frameNo = 0; state.animPhase = 0; state.lastFrameTime = 0;
        state.playing = false; state.selection = null; state.followMode = false;
        state.layers.labels = false; state.layers.sensors = !!c.sensors;
        setTick(c.keys[0][1]);
        state.playing = true; els.btnPlay.textContent = "Pause";
        if (c.id) state.selection = { slot: "A", kind: "drone", id: c.id };
        const cam = state.slots.A.camera, r = els.canvasA.getBoundingClientRect();
        cam.zoom = c.zoom || 1; cam.panX = 242;
        const scale = Math.min(r.width - 32, r.height - 28) / 1000 * cam.zoom;
        cam.panY = (500 - (c.cy || 500)) * scale;
        updateUI();
      };
      window.seek = (c, t) => {
        const want = Math.max(0, Math.round(t * FPS));
        if (key !== c.key || want < frameNo) { start(c); key = c.key; }
        while (frameNo < want) {
          state.speed = slope(c, frameNo / FPS) / TICKS_PER_SEC_1X;
          frameNo++; now += 1000 / FPS;
          quiet = frameNo < want; tickLoop(now);
        }
        quiet = false; updateUI(); renderSlotCanvas(els.canvasA, state.slots.A);
        return state.playHead;
      };
      window.viewerReady = true;
    })();''' + s[i + len('state.lastFrameTime = performance.now();\n      state.rafId = requestAnimationFrame(tickLoop);\n    })();'):]
(R / 'build/viewer.html').write_text(s, encoding='utf-8')
out = 'window.REPLAYS={};\n'
for f in sorted((R / 'replays').glob('*.json')):
    d = json.loads(f.read_text()); d['team_name'] = 'ZERO_BUG_ZONE'
    out += f'REPLAYS[{json.dumps(f.stem[4:6])}]={json.dumps(d, separators=(",", ":"))};\n'
(R / 'build/replays.js').write_text(out)
