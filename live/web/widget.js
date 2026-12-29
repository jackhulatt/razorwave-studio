// Draws the compact mode widget from the live state. Shared by /overlay, /preview and the Dashboard's sample.
// Nightfall lays a battle out its own way (docs/build/16-overlay-look.md#battle-widget): night() and fitNight().
const Widget = (() => {
  const LETTER = { win: "W", loss: "L", draw: "D" };
  const CLASS = { DD: "destroyer", CA: "cruiser", CL: "cruiser", BB: "battleship", CV: "carrier", SS: "submarine",
    LT: "light tank", MT: "medium tank", HT: "heavy tank", TD: "tank destroyer", SPG: "SPG" };
  const MAX_BOXES = 8;                                   // what fits beside "Tonight" at 430 px
  let stampNext = null;

  function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

  function boxes(live) {
    const done = live.battles || [];
    const limit = live.battle_limit || 0;
    const total = limit || Math.max(done.length + (live.current ? 1 : 0), 1);
    const start = Math.max(0, total - MAX_BOXES);               // the latest ones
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

  // XP towards the next tank, or "" when there's no grind to show: a premium, one that's done, or XP not known yet
  function grind(live) {
    const g = live.title === "wot" && live.grinds?.now;
    if (!g || !g.known || !g.need || !g.next || g.researched) return "";
    if (g.ready) return `<div class="w-context" data-short="Ready: ${esc(g.next)}">${esc(g.next)} ready to research</div>`;
    const part = Math.max(0, Math.min(1, g.xp / g.need));
    return `<div class="w-context w-grind"><span>to ${esc(g.next)}</span><span class="w-track"><i style="width:${(100 * part).toFixed(1)}%"></i></span><b>${Math.min(99, Math.floor(100 * part))}%</b></div>`;
  }

  function footer(live, options) {
    const choice = options.footer || "auto";
    if (choice === "hidden") return "";
    if (choice === "results") {
      const s = live.summary || {};
      const score = s.battles ? `${s.wins}–${s.losses}${s.draws ? `–${s.draws}` : ""}` : "";
      return `<div class="w-foot"><span class="w-label">Tonight</span><div class="w-boxes">${boxes(live)}</div>
        ${score ? `<b class="w-score">${score}</b>` : ""}</div>`;
    }
    const xp = choice === "grind" ? grind(live) : "";
    if (xp) return xp;
    const topic = live.settings?.topic;
    const ship = live.current.ship || {};
    const text = {
      topic: topic?.mode === "text" ? topic.text : "",
      objective: live.current.objective || ship.objective,
      selection: live.ships?.rule === "pick" ? "My pick" : ship.selection,
      custom: options.text,
    };
    text.grind = text.topic;
    const line = choice === "auto" ? live.mode_state?.widget_summary || text.topic : text[choice];
    return line ? `<div class="w-context">${esc(line)}</div>` : "";
  }

  function inBattle(live, dark) {
    const c = live.current, sh = c.ship || {}, opts = live.settings?.battle_widget || {};
    const limit = live.battle_limit;
    const mode = live.mode !== "freeplay" ? live.mode_name : "";
    const counter = opts.number === false ? "" : `Battle ${c.no || c.n}${limit ? ` of ${limit}` : ""}`;
    const map = opts.map === false ? "" : c.map;
    const details = [opts.type !== false && c.battle_type, map].filter(Boolean).join(" · ");
    const kicker = [mode, counter, details].filter(Boolean).join(" · ");
    const tier = opts.tier !== false && sh.tier_roman ? `Tier ${sh.tier_roman}` : "";
    const kind = opts.class !== false && CLASS[sh.class_short];
    const sub = [[tier, kind].filter(Boolean).join(" "), opts.nation !== false && sh.nation_label].filter(Boolean).join(" · ");
    if (dark) return night(live, { mode, counter, details, map, tier, kind, sub, name: sh.name || "In battle", foot: footer(live, opts) });
    const heading = kicker ? `<div class="w-kicker" data-short="${esc(details)}" data-map="${esc(map)}">${esc(kicker)}</div>` : "";
    return `${heading}
      <div class="w-ship">${esc(sh.name || "In battle")}</div>
      ${sub ? `<div class="w-sub">${esc(sub)}</div>` : ""}
      ${footer(live, opts)}`;
  }

  // the ship or tank above a shallow slash, the topic or grind below it. With no bottom section the slash goes too
  function night(live, w) {
    const left = [w.mode, w.details].filter(Boolean).join(" · ");
    return `<div class="w-up">
        ${left || w.counter ? `<div class="w-top"><span class="w-kicker" data-less="${esc([w.details, w.map].join("|"))}">${esc(left)}</span><span class="w-no">${esc(w.counter)}</span></div>` : ""}
        <div class="w-ship">${esc(w.name)}</div>
        ${w.sub ? `<div class="w-sub" data-less="${esc([w.tier, w.kind].filter(Boolean).join(" "))}">${esc(w.sub)}</div>` : ""}
      </div>${w.foot ? `<i class="w-slash"></i><div class="w-down">${w.foot}</div>` : ""}`;
  }

  function fitNight(el) {
    const wide = node => node.scrollWidth > node.clientWidth;
    const smaller = (node, least) => {
      let px = parseFloat(getComputedStyle(node).fontSize);
      while (px > least && wide(node)) node.style.fontSize = (px -= .5) + "px";
    };
    const line = el.querySelector(".w-context");
    if (line && line.classList.contains("w-grind")) smaller(line, 10);
    else if (line) {                                     // big if it's short, one line if it can be, or else two
      smaller(line, 19.5);
      if (wide(line) && line.dataset.short) {
        line.textContent = line.dataset.short;
        line.style.fontSize = "";
        smaller(line, 19.5);
      }
      if (wide(line)) {
        el.classList.add("w-two");
        let px = 17.5;
        do { line.style.fontSize = px + "px"; px -= .5; } while (px >= 9 && line.offsetHeight > 2.4 * (px + .5));
      }
    }
    for (const node of el.querySelectorAll(".w-kicker, .w-ship, .w-sub")) {
      for (const less of (node.dataset.less || "").split("|")) if (less && wide(node)) node.textContent = less;
      smaller(node, 10);
    }
    Scene.align(el, ".w-kicker, .w-ship, .w-sub, .w-context:not(.w-grind), .w-grind > :first-child", ".w-no, .w-grind > b");
  }

  function freeplay(live, dark) {
    if (live.current && live.phase === "battle") return inBattle(live, dark);
    const s = live.summary || {};
    const limit = live.battle_limit;
    const n = live.phase === "finished" ? (live.battles || []).length : Math.max(live.battle_no, 1);
    const title = live.phase === "finished" ? "Final score"
      : `Battle ${n}${limit ? ` <small>/ ${limit}</small>` : ""}`;
    const line = s.battles ? `${s.wins} won · ${s.losses} lost` + (s.draws ? ` · ${s.draws} drawn` : "") : "";
    const heading = live.mode && live.mode !== "freeplay" && live.mode_name
      ? `<div class="w-kicker">${esc(live.mode_name)}</div>` : "";
    return `${heading}
      <div class="w-title">${title}</div>
      <div class="w-boxes">${boxes(live)}</div>
      ${line ? `<div class="w-line">${esc(line)}</div>` : ""}`;
  }

  const MODES = { freeplay };

  function render(el, live, hud) {
    const draw = MODES[live.mode] || freeplay;
    const battle = live.current && live.phase === "battle";
    const dark = battle && hud === "flat" && StreamLook.nightfall(live);
    el.className = `widget hud-${hud === "flat" ? "flat" : "synthwave"}${battle ? " w-battle" : ""}`;
    el.innerHTML = draw(live, dark);
    if (dark) return fitNight(el);
    if (battle) {
      const title = el.querySelector(".w-kicker");
      const wide = node => node.scrollWidth > node.clientWidth;
      if (title) {
        if (wide(title) && title.dataset.short) title.textContent = title.dataset.short;
        if (wide(title)) title.style.letterSpacing = "normal";
        if (wide(title) && title.dataset.map) title.textContent = title.dataset.map;
      }
      for (const node of el.querySelectorAll(".w-kicker, .w-ship, .w-sub")) {
        if (!wide(node)) continue;
        const px = parseFloat(getComputedStyle(node).fontSize);
        let size = Math.floor(px * node.clientWidth / node.scrollWidth);
        // Font hinting can change the measured width by a few pixels at the new size.
        do { node.style.fontSize = size-- + "px"; } while (size > 0 && wide(node));
      }
      const context = el.querySelector(".w-context");
      if (context && context.classList.contains("w-grind")) {
        let px = parseFloat(getComputedStyle(context).fontSize);
        while (px > 10 && wide(context)) context.style.fontSize = (px -= .5) + "px";
      } else if (context) {
        if (context.dataset.short && context.offsetHeight > 30) context.textContent = context.dataset.short;
        for (let px = 19; px >= 10 && el.offsetHeight > 150; px--) {
          context.style.fontSize = px + "px";
        }
      }
    }
  }

  // Call before redrawing: a result that just arrived stamps in.
  function event(ev) {
    if (ev.type === "battle_result") stampNext = ev.n;
  }

  return { render, event };
})();
