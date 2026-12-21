"use strict";
const data = JSON.parse($("#data").textContent);
const key = "razorwave-brief-v1-" + (data.demo ? "demo" : "channel");
const pages = ["Briefing", "Opportunities", "Library", "Planner"];
const stages = [
  "Idea",
  "Research",
  "Scripting",
  "Recording",
  "Editing",
  "Scheduled",
  "Published",
  "Review",
];
let page = 0,
  days = data.periods[28] ? 28 : Number(Object.keys(data.periods)[0]);
let metric = "hours",
  filter = "Open",
  saved = {},
  persistent = true;
try {
  saved = JSON.parse(localStorage.getItem(key) || "{}");
} catch {
  persistent = false;
}
$("#source").textContent = data.demo ? "Synthetic data" : "Channel snapshot";

function commit() {
  try {
    localStorage.setItem(key, JSON.stringify(saved));
  } catch {
    persistent = false;
  }
  $("dialog").close();
  render();
}
function feature(v) {
  if (!v)
    return '<section class="feature"><h2>No open suggestions</h2><p>Check your planner or browse the library for videos to revisit.</p></section>';
  const [heading, body] = suggestion(v);
  return `<section class="feature"><span class="tag">Latest opportunity · ${v.action}</span>
    <h2>${esc(heading)}</h2><p>${esc(v.title)} recorded <b class="number">${fmt(v.ratio)}×</b> the median watch time for its format in the first 28 days.</p>
    <p>${esc(body)}</p><div class="actions">${button("+ Add to planner", "plan", v.id, "primary")}${button("See evidence →", "detail", v.id, "link")}</div></section>`;
}
function list(rows, library = false) {
  if (!rows.length) return "<section>No matching videos.</section>";
  return (
    '<section class="list">' +
    rows
      .map(
        (v) => `<div class="item">
    <span class="badge ${v.action === "Review" ? "review" : ""}">${library ? date(v.date) : v.action}</span>
    <div class="copy"><h3>${esc(v.title)}</h3><p>${library ? esc(v.format) : date(v.date)} · ${v.hours == null ? "Incomplete first 28 days" : fmt(v.hours) + " watch hours in 28 days"}</p></div>
    <b>${v.ratio == null ? "—" : fmt(v.ratio) + "× median"}</b>
    ${button("Details →", "detail", v.id, "link")}</div>`,
      )
      .join("") +
    "</section>"
  );
}
function planner() {
  const rows = Object.entries(saved).filter(([, v]) => v.stage);
  return `<div class="actions">${button("+ New idea", "plan", "", "primary")}${rows.length ? button("Export plan", "export") : ""}</div>
    <p>Saved in this browser for this file. Export a copy before moving devices.</p>
    ${
      rows.length
        ? rows
            .map(
              ([id, v]) => `<section><div class="row"><span class="badge">${esc(v.stage)}</span>
    ${button("Edit", "plan", id)}</div><h3>${esc(v.title)}</h3><p style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(v.notes)}</p></section>`,
            )
            .join("")
        : "<section>Add a suggestion or start with your own idea.</section>"
    }`;
}
function render() {
  $("nav").innerHTML = pages
    .map(
      (p, i) =>
        `<button data-action="page" data-id="${i}" ${page === i ? 'aria-current="page"' : ""}>${p}</button>`,
    )
    .join("");
  const open = data.ideas.filter((v) => !saved[v.id]);
  let html = `<div class="row"><div><h1>${page ? pages[page] : "Content briefing"}</h1>
    <p>Through ${date(data.end)} · ${data.videos.length} public videos</p></div>
    ${page === 0 ? controls(Object.keys(data.periods).map(Number), days, "days") : ""}</div>`;
  if (!persistent) html += '<p role="alert">Storage unavailable. Export your plan before closing.</p>';
  if (page === 0)
    html += `<div class="grid">${feature(open[0])}${chart()}</div>
    <div class="row"><h2>Also worth a look</h2>${button("All opportunities (" + open.length + ") →", "page", 1, "link")}</div>
    ${open.length > 1 ? list(open.slice(1, 4)) : "<p>No more open suggestions.</p>"}${method}`;
  if (page === 1)
    html += `<div class="actions">${controls(["Open", "Follow-up", "Review", "Dismissed"], filter, "filter")}</div>
    ${list(filter === "Dismissed" ? data.ideas.filter((v) => saved[v.id]?.dismissed) : open.filter((v) => filter === "Open" || v.action === filter))}${method}`;
  if (page === 2)
    html +=
      '<input type="search" placeholder="Search videos or formats" aria-label="Search videos or formats"><div id="results">' +
      list(data.videos, true) +
      "</div>" +
      method;
  if (page === 3) html += planner();
  $("main").innerHTML = html;
}
function detail(v) {
  const max = Math.max(v.hours, v.baseline);
  modal(`<span class="tag">${esc(v.format)} · ${date(v.date)}</span><h2>${esc(v.title)}</h2>
    ${
      v.ratio != null
        ? `<div class="bars">First 28 days · ${fmt(v.hours)} hours<div style="width:${(100 * v.hours) / max}%"></div>
    Median of ${v.peers} comparable videos · ${fmt(v.baseline)} hours<div style="width:${(100 * v.baseline) / max}%"></div></div>
    <p>${fmt(v.ratio)}× the median for the same game, format and content type. ${v.peers < 6 ? "Small sample." : ""}</p>`
        : "<p>Insufficient daily data or comparable uploads for a reliable baseline.</p>"
    }
    ${v.hookMedian == null ? "" : `<p>Lifetime retention around 0:30 was <b>${fmt(v.hook * 100)}%</b>. The median across ${v.hookCount} comparable uploads was ${fmt(v.hookMedian * 100)}%.</p>`}
    ${
      v.peers
        ? `<details><summary>Compare ${v.peers} uploads</summary>${data.videos
            .filter((r) => r.id !== v.id && r.group === v.group)
            .sort((a, b) => b.hours - a.hours)
            .map((r) => `<p><b>${fmt(r.hours)} h</b> · ${esc(r.title)} · ${date(r.date)}</p>`)
            .join("")}</details>`
        : ""
    }
    ${v.action ? "<h3>" + esc(suggestion(v)[0]) + "</h3><p>" + esc(suggestion(v)[1]) + "</p>" : ""}
    <div class="actions">${button(saved[v.id]?.stage ? "Edit plan" : "+ Add to planner", "plan", v.id, "primary")}
    ${v.action && !saved[v.id]?.stage ? button(saved[v.id] ? "Restore" : "Dismiss", saved[v.id] ? "remove" : "dismiss", v.id) : ""}</div>`);
}
function plan(id, v) {
  const draft = saved[id];
  const idea = v?.action ? suggestion(v) : null;
  const title = draft?.title || (idea ? idea[0] + " — " : "") + (v?.title || "");
  modal(`<h2>${draft?.stage ? "Edit plan" : "Add to planner"}</h2><form id="edit">
    <label>Working title<input required name="title" value="${esc(title)}"></label>
    <label>Stage <select name="stage">${stages.map((s) => `<option ${s === draft?.stage ? "selected" : ""}>${s}</option>`).join("")}</select></label>
    <label>Notes<textarea name="notes">${esc(draft?.notes ?? idea?.[1] ?? "")}</textarea></label>
    <button class="primary">Save idea</button></form>
    ${draft?.stage ? button("Remove from planner", "remove", id, "link") : ""}`);
  $("#edit").onsubmit = (e) => {
    e.preventDefault();
    const item = Object.fromEntries(new FormData(e.target));
    if (!item.title.trim()) return;
    saved[id || "custom-" + crypto.randomUUID()] = item;
    commit();
  };
}
document.addEventListener("click", (e) => {
  const { action, id } = e.target.dataset;
  if (!action) return;
  const video = data.ideas.find((v) => v.id === id) || data.videos.find((v) => v.id === id);
  switch (action) {
    case "page":
      page = Number(id);
      filter = "Open";
      window.scrollTo(0, 0);
      break;
    case "days":
      days = Number(id);
      break;
    case "filter":
      filter = id;
      break;
    case "detail":
      return detail(video);
    case "plan":
      return plan(id, video);
    case "remove":
      delete saved[id];
      return commit();
    case "dismiss":
      saved[id] = { dismissed: true };
      return commit();
    case "export": {
      const link = document.createElement("a");
      const text = Object.values(saved)
        .filter((v) => v.stage)
        .map((v) => "[" + v.stage + "] " + v.title + "\n" + v.notes)
        .join("\n\n");
      link.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
      link.download = "razorwave-plan.txt";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      return;
    }
  }
  render();
});
document.addEventListener("change", (e) => {
  if (e.target.id === "metric") {
    metric = e.target.value;
    render();
  }
});
document.addEventListener("input", (e) => {
  if (e.target.type === "search")
    $("#results").innerHTML = list(
      data.videos.filter((v) =>
        (v.title + " " + v.format).toLowerCase().includes(e.target.value.toLowerCase()),
      ),
      true,
    );
});
render();
