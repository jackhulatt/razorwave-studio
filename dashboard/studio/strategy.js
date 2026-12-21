"use strict";
const opportunityTabs = ["Your ideas", "New ideas", "Follow-ups", "Video health"];
let opportunityTab = "Your ideas",
  formatMetric = "hours";
const metrics = {
  hours: ["Watch hours", " h"],
  views28: ["Views", ""],
  engaged28: ["Engaged views", ""],
  gained28: ["Subscribers gained", ""],
  perK: ["Subscribers per 1,000 views", ""],
  viewed28: ["Average percentage viewed", "%"],
  ctr: ["Click-through rate", "%"],
  efficiency: ["Watch hours per production hour", "×"],
};
function evidenceRows(rows) {
  return rows
    .map((r) => {
      const ranked = r.score != null;
      return `<details class="candidate"><summary>
 <span>${esc(r.title)}<small>${esc(r.format)} · ${r.sample} comparable uploads</small></span>
 ${ranked ? `<b>${r.score} <small>/ ${r.possible}</small></b>` : badge("Explore")}</summary>
 ${
   ranked
     ? `<p>${Object.entries(r.signals)
         .map(([name, n]) => name + " +" + n)
         .join(" · ")}</p>
 <p>The format typically earned <b>${fmt(r.typical)} hours</b> in 28 days against ${fmt(r.baseline)} hours across WoWS uploads of the same content type.</p>`
     : "<p>Test a short version before committing to a full edit. Experimental formats and thin samples stay unranked.</p>"
 }
 ${
   r.matches.length
     ? table(
         ["Reported query", "Views"],
         r.matches.map((t) => [t.term, t.views]),
       )
     : data.reports.terms.length
       ? "<p>No matching query in the reported sample.</p>"
       : ""
 }
 ${r.covered.length ? `<h3>Related uploads</h3>${videos(data.videos.filter((v) => r.covered.includes(v.id)))}` : "<p>No matching subject in public titles.</p>"}
 <div class="actions">${button("View project", "project", r.url, "primary")} ${anchor(r.url, "Notion")}</div></details>`;
    })
    .join("");
}
function ideasView() {
  const { ranked, experiments } = data.strategy;
  const last = data.reports.terms[0];
  if (!ranked.length && !experiments.length)
    return "<section>No open ideas in the current Notion snapshot.</section>";
  return `<section class="ranking"><div class="row"><h2>Ideas with a track record</h2><a href="#planner/ideas">Idea board →</a></div>
 <p>${last ? "Search sample · " + date(last.first_day) + " – " + date(last.last_day) : "No search sample available. Scores use 65 possible points."}
 Equal scores share priority.</p>
 ${ranked.length ? evidenceRows(ranked) : "<p>No formats have enough history yet.</p>"}
 <details class="explain"><summary>How scoring works</summary>
 <p>Format · up to 50 points. Divide the format’s median 28-day watch hours by the WoWS median for the same content type, then multiply by 25. Three complete uploads are required.</p>
 <p>Coverage · 15 points for a topic missing from public titles. Title matches can miss alternative spellings.</p>
 <p>Search · up to 35 points for the topic’s share of views from the latest reported channel queries. Hidden terms limit coverage. These are ranking rules, not forecasts.</p></details></section>
 ${experiments.length ? `<section class="ranking"><h2>Creative experiments</h2><p>New formats and ideas with limited history.</p>${evidenceRows(experiments)}</section>` : ""}`;
}
function pitchView() {
  const rows = data.strategy.pitches;
  if (!rows.length)
    return '<section>No uncovered search topics or fresh guide pairings yet. Check the <a href="#analytics/search">Search report</a>.</section>';
  return rows
    .map(
      (
        p,
      ) => `<section class="pitch"><span class="tag">${esc(p.source)}</span><h2>${esc(p.title)}</h2><p>${esc(p.reason)}</p>
 ${p.ids.length ? videos(p.ids.map((id) => data.videos.find((v) => v.id === id))) : '<a href="#analytics/search">Inspect queries →</a>'}
 <div class="actions">${button("Add to Notion", "addPitch", String(rows.indexOf(p)), "primary")} ${button("Copy pitch", "copyPitch", String(rows.indexOf(p)))} <a href="#planner/ideas">Check planner →</a></div></section>`,
    )
    .join("");
}
function opportunities() {
  let content;
  if (opportunityTab === "Your ideas") content = ideasView();
  else if (opportunityTab === "New ideas") content = pitchView();
  else {
    const follow = opportunityTab === "Follow-ups";
    const rows = data.ideas
      .filter((v) => v.action === (follow ? "Follow-up" : "Review"))
      .sort((a, b) => (follow ? b.ratio - a.ratio : a.ratio - b.ratio));
    content = `<section><h2>${follow ? "Above the format median" : "Uploads to review"}</h2><p>${follow ? "At least 1.5×" : "At most 0.6×"} typical 28-day watch hours · select an upload for evidence.</p>${videos(rows)}</section>${method}`;
  }
  return `<div class="toolbar">${controls(opportunityTabs, opportunityTab, "opTab")}</div>
 ${data.demo ? '<p class="demoNotice">Demo analytics · The planner is real. Scores and suggestions illustrate how the rules work.</p>' : ""}${content}`;
}
function formatsView() {
  const groups = new Map();
  for (const v of data.videos) {
    if (v[formatMetric] == null) continue;
    if (!groups.has(v.format)) groups.set(v.format, []);
    groups.get(v.format).push(v);
  }
  const [label, unit] = metrics[formatMetric];
  const entries = Array.from(groups, ([name, rows]) => {
    rows.sort((a, b) => b[formatMetric] - a[formatMetric]);
    const mid = (rows.length - 1) / 2;
    return {
      name,
      rows,
      value: (rows[Math.floor(mid)][formatMetric] + rows[Math.ceil(mid)][formatMetric]) / 2,
    };
  }).sort((a, b) => b.value - a.value);
  const desc =
    formatMetric === "ctr"
      ? "Latest available reach snapshot per public upload. Snapshot dates may vary."
      : "First 28 days · public uploads with complete data for this metric.";
  return `<div class="row">${picker(
    "formatMetric",
    "Format metric",
    Object.entries(metrics).map(([id, [text]]) => [id, text]),
    formatMetric,
  )} <span class="sub">Median per upload</span></div><p>${desc}</p>
 ${formatMetric === "efficiency" ? "<p>Enter your time in a video’s details under Format and production time. Uploads without hours are excluded.</p>" : ""}
 ${
   entries
     .map(
       (
         g,
       ) => `<details class="formatGroup"><summary><span>${esc(g.name)} <small>· ${g.rows.length} upload${g.rows.length === 1 ? "" : "s"}</small></span><b>${fmt(g.value)}${unit}</b>
 <span class="track"><span style="width:${(100 * g.value) / (entries[0].value || 1)}%"></span></span></summary>
 ${g.rows.map((v) => `<div class="entry"><div class="copy"><h3>${esc(v.title)}</h3><p>${date(v.date)}${v.override ? " · Manual format" : ""}</p></div><b>${fmt(v[formatMetric])}${unit}</b>${button("Details →", "detail", v.id, "link")}</div>`).join("")}</details>`,
     )
     .join("") || "<p>No qualifying uploads yet.</p>"
 }
 <details><summary>How are formats calculated?</summary><p>Studio starts with the catalogue’s title and content-type rules. Change a format from video details. The chart uses the middle value for ${esc(label.toLowerCase())}, averaging the middle two for even groups. Each bar is relative to the leading median.</p><p>Rates are calculated per video before taking the median. Percentage viewed is weighted by daily views. Production return divides 28-day watch hours by the hours you enter. Check small samples before drawing conclusions.</p></details>`;
}
function formatEditor(v) {
  const options = [
    ["", "Automatic · " + (data.formats[v.auto] || "Other")],
    ...Object.entries(data.formats),
  ];
  return `<details class="override"><summary>Format and production time${v.override ? " · Manual" : ""}</summary>
 <form id="formatEdit"><label>Format ${picker("overrideFormat", "Video format", options, v.override || "")}</label>
 <label>Production hours<input name="hours" type="number" min="0.01" step="0.01" max="10000" placeholder="Unknown" value="${v.effort ?? ""}"></label>
 <p class="sub">Studio only · ${data.demo ? "demo" : "channel"} catalogue. Choose Automatic and clear hours to reset.</p>
 <button class="primary">Save changes</button><p role="status"></p></form></details>`;
}
function wireEditor(v) {
  const form = $("#formatEdit");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const submit = form.querySelector("button"),
      message = form.querySelector("[role=status]");
    submit.disabled = true;
    try {
      const r = await post("format", {
        id: v.id,
        format: $("#overrideFormat").value || null,
        effort: form.elements.hours.valueAsNumber || null,
        demo: data.demo,
      });
      if (!r.ok) throw Error();
      const fresh = await read("channel");
      const query = $("input[type=search]")?.value;
      installChannel(fresh);
      if (form.isConnected) $("dialog").close();
      render();
      if (route() === "Library" && query) {
        $("input[type=search]").value = query;
        $("#results").innerHTML = library(query);
      }
    } catch {
      message.textContent = "Could not confirm the update. Reload and check the format.";
      submit.disabled = false;
    }
  };
}

