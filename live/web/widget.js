// Draws the compact mode widget from the live state. Shared by /overlay and /preview.
const Widget = (() => {
  const LETTER = { win: "W", loss: "L", draw: "D" };
  let stampNext = null;

  function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

  function boxes(live) {
    const done = live.battles || [];
    const limit = live.battle_limit || 0;
    const total = limit || Math.max(done.length + (live.current ? 1 : 0), 1);
    const start = limit ? 0 : Math.max(0, total - 10);           // no limit: the last 10
    let html = "";
    for (let i = start; i < total; i++) {
      const b = done[i];
      if (b) {
        const cls = b.outcome || "unknown";
        html += `<div class="w-box ${cls}${stampNext === b.n ? " stamp" : ""}">${LETTER[b.outcome] || "?"}</div>`;
      } else if (live.current && i === done.length) {
        html += `<div class="w-box now">${i + 1}</div>`;
      } else {
        html += `<div class="w-box"></div>`;
      }
    }
    stampNext = null;
    return html;
  }

  function freeplay(live) {
    const s = live.summary || {};
    const limit = live.battle_limit;
    const n = live.phase === "finished" ? (live.battles || []).length : Math.max(live.battle_no, 1);
    const title = live.phase === "finished" ? "Final score"
      : `Battle ${n}${limit ? ` <small>/ ${limit}</small>` : ""}`;
    const line = s.battles ? `${s.wins} won · ${s.losses} lost` + (s.draws ? ` · ${s.draws} drawn` : "") : "";
    return `<div class="w-kicker">${esc(live.mode_name || "Free play")}</div>
      <div class="w-title">${title}</div>
      <div class="w-boxes">${boxes(live)}</div>
      ${line ? `<div class="w-line">${esc(line)}</div>` : ""}`;
  }

  const MODES = { freeplay };

  function render(el, live, hud) {
    const draw = MODES[live.mode] || freeplay;
    el.className = `widget hud-${hud === "flat" ? "flat" : "synthwave"}`;
    el.innerHTML = draw(live);
  }

  // Call before redrawing: a result that just arrived stamps in.
  function event(ev) {
    if (ev.type === "battle_result") stampNext = ev.n;
  }

  return { render, event };
})();
