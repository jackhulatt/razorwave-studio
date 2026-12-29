// The overlay elements: one OBS browser source each, at /el/<name> (Jack, 10 Dec: arrange and size them
// in OBS rather than in our own layout editor). Each draws only itself on a clear page and fits the
// source: "scaled" cards scale to the source's width (the height is room to grow), "fill" ones fill it.
// The ship spin is the selector's own page, cut out of its 2560x1440 page.
//
// Elements.mount(root, name) draws one into `root` (element.html) and keeps it up to date.
const Elements = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const WORD = { win: "Win", loss: "Loss", draw: "Draw" };
  const CLASS = { DD: "destroyer", CA: "cruiser", CL: "cruiser", BB: "battleship", CV: "carrier", SS: "submarine",
    LT: "light tank", MT: "medium tank", HT: "heavy tank", TD: "tank destroyer", SPG: "SPG" };
  const MASTERY = ["", "3rd Class", "2nd Class", "1st Class", "Ace Tanker"];
  const BADGES = ["", "Expert", "Grade I", "Grade II", "Grade III"];           // Warships: 1 is the best
  const TONIGHT_HOURS = 12;            // "tonight": this game's battles within 12 hours of its latest one

  // what "Between battles" on the dashboard leaves on: panels (everything), selector (ships only), nothing
  const between = live => live.between || "panels";
  const facts = live => between(live) === "panels";
  const ships = live => between(live) !== "nothing";

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function lastPlayed(iso) {
    if (!iso) return "Never";
    const d = new Date(iso), now = new Date(), days = (now - d) / 864e5;
    if (days < 1) return "Today";
    if (days < 30) return `${Math.round(days)}d ago`;
    return MONTHS[d.getMonth()] + (now.getFullYear() === d.getFullYear() ? "" : ` ${d.getFullYear()}`);
  }

  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  function dayName(iso) {
    const d = new Date(iso), now = new Date();
    if (isNaN(d)) return "";
    if (d.toDateString() === now.toDateString()) return "Today";
    return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
  }
  // a short source: drop the corner's last lines until the rest fits, never a half-cut line
  function fitBody(el) {
    requestAnimationFrame(() => {
      const body = el.querySelector(".body");
      while (body && body.children.length > 1 && body.scrollHeight > body.clientHeight + 1) body.lastElementChild.remove();
    });
  }
  const num = n => Number(n || 0).toLocaleString("en-GB");
  const pct = (a, b) => (b ? `${Math.round(100 * a / b)}%` : "–");
  const PLURAL = { DD: "Destroyers", CA: "Cruisers", BB: "Battleships", CV: "Carriers", SS: "Submarines",
    LT: "Light tanks", MT: "Medium tanks", HT: "Heavy tanks", TD: "Tank destroyers", SPG: "SPGs" };
  const ROTATE_MS = 15000;              // the side panel's facts change every 15 s
  const CHAT_FRESH_S = 300;             // chat holds the side panel while someone spoke in the last 5 min
  const ALERT_WAIT_S = 0.75;       // how long the overlay waits for a dashboard to take an alert's sound
  const BATTLE_CHAT_S = 120;            // each message's time on screen in battle (the latest six)
  const BETS_CLOSED_S = 8;              // the prediction card stays this long after betting, if anyone bet
  const SUPPORTERS = 6;                 // rows on the side panel's thank-you page

  const TANK_CLASSES = ["LT", "MT", "HT", "TD", "SPG"];     // longer names than the ships' classes

  // what a viewer needs to join in: the question, how, how long, and which way it's going (live/predictions.py)
  const timeLeft = s => { const n = Math.max(0, Math.ceil(s)); return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`; };
  function predictionCard(live, now) {
    const p = live.predictions, c = p?.current;
    if (!c) return "";
    const open = now < c.closes, bets = c.sides.reduce((n, s) => n + s.people, 0);
    const youtube = c.youtube && p.typing, twitch = c.twitch_open;
    if (open ? !youtube && !twitch : !bets || now > c.closes + BETS_CLOSED_S) return "";
    const [a, b] = c.sides, all = a.points + b.points, name = s => s.side[0].toUpperCase() + s.side.slice(1);
    const how = !open ? "" : `<div class="how">${
      youtube ? `<div><b class="youtube"><span>YT</span></b><span>Type <strong>${a.side}</strong> or <strong>${b.side}</strong> to bet ${p.stake} points</span></div>` : ""}${
      twitch ? `<div><b class="twitch"><span>TW</span></b><span>Use your Channel Points in the prediction</span></div>` : ""}</div>`;
    const split = !bets ? "" : `<div class="split"><i style="width:${all ? Math.round(100 * a.points / all) : 50}%"></i></div>
      <div class="sides"><span>${name(a)} ${num(a.points)}</span>${twitch ? "<span>YouTube bets</span>" : ""}<span>${name(b)} ${num(b.points)}</span></div>`;
    return `<div class="predict"><div class="ask"><span>${c.line ? `Over or under ${num(c.line)} damage?` : "Will this battle be a win?"}</span>${
      open ? "<time></time>" : "<em>Bets closed</em>"}</div>${how}${split}</div>`;
  }

  // a bar per class, longest = the most common class
  function classBars(counts) {
    const rows = Object.entries(counts || {});
    const top = Math.max(1, ...rows.map(([, n]) => n));
    return `<div class="bars${Object.keys(counts || {}).some(k => TANK_CLASSES.includes(k)) ? " wide" : ""}">${rows.map(([k, n]) => `<div class="bar"><span>${PLURAL[k] || esc(k)}</span>
      <i style="width:${(100 * n / top).toFixed(1)}%"></i><b>${n}</b></div>`).join("")}</div>`;
  }
  const chips = outs => `<div class="boxes">${outs.map((o, i) => `<span class="${esc(o)}">${{ win: "W", loss: "L", draw: "D" }[o] || "–"}</span>`).join("")}</div>`;

  // set innerHTML only when it changed (keeps fades and images from restarting every update)
  function put(el, html) {
    if (el._html === html) return false;
    el._html = html; el.innerHTML = html;
    return true;
  }

  function tonightList(live) {
    const done = live.battles || [];
    const times = done.map(b => Date.parse(b.started)).filter(t => !isNaN(t));
    const since = times.length ? Math.max(...times) - TONIGHT_HOURS * 3600e3 : -Infinity;
    return done.filter(b => !(Date.parse(b.started) < since));
  }

  function chaosLine(chaos) {
    if (!chaos || !["running", "paused"].includes(chaos.run_state)) return "";
    const lo = chaos.timer_min, hi = chaos.timer_max;
    // one unit for both ends: "90 s", "60–90 s", "1–3 min"
    const mins = Math.max(lo, hi) >= 120, v = x => Math.round(mins ? x / 60 : x), unit = mins ? "min" : "s";
    const span = v(lo) === v(hi) ? `${v(lo)} ${unit}` : `${v(lo)}–${v(hi)} ${unit}`;
    const every = chaos.timer_enabled && lo ? `a new effect every ${span}` : "effects on";
    return `Chaos: ${every}${chaos.mode === "chat" ? ", chat votes on each one" : ""}`;
  }

  const words = live => live.words || { vehicle: "ship", vehicles: "ships" };
  const count = (n, live) => `${num(n)} ${n === 1 ? words(live).vehicle : words(live).vehicles}`;
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
  const RULE_TEXT = { spin: "A spin picks the ship before every battle", keep: "One spin picks the ship for the night",
    pick: "" };                                       // "Ships picked by hand", in the title's words

  // the side panel's facts, one page at a time: only pages with something real to say
  function factPages(live, sel, chaos) {
    const pages = [];
    const limit = live.battle_limit || 0, rule = (live.ships || {}).rule;
    const how = [rule === "pick" ? `${cap(words(live).vehicles)} picked by hand` : RULE_TEXT[rule], limit ? `${limit} battles` : "", chaosLine(chaos)].filter(Boolean);
    pages.push({ key: "how", html: `<div class="flat-kicker">How tonight works</div>
      <div class="big">${esc(live.mode_name || "Free play")}</div>${how.map(t => `<p>${esc(t)}</p>`).join("")}` });
    // people who tipped or subscribed in the last 30 days, newest first: never an amount (live/supporters.py)
    const people = ((live.supporters && live.supporters.people) || []).filter(p => !p.listed);
    if (people.length) {
      const shown = people.slice(0, people.length > SUPPORTERS ? SUPPORTERS - 1 : SUPPORTERS), more = people.length - shown.length;
      pages.push({ key: "supporters", html: `<div class="flat-kicker">Thank you</div><div class="list">${shown.map(p =>
        `<div><span>${esc(p.name)}</span><b>${esc(p.note)}</b></div>`).join("")}</div>${more ? `<p>and ${num(more)} more</p>` : ""}` });
    }
    const spins = ((sel && sel.history) || []).slice(-6).reverse();
    if (spins.length) {
      pages.push({ key: "spins", html: `<div class="flat-kicker">Spins tonight</div><div class="list">${spins.map(h =>
        `<div><span>${esc(h.ship || h.name || "")}</span><b>${h.locked ? "Played" : ""}</b></div>`).join("")}</div>` });
    }
    // most played this week, this month and this year (from the replays folder), then all time (Jack's
    // stats snapshot); this month's maps and classes (Jack, 11 Dec 2026). Each only when it has enough
    // battles to say something, and never two periods with the same battles
    const rs = live.replay_stats;
    for (const per of (rs && rs.periods) || []) {
      const max = Math.max(1, ...per.top.map(m => m.battles));
      pages.push({ key: `most-${per.key}`, html: `<div class="flat-kicker">Most played<span class="period"> · ${esc(per.label.toLowerCase())}</span></div>
        <div class="list ranked">${per.top.map(m => `<div style="--share:${m.battles * 100 / max}%"><span>${esc(m.name)}</span><b>${num(m.battles)}</b></div>`).join("")}</div>
        <p>${num(per.battles)} battles in ${num(per.ships)} ${per.ships === 1 ? words(live).vehicle : words(live).vehicles}</p>` });
    }
    const car = sel && sel.career;
    if (car && car.battles && (car.most_played || []).length) {
      pages.push({ key: "most", html: `<div class="flat-kicker">Most played · all time</div><div class="list">${car.most_played.map(m =>
        `<div><span>${esc(m.name)}</span><b>${num(m.battles)} · ${m.win_rate == null ? "–" : `${m.win_rate}%`}</b></div>`).join("")}</div>
        <p>${num(car.battles)} battles in all, ${car.win_rate == null ? "–" : `${Math.round(car.win_rate)}%`} won</p>` });
    }
    if (rs && (rs.maps || []).length) {
      pages.push({ key: "maps", html: `<div class="flat-kicker">Maps in ${esc(rs.month_label)}</div>
        <div class="list">${rs.maps.map(m => `<div><span>${esc(m.name)}</span><b>${num(m.battles)}</b></div>`).join("")}</div>` });
    }
    if (rs && Object.keys(rs.classes || {}).length) {
      const n = Object.values(rs.classes).reduce((a, b) => a + b, 0);
      pages.push({ key: "classes", html: `<div class="flat-kicker">${esc(cap(words(live).vehicle))} types in ${esc(rs.month_label)}</div>
        <div class="big">${num(n)} battles</div>${classBars(rs.classes)}` });
    }
    if (sel && sel.result && rule !== "pick" && Object.keys(sel.pool_classes || {}).length) {
      pages.push({ key: "pool", html: `<div class="flat-kicker">${cap(words(live).vehicle)} pool${sel.preset && sel.preset.label ? ` · ${esc(sel.preset.label)}` : ""}</div>
        <div class="big">${count(sel.pool_size, live)}</div>${classBars(sel.pool_classes)}` });
    }
    return pages;
  }

  // Jack's channel handles with the platform logos: they fill the bar's spare room at all times
  // (Jack, 11 Dec 2026: in place of career totals and "picked from"). Logo paths: Simple Icons (CC0)
  const LOGOS = {
    youtube: ["YouTube", "#FF0000", "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"],
    twitch: ["Twitch", "#9146FF", "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z"],
    kofi: ["Ko-fi", "#FF6433", "M11.351 2.715c-2.7 0-4.986.025-6.83.26C2.078 3.285 0 5.154 0 8.61c0 3.506.182 6.13 1.585 8.493 1.584 2.701 4.233 4.182 7.662 4.182h.83c4.209 0 6.494-2.234 7.637-4a9.5 9.5 0 0 0 1.091-2.338C21.792 14.688 24 12.22 24 9.208v-.415c0-3.247-2.13-5.507-5.792-5.87-1.558-.156-2.65-.208-6.857-.208m0 1.947c4.208 0 5.09.052 6.571.182 2.624.311 4.13 1.584 4.13 4v.39c0 2.156-1.792 3.844-3.87 3.844h-.935l-.156.649c-.208 1.013-.597 1.818-1.039 2.546-.909 1.428-2.545 3.064-5.922 3.064h-.805c-2.571 0-4.831-.883-6.078-3.195-1.09-2-1.298-4.155-1.298-7.506 0-2.181.857-3.402 3.012-3.714 1.533-.233 3.559-.26 6.39-.26m6.547 2.287c-.416 0-.65.234-.65.546v2.935c0 .311.234.545.65.545 1.324 0 2.051-.754 2.051-2s-.727-2.026-2.052-2.026m-10.39.182c-1.818 0-3.013 1.48-3.013 3.142 0 1.533.858 2.857 1.949 3.897.727.701 1.87 1.429 2.649 1.896a1.47 1.47 0 0 0 1.507 0c.78-.467 1.922-1.195 2.623-1.896 1.117-1.039 1.974-2.364 1.974-3.897 0-1.662-1.247-3.142-3.039-3.142-1.065 0-1.792.545-2.338 1.298-.493-.753-1.246-1.298-2.312-1.298"],
  };
  const HANDLE_MS = 8000;              // when only one handle fits, they take turns
  const CENTRE_MS = 9000;              // the bar's results box takes turns with tonight's totals

  // The bottom bar's middle box (Jack, 11 Dec 2026: the results alone get boring, and the corner already
  // has the battle-by-battle list): the results boxes, then tonight's damage and kills, the best battle
  // and how often Jack survived. Each page only when there is something true to say
  function centrePages(done, score, combined, title) {
    if (title === "wot") return tankPages(done, score, combined);
    const pages = [{ k: "res", html: `<div class="flat-kicker">${esc(score)}</div><div class="boxes">${done.slice(-12)
      .map(b => `<span class="${b.outcome || ""}">${combined ? (WORD[b.outcome]?.[0] || "–") : b.no || b.n}</span>`).join("")}</div>` }];
    const read = done.filter(b => b.replay && typeof b.replay.damage === "number");
    if (read.length) {
      const dmg = read.reduce((t, b) => t + b.replay.damage, 0), kills = read.reduce((t, b) => t + (b.replay.kills || 0), 0);
      pages.push({ k: "tot", html: `<div class="flat-kicker">Damage tonight</div><div class="big">${short(dmg)}<small>${kills} ${kills === 1 ? "kill" : "kills"}</small></div>` });
      if (read.length > 1) {
        const best = read.reduce((a, b) => b.replay.damage > a.replay.damage ? b : a);
        pages.push({ k: "best", html: `<div class="flat-kicker">Best battle</div><div class="big">${short(best.replay.damage)}<small>${esc((best.ship || {}).name || `Battle ${best.no || best.n}`)}</small></div>` });
      }
    }
    const known = done.filter(b => typeof b.survived === "boolean");
    if (known.length > 1) {
      pages.push({ k: "surv", html: `<div class="flat-kicker">Survived</div><div class="big">${known.filter(b => b.survived).length} of ${known.length}</div>` });
    }
    return pages;
  }

  // Tanks: two stats side by side on every page, because its smaller numbers left the box looking
  // empty (Jack, 24 Dec 2026). A stat with no partner sits beside tonight's damage
  function tankPages(done, score, combined) {
    const cell = (label, value, note) => `<div class="cell"><div class="flat-kicker">${label}</div><div class="big">${value}</div>` +
      `${note ? `<div class="note">${note}</div>` : ""}</div>`;
    const boxes = `<div class="cell"><div class="flat-kicker">${esc(score).replace(/(\d) /g, "$1&nbsp;")}</div><div class="boxes">${done.slice(-8)
      .map(b => `<span class="${b.outcome || ""}">${combined ? (WORD[b.outcome]?.[0] || "–") : b.no || b.n}</span>`).join("")}</div></div>`;
    const known = done.filter(b => typeof b.survived === "boolean");
    const read = done.filter(b => b.replay && typeof b.replay.damage === "number");
    const sum = k => read.reduce((t, b) => t + (b.replay[k] || 0), 0);
    const damage = cell("Damage tonight", short(sum("damage")));
    const pages = [["res", [boxes, known.length && cell("Survived", `${known.filter(b => b.survived).length} of ${known.length}`)]]];
    if (read.length) {
      pages.push(["tot", [damage, cell("Kills tonight", num(sum("kills")))]]);
      pages.push(["sup", [["assistance", "Assistance"], ["blocked", "Blocked"], ["spotted", "Tanks spotted"]]
        .filter(([k]) => sum(k)).slice(0, 2).map(([k, label]) => cell(label, short(sum(k))))]);
      const best = read.reduce((a, b) => b.replay.damage > a.replay.damage ? b : a);
      const share = Math.max(0, ...read.map(b => b.replay.team_share || 0));
      pages.push(["best", [read.length > 1 && cell("Best battle", short(best.replay.damage), esc((best.ship || {}).name || `Battle ${best.no || best.n}`)),
        share && cell("Best share", `${share}%`, "of team damage")]]);
    }
    return pages.map(([k, cells]) => [k, cells.filter(Boolean)]).filter(([, cells]) => cells.length).map(([k, cells]) => {
      if (cells.length < 2 && read.length) cells.push(damage);
      return { k, html: cells.length > 1 ? `<div class="pair">${cells.join("")}</div>` : cells[0] };
    });
  }
  function handleBlocks(live) {
    const t = (live.settings || {}).topic || {};
    return Object.entries(LOGOS).filter(([k]) => (t[k] || "").trim()).map(([k, [name, colour, d]]) =>
      `<div class="stat handle" data-h="${k}"><div class="hd"><svg viewBox="0 0 24 24" role="img" aria-label="${name}"><path fill="${colour}" d="${d}"/></svg>` +
      `<span>${esc(t[k].trim())}</span></div></div>`);
  }

  function shipLine(sh) {
    if (!sh) return "";
    const cls = CLASS[sh.class_short] || sh.class_short || "";
    const tier = sh.tier_roman || sh.tier;
    const bits = [tier ? `Tier ${esc(tier)} ${esc(cls)}`.trim() : esc(cls), esc(sh.nation_label || "")].filter(Boolean);
    return `${esc(sh.name)}${bits.length ? `<small>${bits.join("<br>")}</small>` : ""}`;
  }

  // Tonight's rows take turns (Jack, 11 Dec 2026): the ship with its tier and class and whether
  // Jack survived, then the battle's numbers. The numbers come from the replay (M1b, `battle.replay`:
  // damage, kills, spotting, potential, assists, captures); until a battle has them its row stays on the ship
  const STATS_MS = 7000;
  const TONIGHT_ROWS = 2;                               // what fits the 720×288 corner
  const short = v => v >= 1e6 ? `${(v / 1e6).toFixed(1)}m` : v >= 1e4 ? `${Math.round(v / 1e3)}k` : num(v);
  function battleStats(b) {
    const r = b.replay || {};
    const n = (v, one, many) => v === 1 ? one : many;
    if (typeof r.blocked === "number") {               // Tanks: zeros only on the main line
      return [[r.damage, "damage"], [r.kills, n(r.kills, "kill", "kills")], [r.assistance || null, "assistance"],
        [r.blocked || null, "blocked"], [r.spotted || null, "spotted"], [r.xp || null, "base XP"]]
        .filter(([v]) => typeof v === "number").map(([v, w]) => `<b>${short(v)}</b> ${w}`);
    }
    // assists and captures only when there are some: a row of zeros says nothing (step 2c)
    return [[r.damage, "damage"], [r.kills, n(r.kills, "kill", "kills")], [r.spotting, "spotting"],
      [r.potential, "potential"], [r.assists || null, n(r.assists, "assist", "assists")],
      [r.captures || null, n(r.captures, "cap", "caps")]]
      .filter(([v]) => typeof v === "number").map(([v, w]) => `<b>${short(v)}</b> ${w}`);
  }
  // two lines like the ship page (Jack, 11 Dec): damage and kills big, the rest underneath
  function statsCell(bits) {
    const [top, rest] = [bits.slice(0, 2), bits.slice(2)];
    // then spotting and potential; assists and caps on a third line (step 2c: one line didn't fit)
    const line = bits => bits.length ? `<small>${bits.map(b => `<span>${b}</span>`).join("<i>·</i>")}</small>` : "";
    return `<div class="sh stats"><div class="l1">${top.join("<i>·</i>")}</div>${line(rest.slice(0, 2))}${line(rest.slice(2))}</div>`;
  }
  function shipSub(sh) {
    if (!sh) return "";
    const cls = CLASS[sh.class_short] || "";
    const bits = [sh.tier_roman ? `Tier ${esc(sh.tier_roman)}` : "", cls].filter(Boolean).join(" ");
    const sub = [bits, sh.nation_label && esc(sh.nation_label)].filter(Boolean).join(" · ");
    return sub ? `<small>${sub}</small>` : "";
  }
  const gradeOf = (replay, badge) => MASTERY[(replay || {}).mastery || 0] || BADGES[badge || 0] || "";
  function rowsHtml(live, rows, page = 0) {
    return rows.map(({ b, now }) => b
      ? `<div class="row ${b.outcome || ""}"><div class="n">${b.no || b.n}</div><div class="res">${WORD[b.outcome] || "—"}</div>
          ${page && battleStats(b).length ? statsCell(battleStats(b))
            : `<div class="sh"><div class="l1">${b.ship ? esc(b.ship.name) : ""}${b.survived === true ? '<span class="flat-tag tag">Survived</span>' : ""}${gradeOf(b.replay, b.badge) ? `<span class="flat-tag tag">${gradeOf(b.replay, b.badge)}</span>` : ""}</div>${shipSub(b.ship)}</div>`}</div>`
      : `<div class="row now"><div class="n">${now.no || now.n}</div><div class="res">${live.phase === "result" ? "Ended" : "In battle"}</div>
          <div class="sh">${now.ship ? esc(now.ship.name) : ""}</div></div>`).join("");
  }

  // Jack's own bottom-bar text (dashboard), or "" for the current activity
  function ownText(live) {
    const t = (live.settings || {}).topic || {};
    return t.mode === "text" ? (t.text || "").trim() : "";
  }

  // ---- the elements ---------------------------------------------------------------------------
  // draw(el, live, sel, size, chat, chaos) → false to hide. size: {w, h} of the room the element has, in its own pixels
  // the spin plays inside the ship card (Jack, 10 Dec: the card went blank while the old spin page,
  // over the game, didn't show). The names slow down and stop on the winner, like the selector's reel
  // The spin, inside the card: a strip of names that scrolls and slows to a stop on the winner,
  // then a clear "landed" moment (the name pops and is highlighted) held for LAND_HOLD before the
  // full ship card. It used to flick names in place, sit on the second-to-last one through the
  // slow end, then swap, which read as a hang (Jack, 11 Dec 2026).
  const LAND_HOLD = 2200;
  let spinNow = null, reel = 0;
  function stopReel() { cancelAnimationFrame(reel); reel = 0; }
  function spinStale(sp) {
    return !sp || performance.now() - sp.t0 > Math.max(500, (sp.duration || 6) * 1000) + LAND_HOLD + 4000;
  }
  function spinCard(el, live, sel) {
    const sp = spinNow, label = sp ? sp.label : (sel.preset || {}).label;
    const n = sp ? sp.pool_size : sel.pool_size;
    const names = (sp && sp.names) || [];
    const win = Math.max(0, Math.min(sp && sp.winner_index != null ? sp.winner_index : names.length - 1,
                                     names.length - 1));
    const strip = names.slice(0, win + 3).map((nm, i) =>
      `<div class="rn${i === win ? " win" : ""}">${esc(nm)}</div>`).join("");
    const fresh = put(el, `<div class="pnl shipcard spinning">${Scene.back(live, "strip")}
      <div class="top"><span class="flat-kicker">Spinning${label ? ` · ${esc(label)}` : ""}</span>
        ${n ? `<span class="tier">${count(n, live)}</span>` : ""}</div>
      <div class="reel">${sp ? `<div class="strip">${strip}</div>` : `<div class="nm">…</div>`}</div></div>`);
    if (fresh) Scene.ink(el);
    if (!sp) return;
    const reelEl = el.querySelector(".reel"), stripEl = el.querySelector(".strip");
    if (fresh) {                                  // long names shrink to fit their row
      for (const row of stripEl.children) {
        let fs = parseFloat(getComputedStyle(row).fontSize);
        while (row.scrollWidth > row.clientWidth + 1 && fs > 20) { fs -= 2; row.style.fontSize = `${fs}px`; }
      }
    }
    if (reel) return;
    const ms = Math.max(500, (sp.duration || 6) * 1000);
    const step = now => {
      if (spinNow !== sp || !stripEl.isConnected) { reel = 0; return; }
      const t = Math.min(1, (now - sp.t0) / ms);
      const pos = win * (1 - Math.pow(1 - t, 2.4));          // ease out, but no long crawl at the end
      const rowH = stripEl.children[0] ? stripEl.children[0].offsetHeight : 0;
      stripEl.style.transform = `translateY(${reelEl.clientHeight / 2 - rowH * (pos + 0.5)}px)`;
      const at = Math.round(pos);
      for (let i = 0; i < stripEl.children.length; i++) stripEl.children[i].classList.toggle("near", i === at);
      if (t < 1) { reel = requestAnimationFrame(step); return; }
      reel = 0;
      el.querySelector(".shipcard").classList.add("landed");
      el.querySelector(".flat-kicker").textContent = `Next ${words(live).vehicle}`;
      Scene.ink(el);
      setTimeout(() => { if (spinNow === sp) { spinNow = null; if (el._redraw) el._redraw(); } }, LAND_HOLD);
    };
    reel = requestAnimationFrame(step);
  }

  // ---- the corner between battles: cards that take turns until a spin (live/corner.py picks them)
  const share = (xp, need) => Math.min(100, Math.floor(100 * xp / need));

  function grindRow(r) {
    if (r.researched) r = { ...r, xp: r.need, ready: true };
    else if (r.known === false) r = { ...r, need: null };   // what was on it before isn't known yet: no bar
    const left = r.need ? Math.max(0, r.need - r.xp) : null;
    const side = r.in_battle ? '<span class="live">In battle</span>' : r.need && !r.ready ? `<span>${share(r.xp, r.need)}%</span>` : "";
    const under = !r.need ? (r.known === false ? `${r.next ? `<span>to ${esc(r.next)}</span>` : ""}<span data-short="${num(r.xp)} XP lately">${num(r.xp)} XP earned lately</span>` : `<span>${num(r.xp)} XP so far</span>`)
      : `<span>to ${esc(r.next)}</span>${r.ready ? `<span class="done">${r.researched ? "Researched" : "Ready to research"}</span>` : `<span>${num(left)} XP to go</span>`}`;
    return `<div class="g"><div class="l1"><b>${esc(r.name)}</b>${side}</div>
      ${r.need ? `<div class="track"><i style="width:${Math.min(100, 100 * r.xp / r.need).toFixed(1)}%"></i></div>` : ""}
      <div class="l2">${under}</div></div>`;
  }

  const MEDAL = '<svg viewBox="0 0 18 20" aria-hidden="true"><path d="M3 0h4l2 5 2-5h4l-3.4 8h-5.2z" opacity=".6"/><circle cx="9" cy="13" r="6.5"/></svg>';
  const className = ship => {
    const name = CLASS[ship.class_short] || "";
    return name === "SPG" ? name : name === "carrier" ? "Aircraft carrier" : cap(name);
  };
  const dotted = (...parts) => parts.filter(Boolean).map(esc).join(" · ");
  const tierText = ship => ship.tier_roman ? `Tier ${ship.tier_roman}` : "";
  const picture = (live, src) => Scene.pic(live, src) ?? `<div class="pic">${src ? `<img src="${esc(src)}" alt="">` : ""}</div>`;
  // a number that isn't known is left out, never shown as 0
  function statRow(stats) {
    const known = stats.filter(([, v]) => v != null);
    return known.length ? `<div class="stats"${known.length === 4 ? "" : ` style="grid-template-columns:repeat(${known.length},1fr)"`}>${
      known.map(([k, v]) => `<div><b>${v}</b><span>${k}</span></div>`).join("")}</div>` : "";
  }

  // Last battle and Best battle tonight, in both games
  function battleCard(t, live) {
    const ship = t.ship || {}, tanks = live.title === "wot", last = t.kind === "last", g = last ? t.grind : null;
    const show = v => v == null ? null : short(v), kills = [t.kills === 1 ? "Kill" : "Kills", t.kills == null ? null : num(t.kills)];
    const blocked = (t.blocked || 0) > (t.assistance || 0);
    const stats = !tanks ? [["Damage", show(t.damage)], kills, ["Spotting", show(t.spotting)], ["Potential", show(t.potential)]]
      : [["Damage", num(t.damage)], [kills[0], num(t.kills)],
        blocked ? ["Blocked", num(t.blocked)] : ["Assistance", num(t.assistance)], ["Spotted", num(t.spotted)]];
    const xp = `+${num(t.xp_total)} XP`;
    const fate = t.survived == null ? "" : t.survived ? "Survived" : cap(words(live).lost || "sunk");
    const side = tanks && last ? (g ? "" : `<b>${xp}</b>`) : fate ? `<span class="fate">${esc(fate)}</span>` : "";
    const head = !last ? "Best battle tonight"
      : t.good ? `Last battle <em>(best ${t.good === "month" ? "this month" : "tonight"})</em>` : `Last battle${t.map ? ` · ${esc(t.map)}` : ""}`;
    const under = !last || t.good ? dotted(tierText(ship), t.map) : dotted(tierText(ship), className(ship));
    const grade = gradeOf(t, t.badge), top = tanks ? t.mastery === 4 : t.badge === 1;
    let prog = "";
    if (g) {
      const from = Math.min(100, 100 * g.before / g.need), to = Math.min(100, 100 * g.after / g.need);
      prog = `<div class="prog"><div class="l2"><b>${xp}</b><span${g.after >= g.need ? ` data-short="Ready: ${esc(g.next)}">${esc(g.next)} ready to research` : `>to ${esc(g.next)} · ${share(g.after, g.need)}%`}</span></div>
        <div class="track"><i style="width:${from.toFixed(1)}%"></i><em style="width:${(to - from).toFixed(1)}%"></em></div></div>`;
    }
    return `<div class="pnl shipcard last${grade ? " graded" : ""}">${Scene.back(live, g ? "grind" : "card")}
      <div class="top"><span class="flat-kicker">${head}</span><span class="tier res ${esc(t.outcome || "")}">${WORD[t.outcome] || ""}</span></div>
      <div class="nm">${esc(ship.name || "")}</div>
      <div class="sub two"><span>${under}</span>${side}</div>
      ${grade ? `<div class="badge${top ? " top-grade" : ""}"><span>${MEDAL}${esc(grade)}</span></div>` : ""}${picture(live, ship.image)}${prog}
      ${statRow(stats)}</div>`;
  }

  // Best performer this month and Top this month
  function monthCard(t, live) {
    const ship = t.ship || {}, show = v => v == null ? null : short(v);
    const stats = t.kind === "performer"
      ? [["vs typical", `+${num(t.versus)}%`], ["Battles", num(t.battles)], ["Avg dmg", show(t.average)], ["Best dmg", show(t.best)]]
      : [[t.battles === 1 ? "Battle" : "Battles", num(t.battles)], ["Avg dmg", show(t.average)], ["Kills", t.kills == null ? null : num(t.kills)], ["Best dmg", show(t.best)]];
    return `<div class="pnl shipcard month">${Scene.back(live, "card")}
      <div class="top"><span class="flat-kicker">${esc(t.label)}</span><span class="tier">${esc(tierText(ship))}</span></div>
      <div class="nm">${esc(ship.name || "")}</div>
      <div class="sub">${dotted(className(ship), ship.nation_label)}</div>
      ${picture(live, ship.image)}
      ${statRow(stats)}</div>`;
  }

  const grindsCard = live => `<div class="pnl shipcard pool grinds">${Scene.back(live, "strip")}
      <div class="top"><span class="flat-kicker">Current grinds</span></div><div class="gs">${live.grinds.rows.map(grindRow).join("")}</div></div>`;

  // whose turn it is: every open page works it out from the same clock, so they agree
  function cornerTurn(live, pool, now = Date.now() / 1000) {
    const c = live.corner || {};
    const turns = (c.turns || []).filter(t => t.kind === "pool" ? pool : t.kind !== "grinds" || ((live.grinds || {}).rows || []).length);
    const round = turns.reduce((all, t) => all + t.seconds, 0);
    let at = round ? Math.max(0, now - c.since) % round : 0;
    return turns.find(t => (at -= t.seconds) < 0) || turns[0] || null;
  }

  // pictures for the cards still to come: a tank's first one takes a moment to get out of the game's files
  const fetched = new Map();
  function fetchAhead(live) {
    for (const { ship } of (live.corner || {}).turns || []) {
      if (!ship || !ship.image || fetched.has(ship.image)) continue;
      const img = Scene.ready(live, ship.image) ? null : new Image();
      if (img) img.src = ship.image;
      fetched.set(ship.image, img);
      if (fetched.size > 12) fetched.delete(fetched.keys().next().value);
    }
  }

  // a different ship or tank than the last one that came up. `at`: when its battle was read, as an older result
  // can be back in its turn. The first one after the page opens doesn't count: it was there already
  function isNew(el, ship, at) {
    if (at) {
      if (at <= (el._at || 0)) return false;
      el._at = at;
    }
    const before = el._ship;
    el._ship = ship;
    return before !== undefined && before !== ship;
  }

  function cornerCard(el, live, turn) {
    if (!put(el, turn.kind === "grinds" ? grindsCard(live) : turn.kind === "last" || turn.kind === "best" ? battleCard(turn, live) : monthCard(turn, live))) return;
    Scene.place(el);
    requestAnimationFrame(() => {
      el.querySelectorAll(".nm, .stats b, .g .l1 b").forEach(shrink);
      Scene.ink(el);
      el.querySelectorAll(".top, .sub.two, .l2").forEach(fitLine);
    });
  }
  function fitLine(line) {                                  // too long: shorter wording first, then smaller text
    const text = document.createRange();
    const cut = s => { text.selectNodeContents(s); return text.getBoundingClientRect().width > s.getBoundingClientRect().width + .05; };
    const spans = [...line.querySelectorAll("span")];
    if (spans.some(cut)) spans.forEach(s => { if (s.dataset.short) s.textContent = s.dataset.short; });
    spans.forEach(s => {
      let fs = parseFloat(getComputedStyle(s).fontSize);
      while (cut(s) && fs > 12) { fs -= .5; s.style.fontSize = `${fs}px`; }
    });
  }
  function shrink(nm) {                                     // long names: smaller until they fit
    let fs = parseFloat(getComputedStyle(nm).fontSize);
    while (nm.scrollWidth > nm.clientWidth + 1 && fs > 16) { fs -= 1; nm.style.fontSize = `${fs}px`; }
  }

  const DEFS = {
    widget: {
      natural: 430, title: "Battle widget",
      draw(el, live) { Widget.render(el, live, (live.settings || {}).hud || "flat"); },
      event(ev, m) { if (m === "live") Widget.event(ev); },
    },

    background: {
      fill: true, title: "Background",
      draw(el) { el.className = "fill background"; },
    },

    frame: {
      fill: true, title: "Game frame",
      draw(el) { el.className = "fill frame"; },
    },

    info: {
      natural: 560, title: "Info",
      draw(el, live, sel) {
        if (!facts(live)) return false;
        const done = live.battles || [], limit = live.battle_limit || 0, s = live.summary || {};
        const finished = live.phase === "finished", played = done.length, locked = sel && sel.locked;
        const kicker = finished ? `${played} battle${played === 1 ? "" : "s"}`
          : limit ? `Battle ${Math.min(live.battle_no || 1, limit)} of ${limit}` : played ? `${played} played` : "";
        const next = !finished && locked && (live.ships || {}).rule !== "pick";
        el.className = "pnl scaled info";
        el.innerHTML = (kicker ? `<div class="flat-kicker">${esc(kicker)}</div>` : "") +
          `<h1>${esc(finished ? "Final score" : (live.mode_name || "Free play"))}</h1>` +
          (next ? `<div class="next"><span class="flat-label">Next ${esc(words(live).vehicle)}</span><div class="ship">${shipLine(locked)}</div></div>` : "") +
          (played ? `<div class="score">${["wins", "losses", "draws"].map(k =>
            `<div><b>${s[k] || 0}</b><span>${{ wins: "Won", losses: "Lost", draws: "Drawn" }[k]}</span></div>`).join("")}</div>` : "");
      },
    },

    // the mode's own panel; anything without one lists the battles (latest ten, the one under way included)
    panel: {
      natural: 640, title: "Mode panel",
      draw(el, live) {
        if (!facts(live)) return false;
        const rows = (live.battles || []).map(b => ({ b }));
        if (live.current) rows.push({ now: live.current });
        if (!rows.length) return false;
        const first = Math.max(0, rows.length - 10);
        el.className = "pnl scaled battles";
        el.innerHTML = (first ? `<div class="more">Battles ${first + 1}–${rows.length}</div>` : "") + rowsHtml(live, rows.slice(first));
      },
    },

    // the camera's corner while there's no camera: tonight's latest battles; before the first one, the
    // last stream; with no past games either, the career totals. Never empty (Jack, 10 Dec)
    tonight: {
      natural: 720, title: "Tonight", tick: 1000,
      draw(el, live, sel, size) {
        if (!facts(live)) return false;
        const list = tonightList(live);
        el.className = "pnl scaled tonight";
        el.style.height = `${size.h}px`;
        if (list.length) {
          const won = list.filter(b => b.outcome === "win").length;
          // a Tanks battle left early has no result for a while: it isn't a battle not won
          const counted = live.title === "wot" ? list.filter(b => b.outcome).length : list.length;
          // two battles at a time, newest first: their ships, then their numbers (if the replays
          // gave any), then the next two (Jack, 11 Dec 2026), round and round
          const all = list.slice().reverse();
          const steps = [];
          for (let i = 0; i < all.length; i += TONIGHT_ROWS) {
            const pair = all.slice(i, i + TONIGHT_ROWS);
            steps.push({ pair, page: 0 });
            if (pair.some(b => battleStats(b).length)) steps.push({ pair, page: 1 });
          }
          const step = steps[Math.floor(Date.now() / STATS_MS) % steps.length];
          const dots = all.length > TONIGHT_ROWS
            ? `<span class="dots">${Array.from({ length: Math.ceil(all.length / TONIGHT_ROWS) }, (_, k) =>
              `<i class="${k * TONIGHT_ROWS === all.indexOf(step.pair[0]) ? "on" : ""}"></i>`).join("")}</span>` : "";
          put(el, `<div class="head"><span class="flat-kicker">Tonight · ${list.length} played</span>${dots}` +
            `<span class="rate">${pct(won, counted)} won</span></div>` +
            `<div class="rows">${rowsHtml(live, step.pair.map(b => ({ b })), step.page)}` +
            // an odd last page keeps its row the usual height
            `${dots && step.pair.length < TONIGHT_ROWS ? '<div class="row gap"></div>' : ""}</div>`);
          requestAnimationFrame(() => {
            const rows = el.querySelector(".rows");
            while (rows && rows.children.length > 1 && rows.scrollHeight > rows.clientHeight + 1) rows.lastElementChild.remove();
            for (const line of rows.querySelectorAll(".l1")) {
              let px = parseFloat(getComputedStyle(line).fontSize);
              while (line.scrollWidth > line.clientWidth + 1 && px > 18) line.style.fontSize = --px + "px";
            }
            // a second line too long for the panel loses items from its end, never cut mid-word
            for (const small of el.querySelectorAll(".sh.stats small")) {
              while (small.children.length > 1 && small.scrollWidth > small.clientWidth + 1) {
                small.lastElementChild.remove();
                if (small.lastElementChild && small.lastElementChild.tagName === "I") small.lastElementChild.remove();
              }
            }
          });
          return;
        }
        const last = live.last_stream, car = sel && sel.career;
        if (last) {
          const most = last.most_played ? `Most played: ${esc(last.most_played)}${last.most_played_count > 1 ? ` (${last.most_played_count})` : ""}` : "";
          put(el, `<div class="head"><span class="flat-kicker">Last stream · ${esc(dayName(last.date))}</span>` +
            `<span class="rate">${pct(last.wins, last.played)} won</span></div>` +
            `<div class="body"><div class="line"><b>${last.played}</b> played · <b>${last.wins}</b> won</div>` +
            chips(last.outcomes || []) + (most ? `<div class="note">${most}</div>` : "") + "</div>");
          fitBody(el);
          return;
        }
        if (car && car.battles) {
          put(el, `<div class="head"><span class="flat-kicker">Career</span><span class="rate">${car.win_rate == null ? "–" : `${Math.round(car.win_rate)}%`} won</span></div>` +
            `<div class="body"><div class="line"><b>${num(car.battles)}</b> battles · <b>${num(car.ships_owned)}</b> ships</div>` +
            ((car.most_played || [])[0] ? `<div class="note">Most played: ${esc(car.most_played[0].name)} (${num(car.most_played[0].battles)})</div>` : "") + "</div>");
          fitBody(el);
          return;
        }
        return false;
      },
    },

    // the bottom bar: where the game is, the next ship, the results so far (or Jack's own text)
    topic: {
      fill: true, title: "Bottom bar", tick: 1000,
      draw(el, live, sel, size) {
        const own = ownText(live);
        if (!(facts(live) || (ships(live) && own))) return false;
        el.className = "fill";
        const done = live.battles || [], limit = live.battle_limit || 0, s = live.summary || {};
        const finished = live.phase === "finished", played = done.length;
        const kicker = finished ? "Final score" : limit ? `Battle ${Math.min(live.battle_no || 1, limit)} of ${limit}`
          : played ? `${played} played` : "Starting";
        const score = [["wins", "won"], ["losses", "lost"], ["draws", "drawn"]]
          .filter(([k]) => s[k]).map(([k, w]) => `${s[k]} ${w}`).join(" · ");
        // Three equal thirds (Jack, 11 Dec 2026): the activity; tonight's stats taking turns; one handle at
        // a time. The next ship isn't here: the ship card shows it
        const combined = StreamLook.combined(live);
        const cpages = played ? centrePages(done, score, combined, live.title)
          : [{ k: "none", html: combined ? "" : `<div class="flat-kicker">Tonight</div><div class="big">No battles yet</div>` }];
        const centre = cpages[Math.floor(Date.now() / CENTRE_MS) % cpages.length];
        const fresh = cpages.length > 1 && el._ck !== undefined && el._ck !== centre.k ? " fresh" : "";
        const heading = own ? "" : `<div class="flat-kicker">${esc(kicker)}</div>`;
        const left = `<div class="where">${heading}<div class="big">${esc(own || live.mode_name || "Free play")}</div></div>`;
        const mid = (pg, cls = "") => `<div class="results c-${pg.k}${cls}">${pg.html}</div>`;
        const handles = handleBlocks(live);
        // Before the first battle ends the middle box has no results: the first handle holds it and the
        // others take turns on the right (Jack, 27 Dec 2026)
        const early = combined && !played && handles.length > 1;
        const turns = early ? handles.slice(1) : handles;
        const middle = early ? handles[0].replace('class="stat handle"', 'class="stat handle early"') : mid(centre);
        const turn = turns.length ? Math.floor(Date.now() / HANDLE_MS) % turns.length : 0;
        const right = (i, cls = "") => turns.length ? turns[i].replace('class="stat handle"', `class="stat handle${cls}"`)
          : `<div class="stat"></div>`;
        const th = Math.min(size.h * 0.75, size.w / 8);
        // Measure every rotation at fixed column widths. Keep the smallest fit per column
        // on the bar itself, since mount clears the root styles on every live update.
        const lay = JSON.stringify([left, cpages, handles, size, live.settings?.look]);
        const barHtml = parts => `<div class="pnl topic thirds">${parts.join("")}</div>`;
        if (el._lay !== lay || !el.querySelector(".topic.thirds")) {
          el._lay = lay;
          el.innerHTML = barHtml([left, middle, right(turn)]);
          const bar = el.firstElementChild;
          const fit = (index, property, variants, most = Math.floor(th), value = n => n / 180 + "px") => {
            let max = most;
            for (const html of variants) {
              bar.children[index].outerHTML = html;
              const box = bar.children[index];
              const over = node => node.scrollWidth > node.clientWidth + 1;
              const fits = n => {
                bar.style.setProperty(property, value(n));
                return box.scrollHeight <= box.clientHeight && !over(box)
                  && ![...box.querySelectorAll("div, span")].some(over);
              };
              if (fits(max)) continue;
              let lo = 1, hi = max;
              while (hi - lo > 1) {
                const n = Math.floor((lo + hi) / 2);
                if (fits(n)) lo = n;
                else hi = n;
              }
              max = lo;
            }
            bar.style.setProperty(property, value(max));
          };
          fit(0, "--topic-unit", [left]);
          fit(1, "--stats-unit", cpages.map(pg => mid(pg)));
          // the Ko-fi address is longer: only its text shrinks, never the logos or the other handles (Jack, 27 Dec 2026)
          const long = handles.filter(h => h.includes('data-h="kofi"')), rest = handles.filter(h => !long.includes(h));
          fit(2, "--handle-unit", rest.length ? rest : [right(0)]);
          if (rest.length && long.length) fit(2, "--kofi-text", long, 100, n => n / 100);
          bar.innerHTML = left + middle + right(turn);
          if (window.LiveBus?.preview) {
            const px = parseFloat(getComputedStyle(bar.querySelector(".where .big")).fontSize);
            LiveBus.deliver("topicFit", "live", px);
          }
          el._parts = [left, middle, right(turn)];
        }
        // Only the box that changed is swapped; the bar and the other two boxes stay put, so a turn
        // never jolts the whole bar (Jack, 11 Dec 2026)
        const parts = [left, middle, right(turn)];
        const bar = el.querySelector(".topic.thirds");
        if (bar && el._parts) {
          const anim = [false, fresh !== "", el._turn !== turn && turns.length > 1];
          parts.forEach((html, i) => {
            if (el._parts[i] === html) return;
            const t = document.createElement("template");
            t.innerHTML = html;
            const box = t.content.firstElementChild;
            if (anim[i]) box.classList.add(i === 1 ? "fresh" : "turn");
            bar.children[i].replaceWith(box);
          });
        }
        el._parts = parts;
        el._html = lay;
        el._ck = centre.k;
        el._turn = turn;
      },
    },

    // OBS only. The bottom of the future camera slot is also used by the chaos status and cards.
    // While a prediction takes bets, its card holds the top and the messages get the rest.
    "battle-chat": {
      fill: true, title: "Battle chat", tick: 1000,
      draw(el, live, sel, size, chat, chaos) {
        const now = Date.now() / 1000;
        const lines = (chat?.lines || []).filter(line => now - line.at < BATTLE_CHAT_S).slice(-6);
        const reserve = chaos?.run_state && chaos.run_state !== "killed" ? 100 + 113 * (chaos.active?.length || 0) : 0;
        const card = predictionCard(live, now);
        if (!lines.length && !card || reserve >= 390) return false;
        // Tanks: under the game's team list, so it starts at the top and grows down (Jack, 24 Dec)
        el.className = `fill battle-chat${live.title === "wot" ? " from-top" : ""}`;
        // Existing OBS sources can still be 720 px wide. Align both to the team list's right edge.
        const unit = Math.min(size.w / 467, size.h / 450);
        el.style.setProperty("--u", unit + "px");
        el.style.width = 467 * unit + "px";
        el.style.clipPath = `inset(0 0 ${reserve / 450 * 100}% 0)`;
        el.style.paddingBottom = reserve / 450 * size.h + "px";
        const messages = lines.map(l => {
          const twitch = l.platform === "twitch";
          return `<div class="message" data-at="${Number(l.at)}"><b class="${twitch ? "twitch" : "youtube"}"><span>${twitch ? "TW" : "YT"}</span> ${esc(l.name)}</b> ${esc(l.text)}</div>`;
        });
        // Rebuild on a height change too, so previously trimmed messages can return.
        if (el._reserve !== reserve) el._html = null;
        el._reserve = reserve;
        if (put(el, `${card}<div class="messages">${messages.join("")}</div>`)) {
          const box = el.querySelector(".messages"), room = box.clientHeight;
          while (box.children.length > 1 && box.lastElementChild.offsetTop + box.lastElementChild.offsetHeight
              - box.firstElementChild.offsetTop > room) box.firstElementChild.remove();
          // If one message fills the whole slot, pan through the overflow instead of clipping its end.
          const last = box.lastElementChild;
          const overflow = last ? last.offsetHeight - room : 0;
          if (overflow > 0) {
            const left = BATTLE_CHAT_S - (now - Number(last.dataset.at)) - 4;
            const duration = Math.max(1, Math.min(25, left)) * 1000;
            last.animate([{ transform: `translateY(${overflow}px)` }, { transform: "none" }],
              { duration, delay: 1000, fill: "both" });
          }
        }
        const clock = el.querySelector(".predict time");
        if (clock) clock.textContent = timeLeft(live.predictions.current.closes - now);
        for (const message of el.querySelectorAll(".message")) {
          if (!message.style.animationDelay) {
            message.style.animationDelay = (Number(message.dataset.at) + BATTLE_CHAT_S - 2 - now) + "s";
          }
        }
      },
    },

    // follows, subs, raids...: the app says which one is up and for how long (live/alerts.py)
    alerts: {
      fill: true, title: "Alerts",
      draw(el, live, sel, size) {
        const a = live.alerts?.current;
        if (!a) { AlertSound.stop(); return false; }
        el.className = "fill alerts";
        const u = Math.min(size.w / 520, size.h / 380), age = Math.max(0, Date.now() / 1000 - a.at);
        const card = compact => AlertCard.html(a, LOGOS[a.platform], compact);
        const fresh = el._alert !== a.id;
        if (put(el, `<div class="alert" data-id="${Number(a.id)}">${card(false)}</div>`) || fresh) {
          const box = el.firstElementChild, over = () => box.offsetHeight * u / size.h;
          box.style.transform = `scale(${u})`;
          // it comes in LEAD after the alert starts, in time with its sound. A page that loads halfway joins in
          box.style.setProperty("--s", `${a.seconds - AlertSound.LEAD}s`);
          box.style.setProperty("--age", `${age - AlertSound.LEAD}s`);
          AlertCard.fit(box);
          // a long message: a little too tall shrinks the whole card, more than that has its own sizes
          if (over() > 1.08) { box.innerHTML = card(true); AlertCard.fit(box); }
          if (over() > 1) box.style.transform = `scale(${size.h / box.offsetHeight})`;
        }
        el._alert = a.id;
        if (fresh && age < 2 && (live.alerts.sound || a.voice) && live.settings?.sounds !== false) {
          AlertSound.unlock();                           // ready to go by the time it's needed
          const play = () => AlertSound.hear(a, live.alerts.sound, live.alerts.volume);
          if (!live.alerts.here) play();
          else setTimeout(() => {                        // an open dashboard goes first (alerts.py, TAKE)
            const now = LiveBus.states.live?.alerts?.current;
            if (now?.id === a.id && !now.taken) play();
          }, Math.max(0, ALERT_WAIT_S - age) * 1000);
        }
      },
    },

    // the side panel under the ship card: chat while people are talking (anyone in the last 5 minutes),
    // otherwise facts about tonight, one page every 15 s. Never fakes activity (Jack, 10 Dec)
    chat: {
      fill: true, title: "Side panel (chat or facts)", tick: 1000,
      draw(el, live, sel, size, chat, chaos) {
        if (!facts(live)) return false;
        el.className = "fill";
        el.style.setProperty("--u", `${Math.min(size.w / 568, 1.6)}px`);
        const lines = (chat && chat.lines) || [];
        const latest = lines.length ? lines[lines.length - 1].at : 0;
        if (latest && Date.now() / 1000 - latest < CHAT_FRESH_S) {
          put(el, `<div class="pnl chatbox"><div class="head"><span class="flat-kicker">Chat</span></div>
            <div class="lines">${lines.slice(-30).map(l =>
              `<div class="ln"><b class="${esc(l.platform)}">${esc(l.name)}</b> ${esc(l.text)}</div>`).join("")}</div></div>`);
          requestAnimationFrame(() => {                  // no half-cut message at the top
            const box = el.querySelector(".lines");
            const top = box && box.getBoundingClientRect().top;
            while (box && box.children.length > 1 && box.firstElementChild.getBoundingClientRect().top < top) {
              box.firstElementChild.remove();
            }
          });
          return;
        }
        const pages = factPages(live, sel, chaos);
        const i = Math.floor(Date.now() / ROTATE_MS) % pages.length;
        const dots = pages.length > 1 ? `<div class="dots">${pages.map((_, j) => `<i class="${j === i ? "on" : ""}"></i>`).join("")}</div>` : "";
        put(el, `<div class="pnl sidefacts"><div class="page" data-k="${pages[i].key}">${pages[i].html}</div>${dots}</div>`);
      },
    },
    // the spun ship, from the moment the spin lands until the battle starts (the selector keeps it until
    // End battle clears it). Fills its source: name, tier and class, picture, and Jack's numbers in it
    card: {
      fill: true, title: "Ship card", tick: 500,
      event(ev, m) {
        if (m !== "selector") return;
        if (ev.type === "ship_spin_start") { stopReel(); spinNow = { ...ev, t0: performance.now() }; }
        // the result: the reel lands by itself and holds a moment; a lock or clear ends it now
        else if (ev.type === "ship_locked" || ev.type === "ship_cleared" || ev.type === "ship_session_reset") spinNow = null;
      },
      draw(el, live, sel, size) {
        if (!ships(live) || live.phase === "battle") return false;
        if (spinStale(spinNow)) spinNow = null;
        // any spin has the corner, also with "My pick", until its battle is over or it's cleared
        const spun = sel && (sel.state === "spinning" || spinNow || sel.result);
        const pick = (live.ships || {}).rule === "pick";
        const counts = (sel && (pick ? sel.owned_classes : sel.pool_classes)) || {};
        const n = sel && (pick ? (sel.owned || {}).count : sel.pool_size);
        const pool = Boolean(n && Object.keys(counts).length);      // what the spin picks from (or the whole port)
        const turn = spun ? null : cornerTurn(live, pool);
        fetchAhead(live);
        const key = turn && `${turn.kind} ${turn.at || ""}`, swapped = turn && el._turn !== key;
        el._turn = key;
        const spin = sel && sel.state !== "spinning" && !spinNow ? sel.result : null;
        const fresh = turn ? turn.kind === "last" && isNew(el, (turn.ship || {}).name, turn.at) : Boolean(spin) && isNew(el, spin.name);
        if (sel && !spun) el._ship ??= "";
        const glides = fresh && Scene.on(live), old = el.hidden ? null : el.firstElementChild;
        if (swapped && !glides) el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 400, easing: "ease-out" });
        if (turn && turn.kind !== "pool") {
          stopReel();
          el.className = "fill";
          el.style.setProperty("--u", `${Math.min(size.w / 568, size.h / 469)}px`);
          cornerCard(el, live, turn);
          if (glides) Scene.glide(el, old);
          return;
        }
        if (!sel) return false;
        const c = sel.state !== "spinning" ? sel.result : null;
        el.className = "fill";
        el.style.setProperty("--u", `${Math.min(size.w / 568, size.h / 469)}px`);
        if (sel.state === "spinning" || spinNow) { spinCard(el, live, sel); return; }
        stopReel();
        if (!c) {
          if (!pool) return false;
          const night = Scene.on(live);          // the number goes beside the heading, above the horizon
          if (put(el, `<div class="pnl shipcard pool">${Scene.back(live, "strip")}
            <div class="top"><span class="flat-kicker">${pick ? `In ${esc(words(live).port || "port")}` : `${cap(words(live).vehicle)} pool${sel.preset && sel.preset.label ? ` · ${esc(sel.preset.label)}` : ""}`}</span>${night ? `<span class="tier">${count(n, live)}</span>` : ""}</div>
            ${night ? "" : `<div class="nm">${count(n, live)}</div>`}${classBars(counts)}</div>`)) Scene.ink(el);
          return;
        }
        const meta = sel.result_meta || {};
        const wr = c.win_rate == null ? "–" : `${Math.round(c.win_rate)}%`;
        const dmg = c.avg_damage == null ? "–" : c.avg_damage >= 1000 ? `${Math.round(c.avg_damage / 1000)}k` : c.avg_damage;
        const stats = [["Battles", c.battles ?? 0], ["Win rate", wr], ["Avg dmg", dmg], c.fourth || ["Last played", lastPlayed(c.last_battle)]];
        const cls0 = CLASS[c.class_short] || c.class_label || "";
        const cls = cls0.charAt(0).toUpperCase() + cls0.slice(1);
        if (!put(el, `<div class="pnl shipcard">${Scene.back(live, "card")}
          <div class="top"><span class="flat-kicker">${sel.state === "locked" ? "Playing next" : esc(meta.label || `Next ${words(live).vehicle}`)}</span>
            <span class="tier">Tier ${esc(c.tier_roman || c.tier)}</span></div>
          <div class="nm">${esc(c.name)}</div>
          <div class="sub">${esc([cls, c.nation_label].filter(Boolean).join(" · "))}</div>
          ${Scene.pic(live, c.image) ?? (c.image ? `<div class="pic"><img src="${esc(c.image)}" alt=""></div>` : '<div class="pic"></div>')}
          <div class="stats">${stats.map(([k, v]) => `<div><b>${esc(v)}</b><span>${k}</span></div>`).join("")}</div>
        </div>`)) return;
        Scene.place(el);
        if (glides) Scene.glide(el, old);
        requestAnimationFrame(() => {                        // long names: shrink until they fit
          const nm = el.querySelector(".nm");
          if (!nm) return;
          let fs = parseFloat(getComputedStyle(nm).fontSize);
          while (nm.scrollWidth > nm.clientWidth + 1 && fs > 20) { fs -= 2; nm.style.fontSize = `${fs}px`; }
          // each stat shrinks until it fits its cell ("Feb 2025" is wider than "54%")
          el.querySelectorAll(".stats b").forEach(b => {
            let f = parseFloat(getComputedStyle(b).fontSize);
            while (b.scrollWidth > b.clientWidth + 1 && f > 12) { f -= 1; b.style.fontSize = `${f}px`; }
          });
          Scene.ink(el);
        });
      },
    },
  };

  function mount(root, name) {
    const def = DEFS[name];
    if (!def) {
      root.textContent = "";
      document.title = "Unknown element";
      return;
    }
    document.title = def.title;
    const port = !["widget", "battle-chat", "alerts"].includes(name);
    let live = null, sel = null, chat = null, chaos = null;

    if (def.crop) {
      const [src, x, y, w] = def.crop;
      const frame = document.createElement("iframe");
      frame.className = "crop"; frame.src = src; frame.title = def.title;
      root.replaceWith(frame);
      const fit = () => {
        const k = innerWidth / w;
        frame.style.transform = `translate(${-x * k}px, ${-y * k}px) scale(${k})`;
      };
      addEventListener("resize", fit); fit();
      LiveBus.on((kind, m, data) => {
        if (kind === "st" && m === "live") { live = data; StreamLook.apply(live, port); frame.hidden = !def.show(live); }
      });
      return;
    }

    function draw() {
      if (!live) return;
      root._redraw = draw;
      StreamLook.apply(live, port);
      const look = JSON.stringify(live.settings?.look);
      if (root._look !== look) { root._look = look; root._html = null; }
      const k = def.fill ? 1 : innerWidth / def.natural;
      const size = { w: innerWidth / k, h: innerHeight / k };
      root.style.cssText = "";
      root.hidden = false;
      // the selector only knows ships: in a title without a spin its card and numbers stay off
      const shown = def.draw(root, live, live.can?.spin === false ? null : sel, size, chat, chaos) !== false;
      root.hidden = !shown;
      if (!def.fill) root.style.transform = `scale(${k})`;
    }
    addEventListener("resize", () => { root._html = null; draw(); });
    document.fonts.addEventListener("loadingdone", () => { root._lay = root._html = null; draw(); });
    if (def.tick) setInterval(draw, def.tick);
    LiveBus.on((kind, m, data) => {
      if (kind === "ui") return draw();
      if (kind === "ev" && def.event) { def.event(data, m); return draw(); }
      if (kind !== "st") return;
      if (m === "live") live = data;
      else if (m === "selector") sel = data;
      else if (m === "chat") chat = data;
      else if (m === "chaos") chaos = data;
      else return;
      draw();
    });
  }

  return { mount, DEFS, esc };
})();
