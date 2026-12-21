"use strict";
let sync = {},
  health,
  data,
  notion,
  days,
  metric = "hours",
  report = "Formats",
  stage = "Production",
  topic = "All topics";
const routes = {
  Home: "M3 10 12 3 21 10V21H15V14H9V21H3Z",
  Planner: "M3 4H21V20H3ZM9 4V20M15 4V20",
  Analytics: "M4 20V12M12 20V4M20 20V9",
  Opportunities: "M12 2L15 9 22 12 15 15 12 22 9 15 2 12 9 9Z",
  Library: "M3 6H21V21H3ZM6 2H18M10 10L15 13 10 16Z",
  Handbook: "M12 6Q8 3 2 4V19Q8 18 12 21Q16 18 22 19V4Q16 3 12 6V21",
  Status: "M2 12H6L9 4L15 20L18 12H22",
};
const states = {
  failed: ["Failed", "fail"],
  late: ["Behind", "late"],
  unknown: ["Age unknown", "late"],
  missing: ["Missing", "fail"],
  ok: ["Current", "done"],
  off: ["Not set up", ""],
};
const when = (iso) =>
  !iso
    ? "—"
    : iso.length === 10
      ? date(iso)
      : new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
function healthSummary() {
  if (!health) return "Checking sources…";
  const attention = health.checks.filter((c) => !["ok", "off"].includes(c.state)).length;
  return `<a href="#status" class="health ${states[health.overall][1]}">${attention ? attention + (attention === 1 ? " source needs" : " sources need") + " attention" : "All sources current"}</a>`;
}
const clock = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
function refreshNote(r) {
  if (r.phase === "requested") return "Requested. The server starts within a minute.";
  if (r.phase === "running") return "Refreshing since " + clock(r.started) + ". This takes a few minutes.";
  if (r.phase === "cooling") return "Last refresh finished " + clock(r.finished) + ". Available again at " + clock(r.readyAt) + ".";
  return r.finished ? "Last refresh finished " + when(r.finished) + "." : "";
}
function groupActions(g) {
  const r = health.refresh || { phase: "off" };
  if (g === "Collection" && r.phase !== "off")
    return `<p class="sub">${esc(refreshNote(r))} ${r.available ? button("Refresh YouTube data", "refreshYoutube", "", "link") : ""}</p>`;
  if (g === "Notion" && health.notion)
    return `<p class="sub">${sync.busy ? "Refreshing Notion…" : ""} ${button("Sync now", "sync", "", "link")}</p>`;
  return "";
}
function statusView() {
  if (!health) return "<section>Source checks unavailable. Check the database and reload.</section>";
  const groups = [...new Set(health.checks.map((c) => c.group))];
  return (
    groups
      .map(
        (g) =>
          `<section class="report"><div class="row"><h2>${esc(g)}</h2>${groupActions(g)}</div><div class="tablebox"><table><thead><tr><th>Source</th><th>State</th><th>Latest</th><th>Notes</th></tr></thead><tbody>${health.checks
            .filter((c) => c.group === g)
            .map(
              (c) =>
                `<tr><td>${esc(c.name)}</td><td>${badge(states[c.state][0], states[c.state][1])}</td><td class="nowrap">${esc(when(c.latest))}</td><td>${esc(c.detail)}</td></tr>`,
            )
            .join("")}</tbody></table></div></section>`,
      )
      .join("") + `<p class="note">Checked ${esc(when(health.checked))}. YouTube usually reports a day within two to three days.</p>`
  );
}
let healthTimer;
async function loadHealth() {
  try {
    health = await read("health");
  } catch {
    health = null;
  }
  clearTimeout(healthTimer);
  if (["requested", "running"].includes(health?.refresh?.phase) && route() === "Status")
    healthTimer = setTimeout(loadHealth, 20000);
  if (route() === "Status" && !$("dialog").open) render();
  else $("#sources").innerHTML = sources();
}
const sources = () =>
  "<b>Channel data</b>" + channel() + "<b>Editorial</b>" + stamp() + "<b>Sources</b>" + healthSummary();
