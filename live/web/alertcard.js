// One alert on stream (Jack picked it on 29 Dec 2026: "B2", with a sky for each event and the sun breaking
// out of the card). The card is cut in two along the horizon of his own Starting soon artwork: the sun
// rises out of the cut, sinks as the alert's time runs out, and the halves close again.
// live/alerts.py says what's on it; elements.js puts it up; the movement is in elements.css.
//
//   AlertCard.html(alert, logo, compact)   drawn at 520 px wide; compact is for a long message
//   AlertCard.fit(root)                    long names and thank-yous: smaller until they fit on one line
const AlertCard = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  // sky from the top down, sun from the top down, mountains from the back
  const SKIES = {
    dusk: ["#0d1250", "#2c36b8", "#7f5cf0", "#ff5f6d", "#ff9a5a", "#ffd06a", "#4b3fc0", "#312a94", "#1a1560"],
    sunset: ["#1d1580", "#4a3df0", "#d23df0", "#ff5f6d", "#ffb347", "#ffe45c", "#7430d6", "#4a1fa8", "#251063"],
    golden: ["#5b1690", "#d93a86", "#ff9a4d", "#ffd873", "#ffeb9c", "#fff8dc", "#a32a8c", "#6d1b7c", "#380f5a"],
    moon: ["#060826", "#161c66", "#3a34a8", "#e4e3ff", "#b4baff", "#8492ff", "#2f2c8c", "#201d68", "#120f40"],
    blaze: ["#2b0a4e", "#a3123f", "#ff4a2e", "#ffc23d", "#ffd955", "#fff07a", "#7a1450", "#520d47", "#2c0a3c"],
    daybreak: ["#0a2260", "#1c6fbe", "#58cfd6", "#ffb347", "#ffd35c", "#fff09a", "#2358a8", "#1a3f88", "#101f5c"],
    aurora: ["#04122e", "#0b4a5c", "#27b38a", "#ffb347", "#ffd35c", "#fff09a", "#0f5a63", "#0c3f4d", "#08283a"],
  };
  // top piece's height, sun's radius and middle, the cut's width, how flat the mountains are
  const SIZES = {
    small: { top: 92, r: 84, x: 386, gap: 9, flat: .19 },
    usual: { top: 102, r: 98, x: 386, gap: 12, flat: .21 },
    big: { top: 128, r: 142, x: 346, gap: 17, flat: .28 },
    compact: { top: 82, r: 74, x: 386, gap: 12, flat: .21 },
  };
  const SIZE = { dusk: "small", golden: "big", blaze: "big" };
  const SLOPE = .068;                                          // the cut climbs 34 px over 500
  const BANDS = [[-1.02, .44], [-.536, .133], [-.35, .103], [-.187, .079], [-.055, .06]];   // the sun's stripes
  const PEAKS = [                                              // the artwork's left-hand mountains
    "-192,640 -96,501.5 -26.7,394.4 46.1,525.1 135.5,406.4 251.7,532.9 329,475.1 410,566.5 479.6,572 604.3,640",
    "-192,640 -76.8,533.3 -6.8,473.4 89.7,560.3 166.6,474.2 220.9,561.5 304,528.7 374.3,573.4 448.5,557.7 506.9,623 562.8,640",
    "-192,640 -63.4,573.3 19.9,529.2 64.8,585.8 124.8,549.3 171.7,596.7 232.6,566.7 294,604.9 339,568.9 398.9,603.9 472.6,607.4 516.3,631.4 583.6,640",
  ];
  const STARS = [[292, 22, 1.6], [330, 48, 1.2], [368, 18, 2], [412, 40, 1.4], [452, 24, 1.8], [478, 58, 1.3], [270, 60, 1.2]]
    .map(([x, y, r]) => `<circle cx="${x}" cy="${y}" r="${r}"/>`).join("");
  const FLOOR = Array.from({ length: 22 }, (_, i) => i - 14).map(x => `<path d="M${352 + x * 30} 0L${352 + x * 150} 260"/>`).join("")
    + [14, 34, 64, 108, 172, 256].map(y => `<path d="M0 ${y}H500"/>`).join("");

  function html(a, logo, compact = false) {
    const c = SKIES[a.sky] || SKIES.sunset, { top, r, x, gap, flat } = SIZES[compact ? "compact" : SIZE[a.sky] || "usual"];
    const stripes = BANDS.map(([y, h]) => `M${-r} ${y * r}h${2 * r}v${h * r}h${-2 * r}z`).join("");
    const id = `al-${SKIES[a.sky] ? a.sky : "sunset"}-${r}`;
    const lift = Math.max(0, Math.ceil(r - top + x * SLOPE) + 2);       // room for the sun above the card
    const stop = (at, colour) => `<stop offset="${at}" stop-color="${colour}"/>`;
    return `<div class="card${compact ? " compact" : ""}" style="--gap:${gap}px;--r:${r}px;padding-top:${lift}px">
      <div class="cutline" style="top:${lift + top - 1}px;height:${gap + 3}px"></div>
      <div class="sky" style="height:${top}px;background:${c[0]};clip-path:polygon(0 0,100% 0,100% ${top - 33}px,0 100%)">
        <svg width="520" height="${top}" aria-hidden="true"><defs><linearGradient id="${id}-sky" x2="0" y2="1">${stop(0, c[0]) + stop(.5, c[1]) + stop(1, c[2])}</linearGradient></defs>
          <rect width="520" height="${top}" fill="url(#${id}-sky)"/>
          <g class="night"><rect width="520" height="${top}" fill="#0d0a3a" opacity=".62"/><g fill="#fff">${STARS}</g></g>
          <g transform="translate(${x - 960 * .42} ${top - 640 * flat}) scale(.42 ${flat})">${PEAKS.map((p, i) => `<polygon points="${p}" fill="${c[6 + i]}"/>`).join("")}</g></svg></div>
      <div class="sunbox" style="top:${lift + top - r - 2}px;height:${r + 4}px">
        <svg class="sun" width="${2 * r}" height="${r + 4}" viewBox="${-r} ${-r} ${2 * r} ${r + 4}" style="left:${x - r}px" aria-hidden="true"><defs>
          <linearGradient id="${id}-sun" gradientUnits="userSpaceOnUse" x1="0" y1="${-r}" x2="0" y2="0">${stop(0, c[3]) + stop(.5, c[4]) + stop(1, c[5])}</linearGradient>
          <clipPath id="${id}-disc"><circle r="${r}"/></clipPath></defs><path d="${stripes}" clip-path="url(#${id}-disc)" fill="url(#${id}-sun)"/></svg></div>
      <div class="kind" style="top:${lift + 16}px">${logo ? `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${logo[2]}"/></svg>` : ""}<span>${esc(a.label)}</span></div>
      <div class="floor" style="margin-top:${gap - 34}px"><svg viewBox="0 0 500 260" preserveAspectRatio="none" aria-hidden="true">${FLOOR}</svg>
        <b class="who">${esc(a.name)}</b><p>${esc(a.line)}</p>${a.message ? `<q>${esc(a.message)}</q>` : ""}</div>
      <div class="flash" style="top:${lift + top - 18}px"></div></div>`;
  }

  function fit(root) {
    for (const [line, least] of [[root.querySelector(".who"), 24], [root.querySelector("p"), 27]]) {
      line.style.whiteSpace = "nowrap";
      let size = parseFloat(getComputedStyle(line).fontSize);
      while (line.scrollWidth > line.clientWidth && size > least) line.style.fontSize = `${size -= 1}px`;
      if (line.tagName === "P") line.style.whiteSpace = "";
    }
  }

  return { html, fit, SKIES };
})();
