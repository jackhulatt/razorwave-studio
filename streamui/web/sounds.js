// Chaos sound effects, synthesised with the Web Audio API (no audio files, nothing to license).
// Two themes: "synth" (soft analogue, matches the synthwave look) and "arcade" (8-bit slot machine).
// Used by the OBS HUD (live events) and the control page (test buttons).
//
//   ChaosSound.setTheme("synth" | "arcade" | "off"); ChaosSound.setVolume(0..1);
//   ChaosSound.play("tick" | "land" | "voteOpen" | "voteTick" | "effectEnd" | "kill" | "static", step?)

const ChaosSound = (() => {
  let ctx = null, master = null, theme = "synth", volume = 0.6;
  const PENTA = [440, 523.25, 587.33, 659.25, 783.99, 880, 1046.5, 1174.66];   // A minor pentatonic

  function audio() {
    if (!ctx) {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      master = ctx.createGain();
      master.gain.value = volume;
      const comp = ctx.createDynamicsCompressor();        // keeps stacked sounds from clipping on stream
      master.connect(comp).connect(ctx.destination);
    }
    if (ctx.state === "suspended" && !(window.OfflineAudioContext && ctx instanceof OfflineAudioContext)) {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  // one enveloped oscillator note
  function note(freq, start, dur, { type = "sine", gain = 0.3, attack = 0.005, endFreq = null, filter = null, dest = null } = {}) {
    const c = audio(), o = c.createOscillator(), g = c.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, start);
    if (endFreq) o.frequency.exponentialRampToValueAtTime(Math.max(20, endFreq), start + dur);
    g.gain.setValueAtTime(0.0001, start);
    g.gain.exponentialRampToValueAtTime(gain, start + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    let node = o.connect(g);
    if (filter) {
      const f = c.createBiquadFilter();
      f.type = filter.type || "lowpass";
      f.frequency.setValueAtTime(filter.from, start);
      if (filter.to) f.frequency.exponentialRampToValueAtTime(filter.to, start + dur);
      f.Q.value = filter.q || 1;
      node = node.connect(f);
    }
    node.connect(dest || master);
    o.start(start);
    o.stop(start + dur + 0.05);
  }

  // a feedback delay for the synth theme's echo
  function echo(time = 0.18, feedback = 0.3, wet = 0.35) {
    const c = audio(), d = c.createDelay(1), fb = c.createGain(), out = c.createGain(), input = c.createGain();
    d.delayTime.value = time; fb.gain.value = feedback; out.gain.value = wet;
    input.connect(master);
    input.connect(d); d.connect(fb).connect(d); d.connect(out).connect(master);
    return input;
  }

  function noise(start, dur, { gain = 0.2, band = 3000, crush = false } = {}) {
    const c = audio(), len = Math.floor(c.sampleRate * dur), buf = c.createBuffer(1, len, c.sampleRate);
    const data = buf.getChannelData(0);
    let held = 0;
    for (let i = 0; i < len; i++) {
      if (!crush || i % 6 === 0) held = Math.random() * 2 - 1;   // sample-and-hold = crunchy 8-bit noise
      data[i] = held;
    }
    const src = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
    src.buffer = buf; f.type = "bandpass"; f.frequency.value = band; f.Q.value = 0.7;
    g.gain.setValueAtTime(gain, start);
    g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    src.connect(f).connect(g).connect(master);
    src.start(start);
  }

  const THEMES = {
    synth: {
      tick: (t, step) => note(PENTA[step % PENTA.length] * 2, t, 0.06, { type: "triangle", gain: 0.12 }),
      land: (t) => {
        const fx = echo(0.22, 0.35, 0.3);
        [220, 277.18, 329.63, 440].forEach((f, i) =>
          note(f, t + i * 0.012, 1.4, { type: "sawtooth", gain: 0.09, attack: 0.02, filter: { from: 3200, to: 500, q: 2 }, dest: fx }));
        note(110, t, 1.0, { type: "sine", gain: 0.25 });
      },
      voteOpen: (t) => {
        const fx = echo(0.2, 0.3, 0.35);
        note(659.25, t, 0.35, { type: "triangle", gain: 0.2, dest: fx });
        note(880, t + 0.14, 0.5, { type: "triangle", gain: 0.2, dest: fx });
      },
      voteTick: (t) => note(1046.5, t, 0.08, { type: "sine", gain: 0.14 }),
      effectEnd: (t) => note(440, t, 0.55, { type: "sawtooth", gain: 0.12, endFreq: 90, filter: { from: 2400, to: 200, q: 3 } }),
      kill: (t) => {
        note(600, t, 0.9, { type: "sine", gain: 0.3, endFreq: 40 });
        note(300, t, 0.9, { type: "sawtooth", gain: 0.08, endFreq: 25, filter: { from: 1500, to: 100 } });
      },
      // the stream's alerts (live/web/elements.js), always in this theme
      follow: (t) => {
        const fx = echo(0.16, 0.2, 0.2);
        note(587.33, t, 0.22, { type: "triangle", gain: 0.16, dest: fx });
        note(880, t + 0.1, 0.4, { type: "triangle", gain: 0.16, dest: fx });
      },
      thanks: (t) => {
        const fx = echo(0.2, 0.3, 0.3);
        [440, 554.37, 659.25, 880].forEach((f, i) => note(f, t + i * 0.09, 0.6, { type: "triangle", gain: 0.18, dest: fx }));
      },
      big: (t) => {
        const fx = echo(0.22, 0.35, 0.3);
        [440, 554.37, 659.25, 880, 1108.73].forEach((f, i) => note(f, t + i * 0.09, 0.9, { type: "triangle", gain: 0.18, dest: fx }));
        [220, 329.63].forEach(f => note(f, t + 0.36, 1.3, { type: "sine", gain: 0.16, attack: 0.03, dest: fx }));
      },
      static: (t) => { noise(t, 0.45, { gain: 0.16, band: 3500 }); note(60, t, 0.45, { type: "sawtooth", gain: 0.05 }); },
    },
    arcade: {
      tick: (t) => note(1500, t, 0.03, { type: "square", gain: 0.152 }),
      land: (t) => {
        [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => note(f, t + i * 0.07, 0.09, { type: "square", gain: 0.19 }));
        [523.25, 659.25, 783.99].forEach(f => note(f * 2, t + 0.3, 0.5, { type: "square", gain: 0.114 }));
      },
      voteOpen: (t) => { note(987.77, t, 0.08, { type: "square", gain: 0.19 }); note(1318.51, t + 0.08, 0.3, { type: "square", gain: 0.19 }); },
      voteTick: (t) => note(660, t, 0.04, { type: "square", gain: 0.152 }),
      effectEnd: (t) => [783.99, 659.25, 523.25].forEach((f, i) => note(f, t + i * 0.08, 0.09, { type: "square", gain: 0.171 })),
      kill: (t) => { for (let i = 0; i < 10; i++) note(880 / Math.pow(1.26, i), t + i * 0.05, 0.06, { type: "square", gain: 0.171 }); },
      static: (t) => noise(t, 0.3, { gain: 0.266, band: 2500, crush: true }),
    },
  };

  return {
    // Render into a given (e.g. offline) context: fn(themes, out) schedules sounds by absolute time.
    renderInto(context, fn) {
      const saved = [ctx, master];
      ctx = context; master = context.createGain(); master.gain.value = 0.8; master.connect(context.destination);
      try { fn(THEMES); } finally { [ctx, master] = saved; }
    },
    setTheme(name) { theme = name; },
    setVolume(v) { volume = v; if (master) master.gain.value = v; },
    get theme() { return theme; },
    // browsers keep a page silent until it's been clicked: call this on a click, then ask `ready`
    unlock() { try { audio(); } catch (e) { /* no audio */ } },
    get ready() { return !!ctx && ctx.state === "running"; },
    // the stream's alerts: /el/alerts, or an open dashboard
    alert(kind) { this.play({ follow: "follow", gift: "big", raid: "big" }[kind] || "thanks"); },
    play(name, step = 0) {
      if (theme === "off" || volume <= 0 || !THEMES[theme] || !THEMES[theme][name]) return;
      try { const c = audio(); THEMES[theme][name](c.currentTime + 0.01, step); } catch (e) { /* no audio: stay silent */ }
    },
  };
})();