const route = () =>
  Object.keys(routes).find((k) => k.toLowerCase() === location.hash.slice(1).split("/")[0]) || "Home";
const stamp = () => (notion ? "Notion snapshot · " + date(notion.asOf) : "No Notion snapshot");
const channel = () =>
  data ? (data.demo ? "Demo analytics" : "YouTube") + " · " + date(data.end) : "Analytics unavailable";
const val = (n) => (n == null ? "—" : fmt(n));
function anchor(url, title) {
  if (!/^https:\/\//i.test(url)) return esc(title);
  return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>`;
}
const match = (row, q) => row.toLowerCase().includes(q.trim().toLowerCase());
const items = () => notion?.items || [];
const active = (v) => !v.published && !v.archive && v.status !== "Cancelled";
const production = () =>
  items()
    .filter((v) => active(v) && v.status !== "Idea")
    .sort(
      (a, b) =>
        ["Scheduled", "Editing", "Recording", "Writing", "Planning"].indexOf(a.status) -
        ["Scheduled", "Editing", "Recording", "Writing", "Planning"].indexOf(b.status),
    );
const badge = (text, cls = "") => `<span class="badge ${cls}">${esc(text)}</span>`;
function picker(id, label, options, current) {
  return `<select id="${id}" aria-label="${label}">${options.map(([k, v]) => `<option value="${esc(k)}" ${k === current ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`;
}
function projectFocus() {
  const [first, next] = production();
  if (!first)
    return `<section class="focus"><span class="tag">Production</span><h2>${notion ? "No active projects" : "Connect your planner"}</h2><a href="#planner">Open planner →</a></section>`;
  const wave = Array.from({ length: 41 }, (_, i) => {
    const h = Math.round(3 + 20 * Math.abs(Math.sin(i * 0.4) * Math.cos(i * 0.17)));
    return `<path d="M${i * 6} ${28 - h}v${h * 2}"/>`;
  }).join("");
  return `<section class="focus"><svg class="wave" viewBox="0 0 245 56" stroke="#ff9970" stroke-width="3" stroke-linecap="round" aria-hidden="true">${wave}</svg>
 <span class="tag">In production · ${esc(first.status)}</span><div><h2>${esc(first.title)}</h2><p>${esc(first.tags.join(" · "))}</p></div>
 <div>${anchor(first.url, "Open in Notion").replace("<a ", '<a class="primary" ')}</div>
 <div class="next">${next ? esc(next.status) + button(esc(next.title), "project", next.url, "title") : '<a href="#planner">See the planner →</a>'}</div></section>`;
}
function projectList(rows) {
  return rows.length
    ? rows
        .map(
          (
            v,
          ) => `<div class="entry">${badge(v.published ? "Published" : v.status, v.published ? "done" : "")}
 <div class="copy">${button(esc(v.title), "project", v.url, "title")}<p>${esc(v.tags.join(" · "))}${v.date ? " · " + date(v.date) : ""}</p></div>${v.link ? anchor(v.link, "Source") : ""}</div>`,
        )
        .join("")
    : "<p>No projects in this selection.</p>";
}
function projects(q = "") {
  let rows =
    stage === "Published"
      ? items().filter((v) => v.published)
      : stage === "Calendar"
        ? items()
            .filter((v) => v.date && (active(v) || v.published))
            .sort((a, b) => b.date.localeCompare(a.date))
        : stage === "Ideas"
          ? items().filter((v) => active(v) && v.status === "Idea")
          : production();
  return projectList(
    rows.filter((v) => (topic === "All topics" || v.tags.includes(topic)) && match(v.title, q)),
  );
}
function syncMessage() {
  if (!sync.configured)
    return "Local snapshot · Run the credential setup in Terminal to connect Notion.";
  if (sync.error) return esc(sync.error) + " Showing the last snapshot.";
  if (sync.busy || !sync.ready) return "Refreshing Notion…";
  const time = new Date(notion.synced).toLocaleTimeString("en-GB");
  return (
    "Synced at " +
    time +
    " · Every 5 minutes" +
    (notion.partial
      ? " · " + notion.partial + " pages missing or incomplete. Some notes may be cached."
      : "")
  );
}
function plannerView() {
  if (!notion)
    return "<section>Import a private Notion snapshot to see your channel projects.</section>";
  const tags = ["All topics", ...new Set(items().flatMap((v) => v.tags))];
  return `<div class="toolbar">${controls(["Production", "Ideas", "Calendar", "Published"], stage, "stage")}
 ${picker(
   "topic",
   "Filter by topic or type",
   tags.map((t) => [t, t]),
   topic,
 )}<input type="search" placeholder="Find a project" aria-label="Find a project"></div>
 <section><div class="row"><h2>${stage === "Calendar" ? "Publication dates" : stage}</h2>${anchor(notion.planner, "Edit in Notion")}</div>
 <div id="results">${projects()}</div></section><p class="sub">${syncMessage()} ${sync.configured ? button("Sync now", "sync", "", "link") : ""}</p>`;
}
function videos(rows) {
  return rows.length
    ? rows
        .map(
          (
            v,
          ) => `<div class="entry"><div class="copy"><h3>${esc(v.title)}</h3><p>${date(v.date)} · ${esc(v.format)} · ${v.hours == null ? "Incomplete launch data" : fmt(v.hours) + " h in 28 days"}</p></div>
 ${v.action ? badge(v.action, v.action === "Review" ? "review" : "") : ""}
 ${v.ratio != null ? "<b>" + fmt(v.ratio) + "×</b>" : ""}${button("Details →", "detail", v.id, "link")}</div>`,
        )
        .join("")
    : "<p>No matching uploads.</p>";
}
function library(q = "") {
  return videos(data.videos.filter((v) => match(v.title + " " + v.format, q)));
}
function table(headers, rows) {
  if (!rows.length) return "<p>No reported data in this selection.</p>";
  return (
    '<div class="tablebox"><table><thead><tr>' +
    headers.map((h) => "<th>" + esc(h) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows.map((row) => "<tr>" + row.map((c) => "<td>" + esc(c) + "</td>").join("") + "</tr>").join("") +
    "</tbody></table></div>"
  );
}
function readInline(line) {
  const pattern =
    /<mention url="(https:\/\/[^"]+)">([^<]*)<\/mention>|\[([^\]]+)\]\((https:\/\/[^)]+)\)/g;
  let prev = 0,
    out = "";
  for (const m of line.matchAll(pattern)) {
    out += esc(line.slice(prev, m.index)) + anchor(m[1] || m[4], m[2] || m[3]);
    prev = m.index + m[0].length;
  }
  return out + esc(line.slice(prev));
}
function reader(body) {
  return body
    .replace(/<br *\/?>/g, "\n")
    .replace(/<\/?p>/g, "")
    .split(/\x60{3}/)
    .map((part, i) => {
      if (i % 2)
        return part.startsWith("mermaid")
          ? "<p>Open the original in Notion to view this diagram.</p>"
          : "<pre>" + esc(part.replace(/^\w*\n/, "")) + "</pre>";
      return part
        .trim()
        .replace(/<\/?[bi]>/g, "")
        .replace(/\\?\*|\x60/g, "")
        .split(/\n\s*\n/)
        .map((block) => {
          const lines = block.split("\n");
          if (block.startsWith("|") && lines.length >= 2) {
            const cells = lines.map((line) =>
              line
                .split("|")
                .slice(1, -1)
                .map((c) => c.trim()),
            );
            return table(cells[0], cells.slice(2));
          }
          if (block.startsWith("##")) return "<h3>" + readInline(block.replace(/^#+ /, "")) + "</h3>";
          if (block.startsWith("- "))
            return (
              "<ul>" +
              lines.map((line) => "<li>" + readInline(line.replace(/^- /, "")) + "</li>").join("") +
              "</ul>"
            );
          if (block === "---") return "<hr>";
          return "<p>" + lines.map(readInline).join("<br>") + "</p>";
        })
        .join("");
    })
    .join("");
}
function handbook() {
  const docs = notion?.docs;
  if (!docs?.length) return "<section>No handbook snapshot available.</section>";
  const n = Number(location.hash.split("/")[1]) || 0;
  const doc = docs[n] || docs[0];
  return `<div class="docs"><section class="doclist">${docs.map((v, i) => `<a href="#handbook/${i}" ${doc === v ? 'aria-current="page"' : ""}>${esc(v.title)}</a>`).join("")}</section>
 <section class="reader"><div class="row"><h2>${esc(doc.title)}</h2>${anchor(doc.url, "Open in Notion")}</div>${reader(doc.body)}</section></div>`;
}
function timingView() {
  const groups = new Map();
  for (const v of data.videos) {
    if (v.hours == null) continue;
    const group = v.weekday;
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(v.hours);
  }
  const entries = Array.from(groups, ([label, values]) => {
    values.sort((a, b) => a - b);
    return [
      label,
      values.length,
      (values[Math.floor(values.length / 2)] + values[Math.ceil(values.length / 2) - 1]) / 2,
    ];
  }).sort((a, b) => b[2] - a[2]);
  return `<p>Median watch hours in the first 28 days · public uploads with complete launch data · ${esc(data.reports.zone)}</p>
 ${entries.map(([name, n, h]) => `<div class="row"><h3>${esc(name)} <small>· ${n} uploads</small></h3><b>${fmt(h)} h</b></div><div class="track"><div style="width:${(100 * h) / (entries[0][2] || 1)}%"></div></div>`).join("") || "<p>No complete launches yet.</p>"}`;
}
function curve(v) {
  const points = data.reports.curves[v.id];
  if (!points) return "<p>No retention curve available.</p>";
  const top = Math.max(1, ...points.map((p) => p[1]));
  return `<p>Audience retention · peak ${fmt(100 * top)}%</p><svg class="curve" viewBox="0 0 600 150" preserveAspectRatio="none" role="img" aria-label="Lifetime audience retention by elapsed time">
 ${[0, 0.5, 1].map((t) => `<path d="M0 ${146 - (t * 140) / top}h600" stroke="#dcd8f6"/>`).join("")}
 <polyline fill="none" stroke="#5644c8" stroke-width="3" vector-effect="non-scaling-stroke" points="${points.map(([x, y]) => 600 * x + "," + (146 - (y * 140) / top)).join(" ")}"/>
 ${points.map(([x, y]) => `<rect x="${600 * x - 6}" width="6" height="150" fill="transparent"><title>${Math.round(v.duration_s * x)} s · ${fmt(y * 100)}%</title></rect>`).join("")}</svg><div class="row sub"><span>Start</span><span>${fmt(v.duration_s)} seconds</span></div>`;
}
function detail(v) {
  const idea = data.ideas.find((r) => r.id === v.id);
  modal(`<span class="tag">${esc(v.format)} · ${date(v.date)}</span><h2>${esc(v.title)}</h2>
 ${table(["Views", "Hours", "Impressions", "CTR"], [[val(v.views), val(v.lifetime), val(v.impressions), v.ctr == null ? "—" : fmt(v.ctr) + "%"]])}
 <small>Lifetime totals and latest reach snapshot</small>
 ${formatEditor(v)}
 ${curve(v)}
 ${v.hook == null ? "" : `<p>Retention around 0:30 · <b>${fmt(v.hook * 100)}%</b>${v.hookMedian == null ? "" : " vs " + fmt(v.hookMedian * 100) + "% across " + v.hookCount + " peers"}</p>`}
 ${
   v.ratio == null
     ? "<p>No complete 28-day benchmark for this upload.</p>"
     : `<p><b>${fmt(v.hours)} hours</b> in the first 28 days · ${fmt(v.ratio)}× the peer median of ${fmt(v.baseline)} hours.</p>
 <details><summary>Compare ${v.peers} uploads</summary>${data.videos
   .filter((p) => p.id !== v.id && p.group === v.group)
   .map((p) => `<p><b>${fmt(p.hours)} h</b> · ${esc(p.title)}</p>`)
   .join("")}</details>`
 }
 ${idea ? "<h3>" + esc(suggestion(idea)[0]) + "</h3><p>" + esc(suggestion(idea)[1]) + "</p>" : ""}
 ${data.demo ? "<p>Illustrative results from synthetic analytics.</p>" : anchor("https://www.youtube.com/watch?v=" + encodeURIComponent(v.id), "Watch video")}`);
  wireEditor(v);
}
function analytics() {
  const { goals, terms, playback, curves } = data.reports;
  let body = "";
  if (report === "Monetisation")
    body =
      goals
        .map(
          ({ label, value, target }) =>
            `<div class="row"><h3>${esc(label)}</h3><b>${val(value)} / ${fmt(target)}</b></div><div class="track"><div style="width:${Math.max(0, Math.min(100, (100 * value) / target))}%"></div></div>`,
        )
        .join("") +
      "<p>Estimates using the project’s configured targets. Check YouTube Studio for eligibility.</p>";
  if (report === "Formats") body = formatsView();
  if (report === "Timing") body = timingView();
  if (report === "Playback")
    body =
      "<p>Public videos · 28 days ending " +
      date(data.end) +
      "</p>" +
      table(
        ["Location", "Views", "Watch hours"],
        playback.map((r) => [r.location, val(r.views), val(r.hours)]),
      );
  if (report === "Search")
    body = terms.length
      ? "<p>Reported channel queries · " +
        date(terms[0].first_day) +
        " – " +
        date(terms[0].last_day) +
        "</p>" +
        table(
          ["Search term", "Views", "Minutes"],
          terms.map((r) => [r.term, val(r.views), val(r.minutes)]),
        )
      : "<p>No ranked search queries available. Search terms require a collected channel window.</p>";
  if (report === "Retention") {
    const choices = data.videos.filter((v) => curves[v.id]);
    body = choices.length
      ? picker(
          "video",
          "Select a video",
          choices.map((v) => [v.id, v.title]),
          choices[0].id,
        ) +
        '<div id="curve">' +
        curve(choices[0]) +
        "</div>"
      : "No retention curves available.";
  }
  return `<div class="toolbar">${controls(["Formats", "Timing", "Monetisation", "Retention", "Playback", "Search"], report, "report")}</div><section class="report"><div class="row"><h2>${report === "Timing" ? "Upload timing" : report}</h2><a href="#library">All videos →</a></div>${body}</section>`;
}
function home() {
  const ideas = items().filter((v) => active(v) && v.status === "Idea");
  return `<div class="hero">${projectFocus()}${data ? chart() : "<section>Channel data unavailable.</section>"}</div>
 <div class="pair"><div><div class="row"><h2>Idea board</h2><a href="#planner/ideas">All ideas (${ideas.length}) →</a></div><section class="list">${projectList(ideas.slice(0, 3))}</section></div>
 <div><div class="row"><h2>${data?.demo ? "Demo uploads" : "Recent uploads"}</h2><a href="#library">Library →</a></div><section class="list">${data ? videos(data.videos.slice(0, 3)) : "No analytics"}</section></div></div>`;
}
function render() {
  const page = route();
  $("nav").innerHTML = Object.entries(routes)
    .map(
      ([name, path]) =>
        `<a href="#${name.toLowerCase()}" ${page === name ? 'aria-current="page"' : ""}><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${path}"/></svg>${name}</a>`,
    )
    .join("");
  $("#sources").innerHTML = sources();
  const isDoc = ["Planner", "Handbook"].includes(page);
  const sub =
    page === "Home"
      ? stamp() + " · " + channel()
      : page === "Status"
        ? "How current each data source is"
        : isDoc
          ? stamp()
          : channel();
  const body =
    page === "Home"
      ? home()
      : page === "Planner"
        ? plannerView()
        : page === "Handbook"
          ? handbook()
          : page === "Status"
            ? statusView()
            : !data
            ? "<section>Analytics unavailable. Check the database and reload.</section>"
            : page === "Analytics"
              ? analytics()
              : page === "Library"
                ? `<div class="toolbar"><input type="search" placeholder="Find a video or format" aria-label="Find a video or format"></div><section class="list" id="results">${library()}</section>`
                : opportunities();
  document.title = page + " · Razorwave Studio";
  $("main").innerHTML =
    `<div class="row"><div><h1>${page === "Home" ? "Channel overview" : page}</h1><p>${sub}</p></div>${page === "Home" && data ? controls(Object.keys(data.periods).map(Number), days, "days") : ""}</div>${body}`;
}
async function post(path, body) {
  return fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Studio": "planner" },
    body: JSON.stringify(body),
  });
}
async function reloadNotion(force = false) {
  const [fresh, state] = await Promise.all([read("notion"), read("sync")]);
  const changed = fresh?.synced !== notion?.synced || JSON.stringify(state) !== JSON.stringify(sync);
  if (!force && (!changed || $("dialog").open || $("input[type=search]")?.value)) return;
  notion = fresh;
  sync = state;
  if (data && (fresh?.synced !== data.strategy.synced || force)) {
    try {
      installChannel(await read("channel"));
    } catch {
      /* Keep the last available analytics. */
    }
  }
  if (force || ["Planner", "Handbook", "Home", "Opportunities"].includes(route())) render();
}
function editProject(v) {
  modal(`<h2>Edit Notion project</h2><form id="projectEdit">
 <label>Title<input name="title" maxlength="2000" required value="${esc(v.title)}"></label>
 <label>Status ${picker(
   "stage",
   "Status",
   sync.stages.map((s) => [s, s]),
   v.status,
 )}</label>
 <p>Saving changes the original Notion record. Published is a separate checkbox.</p>
 <p role="alert"></p><button class="primary">Save to Notion</button></form>`);
  const form = $("#projectEdit");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const submit = form.querySelector("button");
    const message = form.querySelector("[role=alert]");
    submit.disabled = true;
    message.textContent = "Saving…";
    try {
      const r = await post("project", {
        id: v.id,
        edited: v.edited,
        status: form.querySelector("select").value,
        title: form.elements.title.value,
      });
      if (!r.ok) {
        message.textContent =
          {
            409: "The record changed. Close this window and reopen after sync.",
            403: "Check Update content access for this connection.",
            400: "Check the title and status.",
          }[r.status] || "Could not confirm this change. Check Notion before retrying.";
        submit.disabled = r.status === 409;
        return;
      }
      if (form.isConnected) $("dialog").close();
      await reloadNotion(true);
    } catch {
      message.textContent = "Could not confirm the update. Check Notion before retrying.";
      submit.disabled = false;
    }
  };
}
document.addEventListener("click", (e) => {
  const { action, id } = e.target.dataset;
  if (!action) return;
  if (action === "refreshYoutube") {
    e.target.disabled = true;
    post("refresh", {})
      .then((r) => {
        if (r.status !== 202 && r.status !== 409) throw Error();
        return loadHealth();
      })
      .catch(() => {
        e.target.textContent = "Retry refresh";
        e.target.disabled = false;
      });
    return;
  }
  if (action === "sync") {
    e.target.disabled = true;
    post("sync", {})
      .then((r) => {
        if (!r.ok) throw Error();
        e.target.textContent = "Refresh requested";
        setTimeout(() => reloadNotion(true).then(loadHealth).catch(() => {}), 2000);
      })
      .catch(() => {
        e.target.textContent = "Retry sync";
        e.target.disabled = false;
      });
    return;
  }
  if (action === "editProject") return editProject(items().find((v) => v.url === id));
  if (action === "project") {
    const v = items().find((row) => row.url === id);
    return modal(`<span class="tag">${esc(v.status)} · ${esc(v.tags.join(" · "))}</span>
      <h2>${esc(v.title)}</h2><div class="reader">${v.body ? reader(v.body) : "<p>No notes in this snapshot.</p>"}</div>
      <div class="actions">${sync.ready && v.id && v.edited && !v.archive && !v.published ? button("Edit project", "editProject", v.url, "primary") : ""}${anchor(v.url, "Open in Notion")}</div>`);
  }
  if (action === "detail") return detail(data.videos.find((v) => v.id === id));
  if (action === "days") days = Number(id);
  if (action === "opTab") {
    location.hash = "opportunities/" + id.toLowerCase().replaceAll(" ", "-");
    return;
  }
  if (action === "addPitch") return addPitch(data.strategy.pitches[Number(id)]);
  if (action === "copyPitch") {
    const p = data.strategy.pitches[Number(id)];
    navigator.clipboard
      .writeText(p.title + "\n" + p.reason)
      .then(() => (e.target.textContent = "Copied"))
      .catch(() => (e.target.textContent = "Select text to copy"));
    return;
  }
  if (action === "stage") {
    location.hash = "planner/" + id.toLowerCase();
    return;
  }
  if (action === "report") {
    location.hash = "analytics/" + id.toLowerCase();
    return;
  }
  render();
});
document.addEventListener("change", (e) => {
  const { id, value } = e.target;
  if (id === "formatMetric") {
    formatMetric = value;
    render();
    return;
  }
  if (id === "video") $("#curve").innerHTML = curve(data.videos.find((v) => v.id === value));
  if (id === "topic") {
    topic = value;
    $("#results").innerHTML = projects($("input").value);
  }
  if (id === "metric") {
    metric = value;
    render();
  }
});
document.addEventListener("input", (e) => {
  if (e.target.type === "search")
    $("#results").innerHTML = route() === "Library" ? library(e.target.value) : projects(e.target.value);
});
function navigate() {
  $("dialog").close();
  const tab = location.hash.split("/")[1];
  opportunityTab =
    opportunityTabs.find((x) => x.toLowerCase().replaceAll(" ", "-") === tab) || opportunityTabs[0];
  stage =
    ["Production", "Ideas", "Calendar", "Published"].find((s) => s.toLowerCase() === tab) ||
    "Production";
  report =
    ["Formats", "Timing", "Monetisation", "Retention", "Playback", "Search"].find(
      (s) => s.toLowerCase() === tab,
    ) || "Formats";
  topic = "All topics";
  render();
  if (route() === "Status") loadHealth();
  window.scrollTo(0, 0);
}
async function read(name) {
  const r = await fetch("/api/" + name);
  if (!r.ok) throw Error(name);
  return r.json();
}
function installChannel(fresh) {
  data = fresh;
  const byId = new Map(data.reports.timing.map((row) => [row.video_id, row]));
  data.videos.forEach((v) => Object.assign(v, byId.get(v.id)));
}
Promise.allSettled([read("channel"), read("notion"), read("sync")]).then(([c, n, state]) => {
  sync = state.value || {};
  setInterval(() => reloadNotion().catch(() => {}), 15000);
  setInterval(loadHealth, 300000);
  data = c.value;
  notion = n.value;
  if (data) {
    days = data.periods[28] ? 28 : Number(Object.keys(data.periods)[0]);
    installChannel(data);
  }
  window.addEventListener("hashchange", navigate);
  navigate();
  if (route() !== "Status") loadHealth();
});
