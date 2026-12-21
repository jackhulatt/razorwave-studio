"use strict";
const opportunityTabs = ["Your ideas", "New ideas", "Follow-ups", "Video health"];
let opportunityTab = "Your ideas";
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
    return '<section>No uncovered search topics or fresh guide pairings yet. Check <a href="#analytics/search">Analytics → Search</a>.</section>';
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
  return `<div id="evidenceHealth" class="note">${evidenceHealth()}</div>
 <div class="toolbar">${controls(opportunityTabs, opportunityTab, "opTab")}</div>
 ${data.demo ? '<p class="demoNotice">Demo analytics · The planner is real. Scores and suggestions illustrate how the rules work.</p>' : ""}${content}`;
}
function formatEditor(v) {
  const options = [
    ["", "Automatic · " + (data.formats[v.auto] || "Other")],
    ...Object.entries(data.formats),
  ];
  return `<details class="override"><summary>Format and production time${v.override ? " · Manual" : ""}</summary>
 <form id="formatEdit"><label>Format ${picker("overrideFormat", "Video format", options, v.override || "")}</label>
 <label>Production hours<input name="hours" type="number" min="0.01" step="0.01" max="10000" placeholder="Unknown" value="${v.effort ?? ""}"></label>
 <p class="sub">Used by Studio and Analytics · ${data.demo ? "demo" : "channel"} catalogue. Choose Automatic and clear hours to reset.</p>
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

// Catalogue: every public video, its format and production hours, set by hand in one place.
const catalogueTabs = ["To review", "All", "Set by hand"];
let catalogueTab = catalogueTabs[0];
const KINDS = { long: "Upload", live: "Stream", short: "Short" };
const typeMismatch = (v) => v.override && (v.kind === "short") !== (v.code === "short");
const toReview = (v) => !v.override && v.kind !== "short" && (v.auto === "other" || data.suggestions?.[v.id]);
function suggestionCell(v) {
  const s = !v.override && data.suggestions?.[v.id];
  if (!s) return "";
  return `<b>${esc(data.formats[s.format])}</b><small>Like “${esc(s.like)}”</small>${button("Use", "acceptFormat", v.id)}`;
}
function catalogueRows(q = "") {
  const rows = data.videos.filter(
    (v) =>
      (catalogueTab === "All" ||
        (catalogueTab === "Set by hand" ? v.override || v.effort != null : toReview(v))) &&
      match(v.title + " " + v.format + " " + KINDS[v.kind], q),
  );
  if (!rows.length) return "<p>No videos in this selection.</p>";
  return `<div class="tablebox"><table class="catalogue"><thead><tr><th>Video</th><th>Type</th><th>Format</th><th>Production hours</th><th>Suggested</th></tr></thead><tbody>${rows
    .map(
      (v) => `<tr data-video="${esc(v.id)}"><td><button class="title" data-action="detail" data-id="${esc(v.id)}">${esc(v.title)}</button><small>${date(v.date)}</small></td>
 <td>${KINDS[v.kind] || "—"}<small class="typeNote">${typeMismatch(v) ? "Short format and source type differ" : ""}</small></td>
 <td><select aria-label="Format for ${esc(v.title)}">${[["", "Automatic · " + (data.formats[v.auto] || "Other")], ...Object.entries(data.formats)]
   .map(([k, label]) => `<option value="${esc(k)}" ${k === (v.override || "") ? "selected" : ""}>${esc(label)}</option>`)
   .join("")}</select><small role="status"></small></td>
 <td><input type="number" min="0.01" step="0.01" max="10000" placeholder="Unknown" aria-label="Production hours for ${esc(v.title)}" value="${v.effort ?? ""}"></td>
 <td class="suggested">${suggestionCell(v)}</td></tr>`,
    )
    .join("")}</tbody></table></div>`;
}
function catalogueCounts() {
  const manual = data.videos.filter((v) => v.override || v.effort != null).length;
  const effort = data.videos.filter((v) => v.effort != null).length;
  return data.videos.filter(toReview).length + " to review · " + manual + " set by hand · " +
    effort + "/" + data.videos.length + " with hours · " + data.videos.filter(typeMismatch).length + " type differences";
}
function catalogue() {
  return `<div class="toolbar"><input type="search" placeholder="Find a video or format" aria-label="Find a video or format">${controls(catalogueTabs, catalogueTab, "catTab")}${button("Use all", "acceptAll")}<span id="batchStatus" role="status"></span></div>
 <p class="note"><span id="catalogueCounts">${catalogueCounts()}</span>. Automatic formats come from title rules. Set one video in a series by hand and Studio suggests the same format for uploads with similar titles. Changes save as you go and apply to Studio and Analytics.</p>
 <section id="results">${catalogueRows()}</section>`;
}
let catalogueRefresh, catalogueBatch = false, catalogueVersion = 0;
const cataloguePending = new Set();

function visibleSuggestions() {
  return Array.from(document.querySelectorAll(".catalogue tr[data-video]")).filter((row) => {
    const id = row.dataset.video;
    return data.suggestions?.[id] && !cataloguePending.has(id) && !row.querySelector("select").value &&
      row.querySelector('[data-action="acceptFormat"]');
  });
}
function updateCatalogueActions() {
  const all = $('[data-action="acceptAll"]');
  if (!all) return;
  const count = visibleSuggestions().length;
  all.hidden = !count;
  all.disabled = catalogueBatch || cataloguePending.size > 0;
  all.textContent = "Use all " + count + " visible";
  $("#catalogueCounts").textContent = catalogueCounts();
}
function refreshSuggestions() {
  const version = catalogueVersion;
  clearTimeout(catalogueRefresh);
  catalogueRefresh = setTimeout(async () => {
    try {
      const fresh = await read("channel");
      if (version !== catalogueVersion || cataloguePending.size || catalogueBatch) return;
      installChannel(fresh);
      if (route() !== "Catalogue") return;
      const videos = new Map(data.videos.map((v) => [v.id, v]));
      document.querySelectorAll(".catalogue tr[data-video]").forEach((tr) => {
        const v = videos.get(tr.dataset.video);
        tr.querySelector(".suggested").innerHTML = v ? suggestionCell(v) : "";
      });
      updateCatalogueActions();
    } catch {
      /* Keep the current suggestions. */
    }
  }, 1500);
}
async function saveCatalogue(row, suggestion = false) {
  const id = row.dataset.video,
    v = data.videos.find((x) => x.id === id),
    select = row.querySelector("select"),
    input = row.querySelector("input"),
    hours = input.value === "" ? null : input.valueAsNumber,
    status = row.querySelector("[role=status]"),
    code = suggestion ? data.suggestions?.[id]?.format : select.value;
  if (!v || cataloguePending.has(id)) return false;
  if (suggestion && (!code || v.override || select.value)) {
    status.textContent = "Format changed · reload to check";
    return false;
  }
  if (input.validity.badInput || (hours !== null && !(hours > 0 && hours <= 10000))) {
    status.textContent = "Not saved · check the hours";
    return false;
  }
  cataloguePending.add(id);
  catalogueVersion++;
  select.disabled = input.disabled = true;
  status.textContent = "Saving…";
  updateCatalogueActions();
  try {
    const edit = { id, format: code || null, effort: hours, demo: data.demo };
    if (suggestion) edit.suggestion = true;
    const r = await post("format", edit);
    if (r.status === 409) {
      status.textContent = "Changed elsewhere · reload to check";
      return false;
    }
    if (!r.ok) throw Error();
    Object.assign(v, {
      override: code || null,
      code: code || v.auto,
      format: data.formats[code || v.auto] || "Other",
      effort: hours,
    });
    if (data.suggestions) delete data.suggestions[id];
    select.value = code;
    row.querySelector(".typeNote").textContent = typeMismatch(v) ? "Short format and source type differ" : "";
    row.querySelector(".suggested").innerHTML = "";
    status.textContent = "Saved";
    return true;
  } catch {
    status.textContent = "Save unconfirmed · reload to check";
    return false;
  } finally {
    select.disabled = input.disabled = false;
    cataloguePending.delete(id);
    updateCatalogueActions();
    if (!catalogueBatch && !cataloguePending.size) refreshSuggestions();
  }
}
async function acceptAll(target) {
  if (catalogueBatch || cataloguePending.size) return;
  const rows = visibleSuggestions(), status = $("#batchStatus");
  catalogueBatch = target.disabled = true;
  let saved = 0;
  try {
    for (const row of rows) {
      status.textContent = "Saving " + (saved + 1) + " of " + rows.length;
      if (!row.isConnected || !(await saveCatalogue(row, true))) break;
      saved++;
    }
    status.textContent = saved === rows.length
      ? "Applied " + saved + " suggestions"
      : "Stopped · " + saved + " of " + rows.length + " saved. Check the remaining rows.";
  } finally {
    catalogueBatch = false;
    updateCatalogueActions();
    refreshSuggestions();
  }
}
