// Nightfall's cards (docs/build/16-overlay-look.md): the sky for the time of the stream, with a sea under the ships or ground under the
// tanks, and text lined up by its letters. The other looks don't use any of this: everything here gives ""
// or does nothing for them. Colours are in look.css. Only a new ship or tank moves, once.
//
// Scene.back(live, size)    the drawing behind a card. size: "card", "grind" (room for the XP bar), "strip" (no picture)
// Scene.pic(live, src)      the ship's or tank's place on it, or null in the other looks
// Scene.place(el)           stand the picture on it, as soon as the card is made: it may still be loading, or hidden in OBS
// Scene.glide(el, old)      the card in el has a new ship or tank: slide it in, once the old card has faded
// Scene.ready(live, src)    fetch a picture for a card that's still to come. False in the other looks
// Scene.ink(el)             line up a card's text, once it fits. Scene.align(el, left, right) does it for any text
const Scene = (() => {
  const W = 568;
  // horizon and where the sea or ground has faded into the panel, in the card's own pixels.
  // w, h: the most room for the picture. base: the ship's keel or the tank's tracks. x: its middle
  const SIZES = {
    card: { horizon: 300, end: 384, hills: [250, .62, .27], stars: true,
      sea: { w: 416, h: 204, base: 370, x: 284 }, ground: { w: 380, h: 190, base: 364, x: 326 } },
    grind: { horizon: 252, end: 322, hills: [250, .62, .27], stars: true,
      ground: { w: 300, h: 150, base: 306, x: 402 } },
    strip: { horizon: 78, end: 108, hills: [300, .42, .085] },
  };
  // with a badge at its left: the longest gun and the tallest mast stay clear
  const BADGED = { sea: { w: 336, h: 190, base: 370, x: 368 }, ground: { w: 336, h: 190, base: 364, x: 368 } };
  const WET = .15;                       // how much of a ship's height is under water, from its keel
  const HILLS = [
    "-192,640 -96,501.5 -26.7,394.4 46.1,525.1 135.5,406.4 251.7,532.9 329,475.1 410,566.5 479.6,572 604.3,640",
    "-192,640 -76.8,533.3 -6.8,473.4 89.7,560.3 166.6,474.2 220.9,561.5 304,528.7 374.3,573.4 448.5,557.7 506.9,623 562.8,640",
    "-192,640 -63.4,573.3 19.9,529.2 64.8,585.8 124.8,549.3 171.7,596.7 232.6,566.7 294,604.9 339,568.9 398.9,603.9 472.6,607.4 516.3,631.4 583.6,640"];
  // only at the sides and below the second line of text, never beside a name
  const STARS = [[38, 186, 1.5], [474, 178, 1.4], [530, 206, 1.6], [92, 216, 1.1], [58, 250, 1.2], [500, 240, 1.1], [432, 214, 1.1],
    [24, 226, 1.1], [548, 236, 1.2], [456, 246, 1], [118, 248, 1], [74, 196, .9], [514, 186, 1], [30, 268, 1], [546, 262, 1], [404, 238, .9]];
  // how many of them are out and how bright, and how the ripples catch the light. None in the day
  const NIGHTS = { sunset: { stars: 4, bright: .4 }, dusk: { stars: 7, bright: .5 }, night: { stars: 16, bright: .7, glint: 1.25 },
    "first-light": { stars: 3, bright: .35 } };
  // still ripples, small far away and longer close by: how far down the sea, thickness, opacity, [x, length]...
  const RIPPLES = [
    [.06, 1.2, .55, [10, 31], [153, 20], [227, 24], [333, 30], [386, 16], [537, 23]],
    [.17, 1.6, .5, [69, 24], [154, 44], [248, 50], [423, 25], [457, 39]],
    [.31, 2, .42, [85, 49], [133, 50], [230, 42], [381, 53], [476, 43]],
    [.45, 2.6, .34, [25, 72], [175, 48], [379, 77], [499, 57]],
    [.6, 3, .2, [150, 125], [208, 87], [488, 114]]];
  const STONES = [[.07, .5, 7], [.12, .56, 4], [.93, .46, 6], [.88, .72, 8], [.35, .8, 5]];

  const on = live => StreamLook.nightfall(live);
  const kind = live => live.title === "wot" ? "ground" : "sea";
  const stop = (at, colour) => `<stop offset="${at}" style="stop-color:var(${colour})"/>`;
  const down = (id, stops) => `<linearGradient id="${id}" x2="0" y2="1">${stops}</linearGradient>`;
  const fill = colour => `style="fill:var(${colour})"`;

  function surface(under, horizon, end, glint) {
    const y = f => (horizon + (end - horizon) * f).toFixed(1);
    if (under === "sea") {
      return RIPPLES.map(([f, thick, opacity, ...at]) => at.map(([x, long]) =>
        `<rect x="${x}" y="${y(f)}" width="${long}" height="${thick}" ${fill("--ripple")} opacity="${n(opacity * glint)}"/>`).join("")).join("");
    }
    const line = points => points.map(([x, f]) => `${W * x},${y(f)}`).join(" ");
    return `<polygon points="${line([[0, .2], [.22, .1], [.5, .22], [.78, .08], [1, .17], [1, .42], [.6, .34], [.3, .44], [0, .36]])}" ${fill("--fold-1")} opacity=".55"/>` +
      `<polygon points="${line([[0, .62], [.18, .5], [.42, .6], [.7, .48], [1, .6], [1, .8], [.55, .74], [0, .84]])}" ${fill("--fold-2")} opacity=".7"/>` +
      STONES.map(([x, f, s]) => { const a = W * x, b = Number(y(f));
        return `<polygon points="${a - s * 1.6},${b} ${a - s * .4},${b - s} ${a + s},${b - s * .7} ${a + s * 1.8},${b}" ${fill("--stone")}/>`; }).join("") +
      `<rect y="${y(.45)}" width="${W}" height="${(end - horizon) * .55 + 1}" fill="url(#scene-fade)"/>`;
  }

  function back(live, size) {
    if (!on(live)) return "";
    const { horizon, end, hills: [x, wide, tall], stars } = SIZES[size], under = kind(live);
    const { stars: many = 0, bright, glint = 1 } = NIGHTS[StreamLook.sky(live)] || {};
    return `<svg class="scene" data-kind="${under}" data-size="${size}" viewBox="0 0 ${W} ${end}" preserveAspectRatio="none"
      style="height:calc(var(--u) * ${end})" aria-hidden="true"><defs>
      ${down("scene-sky", stop(0, "--sky-1") + stop(.5, "--sky-2") + stop(.86, "--sky-3") + stop(1, "--sky-4"))}
      ${down("scene-under", stop(0, `--${under}-1`) + stop(.5, `--${under}-2`) + stop(1, "--white"))}
      <linearGradient id="scene-fade" x2="0" y2="1"><stop style="stop-color:var(--white);stop-opacity:0"/>${stop(1, "--white")}</linearGradient>
      <clipPath id="scene-above"><rect width="${W}" height="${horizon}"/></clipPath></defs>
      <rect width="${W}" height="${horizon}" fill="url(#scene-sky)"/>
      ${stars && many ? `<g fill="#fff" opacity="${bright}">${STARS.slice(0, many).filter(s => s[1] < horizon - 20).map(([cx, cy, r]) => `<circle cx="${cx}" cy="${cy}" r="${r}"/>`).join("")}</g>` : ""}
      <g clip-path="url(#scene-above)"><g transform="translate(${x} ${horizon - 640 * tall}) scale(${wide} ${tall})">${
        HILLS.map((points, i) => `<polygon points="${points}" ${fill(`--hill-${i + 1}`)}/>`).join("")}</g></g>
      <rect y="${horizon}" width="${W}" height="${end - horizon}" fill="url(#scene-under)"/>${surface(under, horizon, end, glint)}</svg>`;
  }

  const attr = s => String(s).replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);
  const pic = (live, src) => on(live) ? `<div class="pic"${src ? ` data-src="${attr(src)}"` : ""}></div>` : null;

  // ---- where the ship or tank is inside its picture: they have empty room round them, and tanks a shadow ----
  const known = new Map();               // address → a promise of its measurements, or of null (no picture)
  const KEEP = 24;
  function load(src) {
    return new Promise((done, fail) => {
      const img = new Image();
      img.onload = () => done(img);
      img.onerror = fail;
      img.src = src;
    });
  }
  function measure(img) {
    const w = img.naturalWidth, h = img.naturalHeight, canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const draw = canvas.getContext("2d", { willReadFrequently: true });
    draw.drawImage(img, 0, 0);
    const a = draw.getImageData(0, 0, w, h).data;
    let left = w, right = 0, top = h, bottom = 0;
    const solid = new Uint32Array(h);
    for (let y = 0, i = 3; y < h; y++) {
      for (let x = 0; x < w; x++, i += 4) {
        if (a[i] <= 60) continue;
        if (x < left) left = x;
        if (x >= right) right = x + 1;
        if (y < top) top = y;
        bottom = y + 1;
        if (a[i] > 245) solid[y]++;
      }
    }
    if (right <= left) throw new Error("empty picture");
    let feet = h;                        // the lowest row with solid tank in it: its shadow is see-through
    while (feet > top + 1 && solid[feet - 1] <= (right - left) * .02) feet--;
    return { w, h, left, right, top, bottom, feet: feet > top + 1 ? feet : bottom };
  }
  // couldn't be measured: where they usually are, from 150 ships and 80 tanks
  function guess({ naturalWidth: w, naturalHeight: h }, under) {
    const [side, top, bottom] = under === "sea" ? [.12, .18, .93] : [.03, .1, .87];
    return { w, h, left: w * side, right: w * (1 - side), top: h * top, bottom: h * bottom, feet: h * bottom };
  }
  // downloaded once: the same copy is measured, then drawn as the ship and its reflection
  async function look(src, under) {
    try {
      const got = await fetch(src);
      if (!got.ok) return null;
      const url = URL.createObjectURL(await got.blob()), img = await load(url);
      try { return { ...measure(img), url }; } catch { return { ...guess(img, under), url }; }
    } catch {                            // a site that only lets pictures be shown, not read
      return load(src).then(img => ({ ...guess(img, under), url: src }), () => null);
    }
  }
  function measured(src, under) {
    if (!known.has(src)) {
      const [oldest] = known.keys();
      if (known.size >= KEEP) {
        known.get(oldest).then(box => box && URL.revokeObjectURL(box.url));
        known.delete(oldest);
      }
      known.set(src, look(src, under).then(box => { if (!box) known.delete(src); return box; }));
    }
    return known.get(src);
  }

  const n = v => Number(v.toFixed(2));
  function stand(box, under, room, end) {
    const wide = box.right - box.left, tall = box.bottom - box.top;
    const k = Math.min(room.w / wide, room.h / tall), half = wide * k / 2;
    const image = (y, more = "") => `<image href="${attr(box.url)}" x="${n(room.x - half - box.left * k)}" y="${n(y)}" width="${n(box.w * k)}" height="${n(box.h * k)}"${more}/>`;
    if (under === "ground") {
      const cut = room.base + 12;        // the end of the picture's own shadow goes: ours is under the tank
      return `<defs><radialGradient id="scene-shadow"><stop offset=".35" stop-color="#090516" stop-opacity=".75"/><stop offset="1" stop-color="#090516" stop-opacity="0"/></radialGradient>
        <clipPath id="scene-cut"><rect width="${W}" height="${cut}"/></clipPath></defs>
        <ellipse cx="${room.x}" cy="${room.base - 9}" rx="${n(half * 1.12)}" ry="${n(Math.max(12, half * .11))}" fill="url(#scene-shadow)"/>
        <g clip-path="url(#scene-cut)">${image(room.base - box.feet * k)}</g>`;
    }
    const line = Math.round(room.base - tall * k * WET), y = room.base - box.bottom * k, x = room.x - half, long = half * 2;
    const deep = Math.min(end - line, 44);
    return `<defs><clipPath id="scene-cut"><rect width="${W}" height="${line}"/></clipPath>
      <linearGradient id="scene-wet" x2="0" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
      <mask id="scene-mirror" maskUnits="userSpaceOnUse" x="0" y="${line}" width="${W}" height="${deep}"><rect y="${line}" width="${W}" height="${deep}" fill="url(#scene-wet)"/></mask></defs>
      <g clip-path="url(#scene-cut)">${image(y)}</g>
      <g mask="url(#scene-mirror)" opacity=".2">${image(y, ` transform="matrix(1 0 0 -1 0 ${line * 2})"`)}</g>
      <g ${fill("--foam")}><path d="M${n(x + long * .03)} ${line}h${n(long * .9)}l-14 2.5h${n(-long * .84)}z" opacity=".6"/>
        <rect x="${n(x - 10)}" y="${line + 6}" width="${n(long * .3)}" height="2" opacity=".35"/>
        <rect x="${n(x + long * .5)}" y="${line + 8}" width="${n(long * .46)}" height="2.4" opacity=".35"/></g>`;
  }
  async function place(el) {
    const spot = el.querySelector(".pic[data-src]"), scene = el.querySelector(".scene");
    if (!spot || !scene || spot.firstChild) return;
    const { kind: under, size } = scene.dataset, { end } = SIZES[size], src = spot.dataset.src;
    const room = size === "card" && spot.closest(".graded") ? BADGED[under] : SIZES[size][under];
    const box = await measured(src, under);
    if (!box || !spot.isConnected || spot.firstChild) return;            // no picture: the empty scene still shows
    spot.innerHTML = `<svg viewBox="0 0 ${W} ${end}" style="visibility:hidden" aria-hidden="true">${stand(box, under, room, end)}</svg>`;
    // all at once: never a waterline waiting for its ship. (Not decode(): that waits while OBS has the scene hidden)
    await Promise.all([...spot.querySelectorAll("image")].map(i => new Promise(done => { i.onload = i.onerror = done; })));
    if (spot.firstChild) spot.firstChild.style.visibility = "";
  }

  // ---- a new ship or tank: the old card fades over the new one's still sky, then the picture slides in and the words
  // fade in (look.css). OBS may have the scene hidden: then it waits, and lets OBS's own fade between scenes go first ----
  const FADED = 200, SCENE_FADE = 300, SETTLED = 3000;
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  function glide(el, old) {
    const card = el.firstElementChild;
    const go = () => {
      card.classList.replace("waiting", "arrived");
      setTimeout(() => card.classList.remove("arrived"), SETTLED);            // or it would slide in again after a battle
    };
    if (!card.querySelector(".scene") || still()) return;
    card.classList.add("waiting");
    if (old && !document.hidden) {
      for (const node of old.querySelectorAll("[id], [fill], [clip-path], [mask]")) {      // both cards' drawings use the same ids
        for (const { name, value } of [...node.attributes]) {
          if (/^(id|fill|clip-path|mask)$/.test(name)) node.setAttribute(name, value.replace(/\bscene-/, "old-"));
        }
      }
      old.classList.remove("waiting", "arrived");
      old.classList.add("leaving");
      el.append(old);
      setTimeout(() => old.remove(), FADED);
    }
    if (!document.hidden) go();
    else requestAnimationFrame(() => setTimeout(go, SCENE_FADE));             // a hidden page draws no frames
  }

  // ---- letters carry their own space, so "Last battle" would start 3 px further in than "Victorious" ----
  const LEFT = ".top > .flat-kicker, .nm, .sub:not(.two), .sub.two > :first-child, .prog .l2 > b, .g .l1 > b, .g .l2 > span:first-child";
  const RIGHT = ".top > .tier, .sub.two > :last-child:not(:first-child), .prog .l2 > span, .g .l1 > span, .g .l2 > span:last-child:not(:first-child)";
  let pen = null;
  const ink = el => { if (el.querySelector(".scene")) align(el, LEFT, RIGHT); };
  function align(el, left, right) {
    pen ||= document.createElement("canvas").getContext("2d");
    const each = (which, shift) => el.querySelectorAll(which).forEach(node => {
      const text = node.textContent.trim();
      if (!text) return;
      const style = getComputedStyle(node);
      pen.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      shift(node, [...text], parseFloat(style.letterSpacing) || 0);
    });
    each(left, (node, letters) => { node.style.marginLeft = `${pen.measureText(letters[0]).actualBoundingBoxLeft.toFixed(2)}px`; });
    each(right, (node, letters, spacing) => {
      const last = pen.measureText(letters[letters.length - 1]);
      node.style.marginRight = `${(last.actualBoundingBoxRight - last.width - spacing).toFixed(2)}px`;
    });
  }

  const ready = (live, src) => on(live) && Boolean(measured(src, kind(live)));

  return { on, back, pic, place, glide, ready, ink, align };
})();
