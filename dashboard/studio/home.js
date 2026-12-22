"use strict";

const homeSections = {
  pulse: "Daily chart", projects: "Upcoming projects", streams: "Latest stream",
  ideas: "Content opportunities", questions: "Questions and experiments",
  pace: "Early pace", uploads: "Recent uploads",
};
let extras = {}, homeRequest = 0;
const homeKey = () => "studio.home.v1." + (data?.demo ? "demo" : "channel");
const homePrefs = new Map();
function preferences() {
  const key = homeKey();
  if (!homePrefs.has(key)) {
    let p;
    try { p = JSON.parse(localStorage.getItem(key)); } catch { /* Session only. */ }
    homePrefs.set(key, {
      hidden: Array.isArray(p?.hidden) ? p.hidden : [],
      dismissed: Array.isArray(p?.dismissed) ? p.dismissed : [],
    });
  }
  return homePrefs.get(key);
}
function customise() {
  const p = preferences();
  modal(`<h2>Customise Home</h2><p>Choose sections for this browser. Channel totals and priorities stay visible.</p>
    <form id="homeSettings">${Object.entries(homeSections).map(([id, label]) =>
      `<label><input type="checkbox" name="${id}" ${p.hidden.includes(id) ? "" : "checked"}> ${label}</label>`).join("")}
      ${p.dismissed.length ? '<label><input type="checkbox" name="restore"> Restore dismissed items</label>' : ""}
      <button class="primary">Save layout</button></form>`);
  $("#homeSettings").onsubmit = e => {
    e.preventDefault();
    const form = new FormData(e.target);
    p.hidden = Object.keys(homeSections).filter(id => !form.has(id));
    if (form.has("restore")) p.dismissed = [];
    $("dialog").close();
    saveHome();
  };
}
function saveHome() {
  try { localStorage.setItem(homeKey(), JSON.stringify(preferences())); } catch { /* Session only. */ }
  render();
}
function dismissHome(id) {
  const p = preferences();
  p.dismissed = [...p.dismissed, id].slice(-60);
  saveHome();
}

function comparison(series, n, key) {
  if (series?.length !== 2*n || !series.every(r => Number.isFinite(r[key]))) return null;
  const total = rows => rows.reduce((s, r) => s + r[key], 0);
  const before = total(series.slice(0, n)), now = total(series.slice(n));
  const diff = now - before;
  const percent = key !== "subs" && before > 0;
  return {now, before, diff, change: (diff > 0 ? "+" : "") +
    fmt(percent ? diff * 100 / before : diff) + (percent ? "%" : "")};
}
function homeTotals() {
  if (!data) return '<section>Channel figures unavailable. <a href="#status">Check sources →</a></section>';
  const series = data.periods[days];
  const ranges = [7, 28, 90].map(n =>
    `<button data-action="days" data-id="${n}" aria-pressed="${days === n}" ${data.periods[n] ? "" : "disabled"}>${n} days</button>`).join("");
  const range = series ? `${date(series[days].day)} – ${date(data.end)} · compared with ${date(series[0].day)} – ${date(series[days-1].day)}` : "Waiting for two complete weeks of daily figures.";
  const cards = [["hours","Watch hours","formats"],["views","Views","reach"],["subs","Net subscribers","engagement"]].map(([key,label,path]) => {
    const c = comparison(series, days, key);
    const changed = key === "views" && series && series[0].day < "2026-08-27" && data.end >= "2026-08-27";
    return `<a href="#analytics/${path}"><span>${label} ↗</span><strong>${c ? fmt(c.now) : "—"}</strong>
      ${!c ? "Incomplete figures" : changed ? "Counting changed on 27 Aug" :
        `<b class="${c.diff < 0 ? "negative" : "positive"}">${c.change}</b> vs ${fmt(c.before)}`}</a>`;
  }).join("");
  return `<div class="row homeRange"><span>${range}</span><div class="controls">${ranges}</div></div>
    <div class="homeTotals">${cards}</div>${Object.keys(data.periods).length < 3 ? "<p>Unavailable ranges need two consecutive periods with every day reported.</p>" : ""}`;
}

function cadence() {
  const series = data?.periods[days];
  if (!series) return "";
  const count = (from, until, live) => data.videos.filter(v =>
    (v.kind === "live") === live && from <= v.date && v.date <= until).length;
  const counts = live => count(series[days].day, data.end, live) +
    " vs " + count(series[0].day, series[days-1].day, live);
  return `<div class="cadence"><a href="#insights">Review insights →</a> · <a href="#library">Public releases · ${days} days →</a>
    <p>Uploads ${counts(false)} · Streams ${counts(true)}</p></div>`;
}
function priorities() {
  const list = [];
  if (health === null) list.push(["health", "Source checks unavailable", "Retry in Status", "status"]);
  const severity = ["failed", "missing", "late", "unknown"];
  const issues = (health?.checks || []).filter(c => severity.includes(c.state))
    .sort((a,b) => severity.indexOf(a.state) - severity.indexOf(b.state));
  for (const c of issues)
    list.push([`${c.group}/${c.name}/${c.state}/${c.latest}`, `${c.name} · ${states[c.state][0]}`,
      c.detail || "Check Status", "status"]);
  for (const v of data?.pace || []) {
    if (v.status === "Behind") list.push([`pace/${v.id}/${v.days}`, v.title,
      `${fmt(v.hours)} h vs ${fmt(v.baseline)} h over ${v.days} days · check reach`, "analytics/reach"]);
  }
  const shown = list.filter(([id]) => !preferences().dismissed.includes(id));
  return `<div class="row"><h2>Priorities</h2>${healthSummary()}</div>
    ${shown.slice(0,3).map(([id, name, note, path]) => `<div class="priority">
      <a href="#${path}">${esc(name)} ↗<small>${esc(note)}</small></a>
      <button data-action="dismissHome" data-id="${esc(id)}" aria-label="Dismiss ${esc(name)}">×</button></div>`).join("") ||
      `<p>${health === undefined ? "Checking sources…" : list.length ? "All listed items dismissed." : data ? "No source warnings or uploads flagged behind pace." : "Channel performance unavailable."}</p>`}
      ${shown.length > 3 ? `<p>${shown.length-3} more · <a href="#status">Sources</a> · <a href="#analytics/formats">Launch curves</a></p>` : ""}
      ${list.length > shown.length ? "<small>Restore dismissed items in Customise.</small>" : ""}
      ${cadence()}`;
}

