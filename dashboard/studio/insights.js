"use strict";

async function loadInsights(root) {
  const page = location.hash.split("/")[1] || "inbox";
  const tabs = ["inbox", "review", "history"];
  const activeTab = tabs.includes(page) ? page : "inbox";
  const queue = ["Investigate","Experiment","Planner draft"];
  const num = value => value.toLocaleString("en-GB", {maximumFractionDigits: 3});
  const evidence = values => values.map(([label,value,id]) =>
    `<li><span>${esc(label)} ${id ? anchor("https://www.youtube.com/watch?v="+encodeURIComponent(id),"Video") : ""}</span>
       <b>${num(value)}</b></li>`).join("");
  let book, pending = false, filter = "", limit = 8;
  function card(i) {
    const counts = `${i.sample.length} vs ${i.peers.length}`;
    const actions = [...book.actions, ...(i.stamp ? ["Restore"] : [])];
    return `<section class="finding" data-key="${i.key}">
      <div class="row"><span class="tag">${esc(i.name)} · ${i.higher ? "Above" : "Below"} comparison</span>
      ${badge(i.confidence+" confidence",i.confidence==="Limited"?"late":"")}</div>
      <h2>${esc(i.title)}</h2>
      <div class="insightNumbers"><strong>${num(i.current)}</strong> vs ${num(i.base)} ${esc(i.unit)}</div>
      <p>${esc(i.group)} · Sample ${counts}</p>
      <p>${esc(i.caveat)}</p><p><b>${esc(i.action)}</b></p>
      <div class="row"><small>Data through ${date(i.end)} · Review ${date(i.review)}</small>
      <a href="#analytics/${i.report}">Open ${esc(i.report)} →</a></div>
      <details><summary>Reproduce comparison · ${counts}</summary>
        <p>${esc(i.threshold)}. Values in ${esc(i.unit)}. Multiple rows use their median. Figures shown to three decimal places.</p>
        <h3>Observation</h3><ul>${evidence(i.sample)}</ul>
        <h3>Comparison</h3><ul>${evidence(i.peers)}</ul></details>
      ${i.stamp ? `<p>${badge(i.actionTaken)} · Saved ${esc(when(i.stamp))}</p>` : ""}
      ${i.actionTaken === "Planner draft" ? '<button class="primary" data-draft>Review draft for Notion</button>' : ""}
      <div class="insightActions">${actions.filter(a => a !== i.actionTaken).map(a =>
        `<button data-choice="${esc(a)}">${esc(a)}</button>`).join("")}</div>
      <p role="status"></p></section>`;
  }
  function paint(message = "") {
    const review = book.history.filter(i => queue.includes(i.actionTaken)).sort((a,b) => a.review.localeCompare(b.review));
    const groups = {inbox:book.items, review, history:book.history};
    const items = groups[activeTab];

    if (!items.some(i=>i.rule===filter)) filter="";
    const shown = items.filter(i => !filter || i.rule === filter);
    const filters = new Map(items.map(i=>[i.rule,i.name]));
    root.innerHTML = `<div class="row insightTabs">${tabs.map((t,n) =>
      `<a href="#insights/${t}" ${activeTab===t?'aria-current="page"':""}>${["Inbox","Review","History"][n]} (${groups[t].length})</a>`).join("")}
      ${picker("insightFilter","Filter insights",[["","All measures"], ...filters],filter)}
      <button data-refresh>Refresh</button></div>
      <p id="evidenceHealth">${evidenceHealth()}</p>
      <p class="note">${book.demo?"Demo · ":""}${book.end?"Channel through "+date(book.end):"Waiting for channel days"} · Associations only. Check seasonality, patches and traffic mix.
      Confidence reflects sample size, with at least eight peers for moderate confidence and five examples for format comparisons.</p>
      <p class="note">Investigate, Experiment and Planner draft go to Review. Other decisions go to History. Drafts stay here until you confirm a Notion save.</p>
      <p role="status">${esc(message)}</p>
      ${shown.slice(0,limit).map(card).join("") || `<section>${activeTab==="inbox"?"No new comparisons meet the evidence thresholds. Check source coverage or revisit after the next publication.":"No saved decisions here yet."}</section>`}
      ${shown.length>limit ? '<button data-more>Show more</button>' : ""}`;
    root.querySelector("select").onchange = e => { filter=e.target.value; limit=8; paint(); };
  }
  async function refresh(message) {
    try {
      book = await read("insights");
      if (!root.isConnected) return;
      paint(message);
    } catch {
      root.innerHTML = '<section>Could not load comparisons. <button data-refresh>Retry</button></section>';
    }
  }
  root.onclick = async e => {
    const b = e.target.closest("button");
    if (!b || pending) return;
    if (b.hasAttribute("data-refresh")) return refresh();
    if (b.hasAttribute("data-more")) { limit+=8; return paint(); }
    const key = b.closest(".finding").dataset.key;
    const i = [...book.items,...book.history].find(x=>x.key===key);
    if (b.hasAttribute("data-draft")) {
      if (!data || data.demo !== book.demo) return;
      return addPitch({title:i.title, reason:`${i.name} · ${num(i.current)} vs ${num(i.base)} ${i.unit}\n${i.group}\n${i.caveat}\n${i.action}`});
    }
    pending=true;
    const status = b.closest(".finding").querySelector("[role=status]");
    status.textContent="Saving…";
    try {
      const decision=b.dataset.choice;
      const r = await post("insights",{demo:book.demo,key,version:i.version,stamp:i.stamp||"",decision});
      if (r.status===409) return await refresh("Evidence or feedback changed. Check the latest figures before deciding.");
      if (!r.ok) throw Error();
      await refresh(decision==="Restore"?"Decision cleared. Only current findings return to the inbox.":
        `Saved · ${decision} · ${queue.includes(decision)?"See Review":"See History"}`);
    } catch {
      status.textContent="Could not confirm the save. Refresh before retrying.";
    } finally { pending=false; }
  };
  await refresh();
  const timer=setInterval(() => {
    if (!root.isConnected) return clearInterval(timer);
    if (!pending && !root.querySelector("details[open]") && !$("dialog").open) refresh();
  },300000);
}
