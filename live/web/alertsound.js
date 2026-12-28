// The alerts' own sounds (Jack picked them on 29 Dec 2026): a blade as the card is cut, then a short synthwave
// phrase as the sun comes up. One phrase per sky. All made here with the Web Audio API: no samples, nothing
// to license.
//
//   AlertSound.hear(alert, sound, volume)  the alert's sound and its voice, for whichever page plays them
//   AlertSound.play(sky, age)            age: how long the alert has been up, so it lands with the cut
//   AlertSound.unlock()                  call on a click: browsers keep a page silent until then. Then ask `ready`
//   AlertSound.say(url, at, age, volume) a message read out (live/voice.py), `at` seconds into the alert
//   AlertSound.stop()                    fade out what's playing
//   AlertSound.render(c, out, sky, t)    into any audio context, to measure one: the card comes in at t
const AlertSound = (() => {
  const LEAD = .5;                                  // the card comes in this long after its alert starts, so whoever
                                                    // plays the sound is settled before the cut (elements.js)
  const CUT = .45, OPEN = .75;                      // from then: when it's sliced, and when it opens (elements.css)
  const hz = n => 440 * 2 ** ((n - 69) / 12);       // from a MIDI note number
  // how loud each one is, set from measurements so none jumps out
  const TRIM = { dusk: 0.60, sunset: 0.64, golden: 0.66, moon: 0.85, blaze: 0.88, daybreak: 0.60, aurora: 0.69 };
  let ctx = null, last = null, voice = null, made = null;

  function hiss(c, seconds) {
    const b = c.createBuffer(1, Math.ceil(c.sampleRate * seconds), c.sampleRate), d = b.getChannelData(0);
    let s = 1987;                                   // the same noise every time
    for (let i = 0; i < d.length; i++) { s = (s * 16807) % 2147483647; d[i] = s / 1073741823.5 - 1; }
    return b;
  }

  function hallway(c) {
    const ir = c.createBuffer(2, Math.ceil(c.sampleRate * 1.7), c.sampleRate);
    for (let ch = 0; ch < 2; ch++) {
      const d = ir.getChannelData(ch); let s = 77 + ch * 991, low = 0;
      for (let i = 0; i < d.length; i++) {
        s = (s * 16807) % 2147483647;
        const x = i / d.length; low += (s / 1073741823.5 - 1 - low) * (.55 - .42 * x);
        d[i] = low * (1 - x) ** 3.2;
      }
    }
    return ir;
  }

  // the noise and the hall are worked out once for each audio context
  const room = c => made?.c === c ? made : made = { c, noise: hiss(c, 1.2), hall: hallway(c) };

  // the desk: tape wobble on everything musical, a hall behind it and a dotted echo
  function desk(c, out, t, level) {
    const end = t + 6, sum = c.createGain(), comp = c.createDynamicsCompressor();
    sum.gain.value = level;
    comp.threshold.value = -16; comp.ratio.value = 3; comp.attack.value = .004; comp.release.value = .16;
    sum.connect(comp).connect(out);
    const music = c.createGain(), tape = c.createDelay(.05), lfo = c.createOscillator(), depth = c.createGain();
    tape.delayTime.value = .012; lfo.frequency.value = .9; depth.gain.value = .0011;
    lfo.connect(depth).connect(tape.delayTime); lfo.start(t); lfo.stop(end);
    music.connect(tape).connect(sum);
    const hall = c.createConvolver(), wet = c.createGain();
    hall.buffer = room(c).hall; wet.gain.value = .5; tape.connect(hall).connect(wet).connect(sum);
    const echo = c.createGain(), left = c.createDelay(1), right = c.createDelay(1), back = c.createGain(), ew = c.createGain();
    const pl = c.createStereoPanner(), pr = c.createStereoPanner();
    left.delayTime.value = right.delayTime.value = .24; back.gain.value = .32; ew.gain.value = .4; pl.pan.value = -.6; pr.pan.value = .6;
    echo.connect(left).connect(pl).connect(ew); left.connect(right).connect(pr).connect(ew); right.connect(back).connect(left);
    ew.connect(music);
    return { c, sum, music, echo, noise: room(c).noise };
  }

  const shape = (g, t, dur, peak, attack, hold = 0) => {
    g.gain.value = 0;                               // or its first sample is let through at full volume, as a click
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(peak, t + attack);
    if (hold) g.gain.setValueAtTime(peak, t + attack + hold);
    g.gain.exponentialRampToValueAtTime(.0004, t + Math.max(dur, attack + hold + .02)); g.gain.linearRampToValueAtTime(0, t + dur + .03);
  };

  // stacked, detuned saws through a closing filter: the synthwave chord
  function saws(k, notes, t, dur, { gain = .06, attack = .02, hold = 0, from = 3200, to = 500, q = 1.5, bend = 0 } = {}) {
    const f = k.c.createBiquadFilter(), g = k.c.createGain();
    f.type = "lowpass"; f.Q.value = q; f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + dur);
    shape(g, t, dur, gain, attack, hold); f.connect(g).connect(k.music);
    for (const n of notes) for (const [cents, side] of [[-11, -.7], [0, 0], [10, .7]]) {
      const o = k.c.createOscillator(), p = k.c.createStereoPanner();
      o.type = "sawtooth"; o.frequency.value = hz(n); p.pan.value = side;
      o.detune.setValueAtTime(cents + bend, t); if (bend) o.detune.linearRampToValueAtTime(cents, t + .22);      // the tape getting up to speed
      o.connect(p).connect(f); o.start(t); o.stop(t + dur + .06);
    }
  }

  // an FM pair: low index is an 80s electric piano, high ratio is a glass bell
  function fm(k, n, t, dur, { gain = .12, ratio = 1, index = 1.6, echo = .5, pan = 0, bend = 0 } = {}) {
    const o = k.c.createOscillator(), m = k.c.createOscillator(), mg = k.c.createGain(), g = k.c.createGain(), p = k.c.createStereoPanner(), e = k.c.createGain();
    const f = hz(n); o.frequency.value = f; m.frequency.value = f * ratio; p.pan.value = pan; e.gain.value = echo;
    if (bend) for (const x of [o, m]) { x.detune.setValueAtTime(bend, t); x.detune.linearRampToValueAtTime(0, t + .22); }
    mg.gain.setValueAtTime(f * index, t); mg.gain.exponentialRampToValueAtTime(f * index * .06, t + dur * .6);
    shape(g, t, dur, gain, .004);
    m.connect(mg).connect(o.frequency); o.connect(g).connect(p).connect(k.music); p.connect(e).connect(k.echo);
    for (const x of [o, m]) { x.start(t); x.stop(t + dur + .06); }
  }

  function pluck(k, n, t, { gain = .1, dur = .3, echo = .6, pan = 0, bright = 3800 } = {}) {
    const o = k.c.createOscillator(), f = k.c.createBiquadFilter(), g = k.c.createGain(), p = k.c.createStereoPanner(), e = k.c.createGain();
    o.type = "sawtooth"; o.frequency.value = hz(n); f.type = "lowpass"; f.Q.value = 5; p.pan.value = pan; e.gain.value = echo;
    f.frequency.setValueAtTime(bright, t); f.frequency.exponentialRampToValueAtTime(450, t + dur * .8);
    shape(g, t, dur, gain, .003); o.connect(f).connect(g).connect(p).connect(k.music); p.connect(e).connect(k.echo);
    o.start(t); o.stop(t + dur + .06);
  }

  function bass(k, n, t, dur, gain = .2, slide = 0) {
    const o = k.c.createOscillator(), h = k.c.createOscillator(), hg = k.c.createGain(), g = k.c.createGain();
    o.type = "sine"; h.type = "triangle"; hg.gain.value = .35; h.frequency.value = hz(n + 12); o.frequency.setValueAtTime(hz(n + slide), t);
    if (slide) o.frequency.exponentialRampToValueAtTime(hz(n), t + .16);
    shape(g, t, dur, gain * .62, .012, dur * .2); o.connect(g); h.connect(hg).connect(g); g.connect(k.sum);
    for (const x of [o, h]) { x.start(t); x.stop(t + dur + .06); }
  }

  // a singing lead that slides from note to note
  function lead(k, steps, t, dur, gain = .07) {
    const f = k.c.createBiquadFilter(), g = k.c.createGain(), e = k.c.createGain(), v = k.c.createOscillator(), vg = k.c.createGain();
    f.type = "lowpass"; f.frequency.value = 2900; f.Q.value = 2; e.gain.value = .5; v.frequency.value = 5.4;
    vg.gain.setValueAtTime(0, t); vg.gain.linearRampToValueAtTime(14, t + dur * .7);
    shape(g, t, dur, gain, .012, dur * .55); v.connect(vg); v.start(t); v.stop(t + dur + .06);
    for (const cents of [-6, 7]) {
      const o = k.c.createOscillator(); o.type = "sawtooth"; o.detune.value = cents; vg.connect(o.detune);
      steps.forEach(([at, n], i) => i ? o.frequency.setTargetAtTime(hz(n), t + at, .018) : o.frequency.setValueAtTime(hz(n), t));
      o.connect(f); o.start(t); o.stop(t + dur + .06);
    }
    f.connect(g).connect(k.music); g.connect(e).connect(k.echo);
  }

  function burst(k, t, dur, { type = "bandpass", from, to = from, q = .8, gain = .2, attack = .003, hold = 0, dest = k.sum, pan = null } = {}) {
    const s = k.c.createBufferSource(), f = k.c.createBiquadFilter(), g = k.c.createGain(), p = k.c.createStereoPanner();
    s.buffer = k.noise; f.type = type; f.Q.value = q; f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + dur);
    shape(g, t, dur, gain, attack, hold);
    if (pan) { p.pan.setValueAtTime(pan[0], t); p.pan.linearRampToValueAtTime(pan[1], t + dur); }
    s.connect(f).connect(g).connect(p).connect(dest); s.start(t); s.stop(t + dur + .06);
  }

  function drop(k, t, from, to, dur, gain) {
    const o = k.c.createOscillator(), g = k.c.createGain();
    o.frequency.setValueAtTime(from, t); o.frequency.exponentialRampToValueAtTime(to, t + dur * .7);
    shape(g, t, dur, gain, .003); o.connect(g).connect(k.sum); o.start(t); o.stop(t + dur + .06);
  }

  // the big 80s snare: a burst of room, then shut like a gate
  const snare = (k, t, gain = .2) => { drop(k, t, 230, 130, .16, gain * 1.1); burst(k, t, .25, { from: 2100, q: .5, gain, hold: .17 }); };
  const tom = (k, t, f, gain = .3) => { drop(k, t, f, f * .52, .3, gain); burst(k, t, .1, { from: f * 6, gain: gain * .25 }); };

  // the cut: a short swing, left to right with the white line, that ends on a ringing steel edge
  function blade(k, t) {
    burst(k, t - .02, .3, { from: 1500, to: 9200, q: 2.8, gain: .3, attack: .18, pan: [-.7, .5] });
    [[2637, .07, .75], [4186, .05, .6], [5920, .032, .45], [7902, .018, .35]].forEach(([f, gain, dur], i) => {
      const o = k.c.createOscillator(), g = k.c.createGain(), p = k.c.createStereoPanner();
      o.frequency.setValueAtTime(f * .975, t + .16); o.frequency.exponentialRampToValueAtTime(f, t + .24); p.pan.value = i % 2 ? .4 : -.2;
      shape(g, t + .16, dur, gain, .05); o.connect(g).connect(p).connect(k.music); o.start(t + .16); o.stop(t + .16 + dur + .06);
    });
    drop(k, t + .3, 150, 48, .22, .22);
  }

  // t is when the halves open. A major and its neighbours, so a run of alerts never clashes.
  const PHRASES = {
    dusk(k, t) {                                    // follow: two soft bell notes, over quickly
      fm(k, 76, t, .7, { gain: .15, ratio: 2, index: 1.1, pan: -.2 }); fm(k, 81, t + .13, .95, { gain: .15, ratio: 2, index: 1.1, pan: .2 });
      saws(k, [57, 64], t, .8, { gain: .025, attack: .08, from: 1100, to: 350 });
    },
    sunset(k, t) {                                  // sub: a warm electric piano chord, like tape getting up to speed
      bass(k, 45, t, 1.5, .24, -3);
      [61, 64, 68, 71].forEach((n, i) => fm(k, n, t + i * .025, 1.9, { gain: .1, index: 1.5, echo: .25, pan: -.45 + i * .3, bend: -170 }));
      saws(k, [57, 61, 64, 68], t, 1.7, { gain: .03, attack: .12, hold: .2, from: 1900, to: 420, bend: -170 });
      fm(k, 83, t + .48, .9, { gain: .07, ratio: 2, index: .9 });
    },
    golden(k, t) {                                  // gifts: an arpeggio climbing, one note for each thing handed out
      [57, 61, 64, 68, 69, 73, 76, 80, 81].forEach((n, i) => pluck(k, n + 12, t + i * .085, { gain: .075 + i * .004, dur: .34, pan: i % 2 ? .45 : -.45 }));
      bass(k, 45, t, .75, .22); bass(k, 50, t + .68, 1.2, .24);
      saws(k, [62, 66, 69, 73], t + .68, 1.5, { gain: .045, attack: .03, hold: .15, from: 3000, to: 500 });
    },
    moon(k, t) {                                    // bits and Super Chats: glass bells falling
      [88, 85, 83, 80, 76].forEach((n, i) => fm(k, n, t + i * .11, 1.1, { gain: .085, ratio: 3.5, index: .8, echo: .8, pan: .5 - i * .25 }));
      bass(k, 42, t, 1.3, .17); saws(k, [57, 61, 64, 68], t, 1.8, { gain: .026, attack: .2, hold: .2, from: 1300, to: 380 });
    },
    blaze(k, t) {                                   // raid: a tom fill, two stabs, then the big chord
      [210, 165, 120].forEach((f, i) => tom(k, t - .02 + i * .1, f));
      const a = t + .32;
      snare(k, a, .2); bass(k, 38, a, .32, .28); saws(k, [62, 66, 69, 74], a, .3, { gain: .075, attack: .008, hold: .14, from: 4200, to: 1400 });
      bass(k, 40, a + .34, .32, .28); saws(k, [64, 68, 71, 76], a + .34, .3, { gain: .075, attack: .008, hold: .14, from: 4200, to: 1400 });
      snare(k, a + .68, .25); bass(k, 33, a + .68, 1.7, .32); bass(k, 45, a + .68, 1.2, .14);
      saws(k, [57, 64, 69, 73, 76, 81], a + .68, 1.9, { gain: .062, attack: .01, hold: .5, from: 5200, to: 600 });
    },
    daybreak(k, t) {                                // prediction: a rising lead that lands on the chord
      lead(k, [[0, 76], [.13, 78], [.26, 81], [.42, 85]], t, 1.35, .085);
      snare(k, t + .42, .16); bass(k, 38, t, .4, .22); bass(k, 45, t + .42, 1.2, .26);
      saws(k, [62, 66, 69], t, .4, { gain: .04, hold: .2 }); saws(k, [61, 64, 69, 73], t + .42, 1.3, { gain: .05, hold: .2, from: 3600, to: 520 });
    },
    aurora(k, t) {                                  // Ko-fi: a slow glow with a few unhurried notes on top
      saws(k, [50, 57, 61, 66], t, 2.3, { gain: .055, attack: .32, hold: .4, from: 700, to: 1500, q: .8 });
      bass(k, 38, t, 1.8, .24, 5);
      [69, 73, 78, 76].forEach((n, i) => fm(k, n, t + .1 + i * .2, 1.3, { gain: .1, index: 1.3, echo: .6, pan: [-.3, .3, 0, -.15][i] }));
    },
  };

  function render(c, out, sky, t) {
    if (!PHRASES[sky]) sky = "sunset";
    blade(desk(c, out, t, sky === "dusk" ? .7 : 1), t + CUT);
    PHRASES[sky](desk(c, out, t, TRIM[sky]), t + OPEN + .05);
  }

  function stop() {
    for (const g of [last, voice]) if (g) {
      g.gain.cancelScheduledValues(ctx.currentTime);
      g.gain.setTargetAtTime(0, ctx.currentTime, .03);
      setTimeout(() => g.disconnect(), 400);
    }
    last = voice = null;
  }

  return {
    LEAD, render, stop, SKIES: Object.keys(PHRASES),
    unlock() {
      try {
        if (!ctx) { ctx = new (window.AudioContext || window.webkitAudioContext)(); room(ctx); }
        if (ctx.state === "suspended") ctx.resume().catch(() => {});
      } catch (e) { /* no audio */ }
    },
    get ready() { return !!ctx && ctx.state === "running"; },
    play(sky, age = 0) {
      try {
        this.unlock();
        stop();
        last = ctx.createGain();
        last.connect(ctx.destination);
        // too late for the cut: from the cut onwards, rather than half a sound
        render(ctx, last, sky, ctx.currentTime + Math.max(.08 - CUT, Math.min(LEAD, LEAD - age)));
      } catch (e) { /* no audio: stay silent */ }
    },
    async say(url, at = 0, age = 0, volume = 100) {
      try {
        this.unlock();
        const due = ctx.currentTime + at - age, g = voice = ctx.createGain();
        g.gain.value = volume / 100;
        g.connect(ctx.destination);
        const got = await fetch(url);
        if (!got.ok) return;
        const sound = await ctx.decodeAudioData(await got.arrayBuffer());
        if (voice !== g) return;                    // skipped while it loaded
        const s = ctx.createBufferSource(), begin = Math.max(due, ctx.currentTime + .02);
        s.buffer = sound; s.connect(g); s.start(begin);
        if (last) last.gain.setTargetAtTime(.35, Math.max(ctx.currentTime, begin - .15), .1);   // the music makes room
      } catch (e) { /* no voice: the card still shows it */ }
    },
    hear(alert, sound, volume) {
      const age = Date.now() / 1000 - alert.at;
      if (sound) this.play(alert.sky, age); else stop();
      if (alert.voice) this.say(`/live/voice/${Number(alert.id)}.wav`, alert.voice.at, age, volume);
    },
  };
})();