function latestStream() {
  const rows = extras.streams;
  if (!rows) return rows === null ? "Stream history unavailable." : "Checking streams…";
  const s = rows.find(r => r.metadata.source !== "archive");
  if (!s) return "Your next tracked broadcast will appear here after Live syncs.";
  return `${badge(s.gaps ? "Incomplete" : s.ended ? "Finished" : "Open")} · ${esc(when(s.started))}
    <h3>${esc(s.metadata.title)}</h3><p>Battles ${s.battles} · Markers ${s.markers} · Chat messages ${val(s.messages)}</p>
    <p>Sampled peaks · YouTube ${val(s.youtube_peak)} · Twitch ${val(s.twitch_peak)}</p>
    <a href="#journal/${encodeURIComponent(s.session_id)}">Open stream journal →</a>`;
}
function ideasHome() {
  const ranked = data?.strategy.ranked[0], pitch = data?.strategy.pitches[0];
  const r = extras.home;
  const note = !r ? (r === null ? "Research unavailable." : "Checking research…") :
    !r.tracked ? "Choose creators to track." : !r.samples ? `Awaiting first checks for ${r.tracked} creators.` :
    `${r.samples} of ${r.tracked} creators checked successfully · latest ${date(r.latest)}`;
  return (ranked ? `<a href="#opportunities/your-ideas">${esc(ranked.title)}</a><p>${esc(ranked.format)} · ${ranked.sample} comparable uploads</p>`
    : pitch ? `<a href="#opportunities/new-ideas">${esc(pitch.title)}</a><p>${esc(pitch.reason)}</p>`
    : 'No ranked ideas yet. <a href="#planner/ideas">Browse ideas →</a>') +
    `<div class="homeFoot"><a href="#research">Creator research →</a><p>${note}</p>
      <a href="#research/gaps">Guide gaps</a> · <a href="#research/saved-leads">Saved leads</a></div>`;
}
function questionsHome() {
  const q = extras.journal?.entries.find(e => e.kind === "Hypothesis");
  const experiments = extras.home?.experiments;
  return (q ? `<b>Latest hypothesis · ${esc(when(q.created))}</b><p class="excerpt">${esc(q.fields.Text)}</p>` :
    extras.journal === null ? "Journal unavailable." : !extras.journal ? "Opening journal…" :
      "Save a hypothesis in Journal to revisit it here.") +
    `<div class="homeFoot">${experiments?.length ?
      experiments.map(e => `<details><summary>${esc(e.name)} · ${esc(e.status)}</summary>
        <p>${date(e.recorded)} · ${esc(e.variants || "No variants recorded")}</p><p>${esc(e.result || "Awaiting results")}</p></details>`).join("") :
      extras.home === null ? "Experiment log unavailable." : !extras.home ? "Checking experiments…" : "No experiments logged."}
      <p><a href="#opportunities/your-ideas">Explore untested ideas →</a></p></div>`;
}
function home() {
  const show = id => !preferences().hidden.includes(id);
  const panel = (id, path, label, body) => show(id) ? `<section id="home-${id}">
    <div class="row"><h2>${homeSections[id]}</h2><a href="#${path}">${label} →</a></div>${body}</section>` : "";
  const projects = production().sort((a,b) => (a.date || "9999").localeCompare(b.date || "9999"));
  return `<div id="home">${homeTotals()}
    <div class="homeGrid"><section id="priorities">${priorities()}</section>
      ${data && show("pulse") ? chart() : ""}</div>
    <div class="homeGrid">
      ${panel("projects","planner","Planner", projects.length ? projectList(projects.slice(0,3)) :
        notion ? "No active projects. Visit Planner to choose an idea." : "Sync Notion to see upcoming work.")}
      ${panel("streams","streams","Streams",latestStream())}
      ${panel("ideas","opportunities","Opportunities",ideasHome())}
      ${panel("questions","journal","Journal",questionsHome())}
    </div>
    ${show("pace") && data ? pace(data.pace) || '<p>No early launches with enough comparable data. <a href="#analytics/formats">Launch curves →</a></p>' : ""}
    ${data ? panel("uploads","library","Library",videos(data.videos.slice(0,3))) : ""}
  </div>`;
}
async function loadHome() {
  const request = ++homeRequest;
  const results = await Promise.all(["home","streams","journal"].map(async key =>
    [key, await read(key).catch(() => null)]));
  if (request !== homeRequest || route() !== "Home") return;
  extras = Object.fromEntries(results);
  for (const [id, body] of [["streams",latestStream],["ideas",ideasHome],["questions",questionsHome]]) {
    const root = $("#home-" + id);
    if (root) {
      const header = root.firstElementChild;
      root.replaceChildren(header);
      root.insertAdjacentHTML("beforeend", body());
    }
  }
}
