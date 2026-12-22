async function loadResearch(root,section){
  const tabs=["Creators","Ships","Trends","Gaps","Queries","Saved leads"];
  const slug=t=>t.toLowerCase().replace(" ","-");
  const tab=tabs.find(t=>slug(t)===section)||"Creators";
  const num=n=>n==null?"—":fmt(n);
  const day=s=>s?date(String(s).slice(0,10)):"—";
  const video=(id,title)=>`<a target="_blank" rel="noopener noreferrer" href="https://www.youtube.com/watch?v=${encodeURIComponent(id)}">${esc(title)}</a>`;
  const table=(headers,rows)=>rows.length?`<div class="tablebox"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map(cells=>`<tr>${cells.map(c=>`<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`:"<p>No matching observations yet.</p>";
  let r;
  try { r=await read("research"); }
  catch { root.textContent="Could not read research. Check Status and retry."; return; }
  const counts=r.ships.filter(s=>s.status==="Stale").length;
  const badge=r.run?`${esc(r.run.status)} · ${day(r.run.run_at)} UTC`:"No run recorded";
  const age=u=>`${u.age}d`;
  const asOf=`<section class="researchStatus"><div><b>${r.enabled?"Daily at 03:00 UTC":"Scheduled research off"}</b> · ${badge} · ${r.ships.length} ships · ${counts} stale</div>
    <small>Research calls on ${day(r.day)} Pacific · Search ${r.usage.search||0}/${r.limits.search} · Other Data API ${r.usage.other||0}/${r.limits.other}. Local caps only. Project quota remaining is unknown.</small></section>`;
  root.innerHTML=`<div class="researchTabs">${tabs.map(t=>`<a href="#research/${slug(t)}" ${tab===t?'aria-current="page"':""}>${t}</a>`).join("")}</div>
    ${asOf}<p class="note">Public counts are snapshots. Demand is inferred. Competitor impressions, CTR, retention and watch hours are unavailable.</p><div id="researchPanel"></div>`;
  const panel=root.querySelector("#researchPanel");
  if(tab==="Creators"){
    panel.innerHTML=`<details class="researchCard" ${r.refs.length?"":"open"}><summary>Manage tracked creators · ${r.refs.length}/12</summary>
      <form><label>One YouTube channel ID or @handle per line<textarea rows="6" required placeholder="@handle">${esc(r.refs.join("\n"))}</textarea></label>
      <p>Clear the list to pause creator checks. Changes apply on the next scheduled run. Earlier samples remain in history.</p>
      <button class="primary">Save creators</button><p role="status"></p></form></details>
      <p>Latest 50 uploads per channel before filtering. Public videos over three minutes, excluding streams. Cadence is the median gap in this sample.</p>
      <p>Each comparison uses the same creator’s other observed uploads at similar ages, one closest count per video. At least three peers are required. Open a creator for evidence.</p>`+
      r.creators.map((c,i)=>`<details class="researchCard" ${i===0?"open":""}><summary>${esc(c.creator)} · ${esc(c.status)} · ${c.uploads.length} uploads</summary>
        <p>${esc(c.ref)} · Last attempt ${day(c.attempt)} · Last success ${day(c.checked)} · Median gap ${num(c.cadence)} days</p>
        ${c.discovery?`<p>Ship searches · ${c.discovery.videos} distinct uploads across ${c.discovery.subjects} ships · ${c.discovery.guides} guide-style titles. Matched by display name, checked ${day(c.discovery.first_check)} to ${day(c.discovery.last_check)}. Excluded from creator baselines.</p>`:""}
        ${c.uploads.length?table(["Video","Subject","Published","Length","Age","Views","Peer median","Vs peers","Change"],c.uploads.map(u=>[
          video(u.video_id,u.title),esc(u.ship||"Unclassified"),day(u.published),Math.floor(u.duration_s/60)+":"+String(u.duration_s%60).padStart(2,"0"),
          age(u),num(u.views),`${num(u.baseline)}<br><small>${u.peers} peers ±${u.tolerance}d</small>`,u.ratio==null?"—":u.ratio+"×",
          u.delta==null?"—":`${num(u.delta)} since ${day(u.previous)}`])):"<p>Waiting for a successful check with eligible uploads.</p>"}</details>`).join("");
    const form=panel.querySelector("form"), field=form.querySelector("textarea");
    field.required=false;
    form.onsubmit=async e=>{
      e.preventDefault();
      const refs=field.value.split("\n").map(x=>x.trim()).filter(Boolean);
      const msg=form.querySelector('[role="status"]');
      const btn=form.querySelector("button");
      btn.disabled=true;
      try{
        const res=await post("creators",{refs,previous:r.refs,demo:r.demo});
        if(!res.ok) throw Error();
        await loadResearch(root,"creators");
        const box=root.querySelector("details");
        if(box){box.open=true;box.querySelector('[role="status"]').textContent="Saved for the next scheduled run.";}
      }catch{msg.textContent="Save unconfirmed. Check for duplicate or invalid IDs and reload if another editor made changes.";}
      finally{btn.disabled=false;}
    };
    return;
  }
  if(tab==="Saved leads"){
    panel.innerHTML=`<p>Saved in <a href="#journal">Journal</a>. Evidence reflects the date shown. Recheck the sample before committing to a guide.</p>`+
      (r.leads.map(l=>`<article class="researchCard"><h2>${esc(l.ref)}</h2><small>${esc(when(l.created))}</small>
        ${Object.entries(l.fields).map(([k,v])=>`<p><b>${esc(k)}</b><br>${esc(v)}</p>`).join("")}</article>`).join("")||
        '<p>Open a ship or gap to save your first lead.</p>');
    return;
  }
  if(tab==="Queries"){
    panel.innerHTML=`<p>Ranked terms that brought viewers to your channel. Overlapping windows must be read separately. Title matching can be ambiguous.</p>`+
      table(["Window","Ending","Query","Matched ship","Channel views"],r.queries.map(q=>[q.days+" days",day(q.last_day),esc(q.term),esc(q.ship||"—"),num(q.views)]));
    return;
  }
  if(tab==="Trends"){
    const changes=r.ships.filter(s=>s.movement).sort((a,b)=>b.movement.growth-a.movement.growth);
    const uploads=r.creators.flatMap(c=>c.uploads.filter(u=>u.delta!=null).map(u=>({...u,creator:c.creator}))).sort((a,b)=>b.delta-a.delta);
    panel.innerHTML=`<h2>Ship sample growth</h2><p>Median change in cumulative views for at least three matching videos in consecutive general samples. Intervals vary. More views alone do not establish rising demand.</p>`+
      table(["Ship","From","To","Matched","Median change"],changes.map(s=>[esc(s.ship),day(s.movement.prior),day(s.checked),s.movement.matched,num(s.movement.growth)]))+
      `<h2>Tracked uploads</h2><p>Changes need two observations of the same upload.</p>`+
      table(["Video","Creator","From","To","Change"],uploads.slice(0,50).map(u=>[video(u.video_id,u.title),esc(u.creator),day(u.previous),day(u.checked),num(u.delta)]));
    return;
  }
  const ships=tab==="Gaps"?r.ships.filter(s=>s.priority!=null&&(!s.coverage||s.coverage.age>=365)):r.ships;
  panel.innerHTML=`<p><a href="#analytics/ships">Open the Ships report</a> · <a href="#analytics/search">Channel Search</a></p>
    <p>${tab==="Gaps"?"No matching long upload in the last year and enough fresh public evidence. ":""}Priority is median public views divided by one plus guide count. Eligibility requires five counted uploads from three creator names, with both searches checked together within seven days.</p>
    <p>365 days of uploads at each check. Guide-only search additions count towards competition but stay out of the median. Titles can miss coverage. Search views use one 90-day channel window.</p>
    <input id="shipFilter" placeholder="Find a ship" aria-label="Find a ship">
    <div id="shipCards"></div>`;
  const cards=panel.querySelector("#shipCards");
  function evidence(s){
    const q=s.terms?.[0];
    return [s.ship+" · "+day(s.checked),`${s.status} · ${num(s.sample)} general videos · ${num(s.creators)} creators · ${num(s.typical)} median views · ${num(s.guides)} guide titles`,
      s.coverage?`Our latest match ${day(s.coverage.published)} · ${s.coverage.title}`:"No own title match",
      q?`${num(s.search_views)} channel search views over 90 days ending ${day(q.last_day)}`:"No ranked query match",
      ...s.examples.slice(0,3).map(v=>`${v.creator} · ${v.title} · https://youtu.be/${v.video_id}`)].join("\n");
  }
  function draw(){
    const filter=panel.querySelector("#shipFilter").value.trim().toLowerCase();
    const hits=ships.filter(s=>s.ship.toLowerCase().includes(filter));
    cards.innerHTML=hits.map(s=>`<details class="researchCard"><summary>${esc(s.ship)} · ${esc(s.status)} · Priority ${num(s.priority)}</summary>
      <small>Checked ${day(s.checked)} · Latest sampled guide ${day(s.last_guide)}</small>
      <p>${num(s.sample)} public counts · ${num(s.creators)} creator names · Median ${num(s.typical)} views · ${num(s.guides)} guide titles</p>
      <p>${s.coverage?`Own coverage · ${video(s.coverage.id,s.coverage.title)} · ${s.coverage.age} days ago`:"No matching public long video in our catalogue."}</p>
      <p>${s.terms?.length?s.terms.map(q=>`${esc(q.term)} · ${num(q.views)} channel views to ${day(q.last_day)}`).join("<br>"):"No matching ranked channel query."}</p>
      ${(s.signals||[]).map(a=>a.session_id?`<p><a href="#journal/${a.session_id}">Community insight · ${day(a.at_utc)}</a></p>`:`<p>Journal · ${day(a.at_utc)} · ${esc(a.text)}</p>`).join("")}
      <details><summary>Inspect ${s.examples.length} public videos</summary>${table(["Source","Creator","Published","Views","Sample"],s.examples.map(v=>[video(v.video_id,v.title),esc(v.creator),day(v.published),num(v.views),v.extra?"Guide-only":v.guide?"Guide":"General"]))}</details>
      <form><h3>Save a research lead</h3>${["Game changes","Footage","Viewer requests","Next step"].map(k=>`<label>${k}<input name="${k}" maxlength="500"></label>`).join("")}
      <button class="primary">Save lead</button><p role="status"></p></form></details>`).join("")||"<p>No matching candidates. Check Ships for thin or stale samples.</p>";
    cards.querySelectorAll("form").forEach((form,i)=>{
      const s=hits[i],id=crypto.randomUUID();
      form.onsubmit=async e=>{
        e.preventDefault();
        const btn=form.querySelector("button"),msg=form.querySelector('[role="status"]');
        const fields={Evidence:evidence(s),...Object.fromEntries([...new FormData(form)].filter(([,v])=>v.trim()))};
        btn.disabled=true;
        try{
          const res=await post("journal",{id,kind:"Research lead",demo:r.demo,target:"Ship",ref:s.ship,fields});
          if(!res.ok) throw Error();
          msg.textContent="Saved in Research → Saved leads and Journal.";
        }catch{btn.disabled=false;msg.textContent="Save unconfirmed. Retry this lead.";}
      };
    });
  }
  draw();
  panel.querySelector("#shipFilter").oninput=draw;
}
