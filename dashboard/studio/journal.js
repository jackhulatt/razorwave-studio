async function loadJournal(root, sid) {
  const stamp = ms => {
    if (ms == null) return "—";
    const n = Math.floor(ms / 1000);
    return [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60].map(x => String(x).padStart(2, "0")).join(":");
  };
  try {
    const [book, streams] = await Promise.all([read("journal"), read("streams")]);
    const titles = new Map(streams.map(s => [s.session_id, s.metadata.title + " · " + when(s.started)]));
    if (sid && !/^[0-9a-f]{32}$/.test(sid)) throw Error();
    const marks = sid ? await read("markers/" + sid) : [];
    const labels = new Map(titles);
    function card(m) {
      const {saved, replay, info} = m.results;
      const ref = sid + "/" + m.seq;
      const battle = m.n && sid + "/" + m.game + "/" + m.n + "/" + (m.attempt || 0);
      const tags = [m.mode, m.n && "Battle " + m.n, m.ship || info?.ship || saved?.ship,
        m.tier && "Tier " + m.tier, m.class_short, m.map || info?.map, m.battle_type].filter(Boolean);
      const details = [m.results.cancelled && "Cancelled", saved?.outcome && "Saved " + saved.outcome, replay?.outcome && "Replay " + replay.outcome,
        replay?.damage != null && fmt(replay.damage) + " damage", replay?.kills != null && replay.kills + " kills"];
      labels.set(ref, m.category + " · " + stamp(m.stream_ms));
      if (battle) labels.set(battle, tags.join(" · "));
      return `<article><div class="row"><b>${esc(m.category)}</b><small>${m.back ? m.back + "s back" : "Live"}</small></div>
        <p class="offset">Stream ${stamp(m.stream_ms)} · Recording ${stamp(m.record_ms)}</p>
        <div>${esc(tags.join(" · ") || "No battle context")}</div>
        <p>${esc(details.filter(Boolean).join(" · "))}</p>
        <button type="button" data-link="Marker" data-ref="${ref}">Note on marker</button>
        ${battle ? `<button type="button" data-link="Battle" data-ref="${esc(battle)}">Note on battle</button>` : ""}</article>`;
    }
    const options = values => values.map(v => `<option>${esc(v)}</option>`).join("");
    root.innerHTML = `<div class="row"><select aria-label="Review stream" id="journalStream">
      <option value="">All observations</option>${[...titles].map(([id, label]) =>
        `<option value="${id}">${esc(label)}</option>`).join("")}</select>
      ${sid ? '<button id="debrief">Debrief this stream</button>' : ""}</div>
      <div class="journalGrid"><div>
      ${sid ? `<h2>Markers · ${marks.length}</h2><div class="journalMarks">${marks.map(card).join("") ||
        "<p>No published markers yet.</p>"}</div>` : ""}
      <div class="row"><h2>Observations</h2><input id="journalFind" placeholder="Filter notes" aria-label="Filter notes"></div>
      <div id="entries"></div></div>
      <form id="entry"><h2>New entry</h2>
      <label>Entry type<select name="kind"><option>Note</option><option>Hypothesis</option>${sid ? "<option>Debrief</option>" : ""}</select></label>
      <label>Attach to<select name="target">${options(book.targets)}</select></label>
      <label>Reference<input name="ref" required maxlength="512" list="references" placeholder="Name, URL or ID"></label>
      <datalist id="references"></datalist><small id="referenceLabel"></small>
      <div id="noteFields"><label>Observation<textarea name="Text" rows="5" maxlength="2000" placeholder="What did you notice?"></textarea></label></div>
      <div id="reviewFields" hidden>${book.prompts.map(p => `<label>${esc(p)}${p === "Enjoyment" ?
        '<select name="Enjoyment"><option value="">Unrated</option>' + options(["1","2","3","4","5"]) + "</select>" :
        `<textarea rows="2" maxlength="2000" name="${esc(p)}"></textarea>`}</label>`).join("")}</div>
      <button class="primary">Save entry</button><p role="status"></p>
      <small>Saved in Studio. Visible to people with Studio access.</small></form></div>`;
    const form = root.querySelector("form"), f = form.elements;
    const report = form.querySelector('[role="status"]');
    let requestId = crypto.randomUUID();
    for (const v of data?.videos || []) labels.set(v.id, v.title);
    for (const v of notion?.items || []) labels.set(v.id || v.url, v.title);
    for (const [key,label] of Object.entries(data?.formats || {})) labels.set(key,label);
    const describe = ref => labels.get(ref) || ref;
    function reference(entry) {
      const id = entry.ref.split("/")[0];
      const label = esc(describe(entry.ref));
      return titles.has(id) && !sid ? `<a href="#journal/${id}">${esc(titles.get(id))}</a>` +
        (id === entry.ref ? "" : " · " + label) : label;
    }
    function showEntries() {
      const query = root.querySelector("#journalFind").value.trim().toLowerCase();
      const hits = book.entries.filter(e => (!sid || e.ref.split("/")[0] === sid) &&
        [e.target, e.kind, e.ref, describe(e.ref), ...Object.values(e.fields)].join(" ").toLowerCase().includes(query));
      root.querySelector("#entries").innerHTML = hits.map(e =>
        `<article><div class="row"><b>${esc(e.kind)}</b><small>${esc(when(e.created))}</small></div>
         <small>${esc(e.target)} · ${reference(e)}</small>
         ${Object.entries(e.fields).map(([k,v]) => `<p>${k === "Text" ? "" : `<b>${esc(k)}</b><br>`}${esc(v)}</p>`).join("")}</article>`
      ).join("") || "<p>No matching observations yet.</p>";
    }
    function target(type, ref = "") {
      f.target.value = type;
      f.ref.value = ref;
      const choices = [];
      if (type === "Stream") choices.push(...titles);
      if (type === "Content" || type === "Thumbnail") for (const v of data?.videos || []) choices.push([v.id,v.title]);
      if (type === "Planner record") for (const v of notion?.items || []) choices.push([v.id || v.url,v.title]);
      if (type === "Format") choices.push(...Object.entries(data?.formats || {}));
      if (type === "Ship") for (const m of marks) if (m.ship) choices.push([m.ship,m.ship]);
      for (const [key,value] of choices) labels.set(key,value);
      root.querySelector("#references").innerHTML = choices.map(([id,title]) => `<option value="${esc(id)}">${esc(title)}</option>`).join("");
      f.ref.oninput = () => root.querySelector("#referenceLabel").textContent = labels.get(f.ref.value) || "";
      f.ref.oninput();
    }
    function kind() {
      const review = f.kind.value === "Debrief";
      root.querySelector("#noteFields").hidden = review;
      root.querySelector("#reviewFields").hidden = !review;
      f.target.disabled = f.ref.readOnly = review;
      if (review) target("Stream", sid);
    }
    root.querySelector("#journalFind").oninput = showEntries;
    const select = root.querySelector("#journalStream");
    select.value = sid || "";
    select.onchange = () => location.hash = "journal" + (select.value ? "/" + select.value : "");
    f.kind.onchange = kind;
    f.target.onchange = () => target(f.target.value);
    target(sid ? "Stream" : "Content", sid);
    if (sid) root.querySelector("#debrief").onclick = () => {
      f.kind.value = "Debrief"; kind(); f.Successes.focus();
    };
    root.querySelectorAll("[data-link]").forEach(btn => btn.onclick = () => {
      if (f.kind.value === "Debrief") f.kind.value = "Note";
      kind(); target(btn.dataset.link, btn.dataset.ref); f.Text.focus();
    });
    showEntries();
    form.onsubmit = async ev => {
      ev.preventDefault();
      const fields = {};
      for (const key of f.kind.value === "Debrief" ? book.prompts : ["Text"]) {
        if (f[key].value.trim()) fields[key] = f[key].value.trim();
      }
      if (!Object.keys(fields).length || !f.ref.value.trim()) {
        report.textContent = "Add a reference and at least one observation or rating.";
        return;
      }
      const entry = {id:requestId, demo:book.demo, kind:f.kind.value, target:f.target.value, ref:f.ref.value.trim(), fields};
      const save = form.querySelector("button");
      save.disabled = true;
      try {
        const r = await post("journal",entry);
        if (!r.ok) throw Error();
        book.entries.unshift({...entry, created:new Date().toISOString()});
        requestId = crypto.randomUUID();
        for (const k of Object.keys(fields)) f[k].value = "";
        root.querySelector("#journalFind").value = "";
        showEntries();
        report.textContent = sid && entry.ref.split("/")[0] !== sid ?
          "Saved. Choose All observations to see it." : "Saved in Journal.";
      } catch {
        report.textContent = "Save unconfirmed. Retry this entry.";
      } finally {
        save.disabled = false;
      }
    };
  } catch {
    root.textContent = "Could not open this journal. Reload to retry.";
  }
}