function addPitch(pitch) {
  if (!sync.ready) {
    modal(
      `<h2>Notion connection required</h2><p>${syncMessage()}</p><a href="#planner">Check planner →</a>`,
    );
    return;
  }
  const topics = [["", "No topic"], ...sync.topics.map((t) => [t, t])];
  modal(`<span class="tag">Notion · Ideas · Video</span><h2>Add to idea board</h2>
    <form id="addPitch">
    <label>Working title<input name="title" required maxlength="2000" value="${esc(pitch.title)}"></label>
    <label>Topic ${picker("pitchTopic", "Topic", topics, "")}</label>
    <label>Notes<textarea name="notes" maxlength="2000" placeholder="Optional production notes">${data.demo ? "" : esc(pitch.reason)}</textarea></label>
    <p class="sub">${data.demo ? "This pitch uses demo analytics. The figures have been left out of the notes. " : ""}Saving creates a real, unpublished video idea in Notion.</p>
    <p role="alert"></p>
    <div class="actions"><button class="primary" type="submit">Save to Notion</button>
    <button type="button" id="cancelPitch">Cancel</button></div></form>`);
  const form = $("#addPitch");
  $("#cancelPitch").onclick = () => $("dialog").close();
  const save = form.querySelector("[type=submit]");
  const message = form.querySelector("[role=alert]");
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (save.disabled) return;
    const title = form.elements.title.value.trim();
    if (!title) {
      message.textContent = "Enter a title.";
      return;
    }
    save.disabled = true;
    message.textContent = "Checking the idea board…";
    try {
      const response = await post("idea", {
        title,
        topic: $("#pitchTopic").value,
        notes: form.elements.notes.value,
      });
      if (response.status === 409) {
        const result = await response.json();
        message.innerHTML = "That title already exists. " + anchor(result.url, "View in Notion");
        save.disabled = false;
        return;
      }
      if (response.status === 403) {
        message.innerHTML =
          'Enable Insert content for Razorwave Studio in the <a href="https://app.notion.com/developers/connections" target="_blank" rel="noopener noreferrer">Notion developer portal ↗</a>, then retry.';
        save.disabled = false;
        return;
      }
      if (!response.ok) throw Error();
      const result = await response.json();
      if (form.isConnected)
        modal(`<h2>Added to your idea board</h2><p>${esc(title)}</p>
        <div class="actions"><a href="#planner/ideas">View ideas →</a>${anchor(result.url, "Open in Notion")}</div>`);
      await reloadNotion(true);
    } catch {
      message.textContent = "Couldn’t confirm the save. Check your Notion board before retrying.";
    }
  };
}
