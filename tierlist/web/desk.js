import {draw,tiers,colours} from './export.js'
import {mirrorPointer} from './pointer.js'

const $ = id => document.getElementById(id)
const recording = location.pathname === '/record'
const obs = recording || location.pathname === '/obs'
document.body.classList.toggle('obs',obs)
document.body.classList.toggle('recording',recording)
const {cards,templates,dates} = await (await fetch('/catalogue')).json()
const card = k => Object.hasOwn(cards,k) ? cards[k] : {name:k}
const nameOf = k => card(k).name.replaceAll('\u00a0',' ')
const meta = c => c.tier_roman ? c.tier_roman+' · '+c.class_short : ''
const normal = s => s.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase()
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const image = (c,cls='') => c.image ? '<img class="'+cls+'" draggable="false" alt="" src="'+c.image+'">' : ''
const ranked = () => Object.keys(state.ranks).length
let state, busy=false, timer, groupByKey, dragKey, renderId=0
function notice(text) {
  const el=$('notice')
  ;(document.querySelector('dialog[open]') || document.body).append(el)
  el.textContent=text
  el.hidden=false
  clearTimeout(timer)
  timer=setTimeout(()=>el.hidden=true,3500)
}
document.addEventListener('error', e=>{
  if(e.target instanceof HTMLImageElement) e.target.hidden=true
},true)
async function command(action,props={}) {
  if((obs && !recording) || busy || !state) return false
  busy=true
  $('sync').textContent='Saving…'
  try {
    const r=await fetch('/command',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,version:state.version,...props})})
    const data=await r.json()
    if(!r.ok) throw Error(data.error)
    if(data.version>state.version) update(data)
    $('sync').textContent='✓ Saved'
    if(action==='marker') notice('Edit marker added')
    return true
  } catch(e) {
    $('sync').textContent='Check changes'
    notice(e.message)
    return false
  } finally { busy=false }
}
function options(id,list) {
  $(id).replaceChildren(...list.map(v=>new Option(v,v)))
}
function hero() {
  const k=state.current
  $('hero').draggable=!!k&&(!obs||recording)
  $('hero').classList.toggle('plain',!k||!card(k).image)
  if(!k) {
    $('hero').innerHTML='<div class="kicker">All ranked</div><h2>That’s the lot.</h2>'
    return
  }
  const c=card(k)
  const facts = c.tier ? [meta(c),c.nation_label,c.class_label] : []
  const stats = [
    ['Ownership',c.owned==null?'Unknown':c.owned?'In port':'Not in port'],
    ['Battles',c.battles??'—'],['Win rate',c.battles?c.win_rate+'%':'—'],
    ['Avg damage',c.battles?c.avg_damage.toLocaleString('en-GB'):'—'],
    ['Avg kills',c.battles?c.avg_kills:'—']
  ]
  $('hero').innerHTML=image(c,'art')+'<div class="kicker">'+esc(groupByKey[k])+' &nbsp; / &nbsp; '+
    (state.items.findIndex(([id])=>id===k)+1)+' of '+state.items.length+'</div><h2>'+esc(nameOf(k))+
    '</h2><div class="meta">'+facts.map(esc).join(' &nbsp;·&nbsp; ')+'</div>'+
    (c.tier&&!obs?'<div class="stats">'+stats.map(([label,v])=>'<div><strong>'+v+'</strong>'+label+'</div>').join('')+'</div>':'')
  fit($('hero').querySelector('h2'),$('hero').clientHeight * (obs ? .5 : .37))
}
function fit(el,maxHeight) {
  el.style.fontSize=''
  let size=parseFloat(getComputedStyle(el).fontSize)
  while(size>10 && (el.scrollWidth>el.clientWidth+1 || el.scrollHeight>maxHeight+1)) {
    el.style.fontSize=(--size)+'px'
  }
}
function queue() {
  const filter=normal($('search').value.trim())
  const items=state.items.filter(([k,g])=>
    (filter||$('group').selectedIndex===0||$('group').value===g) &&
    (filter?normal(nameOf(k)).includes(filter):!state.ranks[k]))
  $('left').textContent=items.length
  $('queue').innerHTML=items.map(([k,g])=>{
    const c=card(k)
    return '<button draggable="true" data-key="'+esc(k)+'" class="entry '+(k===state.current?'active':'')+'">'+
      image(c)+'<span>'+esc(nameOf(k))+'<small>'+esc([meta(c),g].filter(Boolean).join(' · '))+
      '</small></span><em>'+(state.ranks[k]||'')+'</em></button>'
  }).join('')||'<p>No entries left here.</p>'
}
function lanes() {
  const all=state.order
  $('lanes').innerHTML=tiers.map((t,i)=>{
    const keys=all.filter(k=>state.ranks[k]===t)
    const visible=obs?keys.slice(-7):keys
    return '<div class="lane" data-tier="'+t+'" style="--tier:'+colours[i]+'"><strong><b>'+t+'</b>'+
      esc(state.labels[i])+'</strong><div class="tiles">'+visible.map(k=>{
        const c=card(k), chat=Object.hasOwn(state.results,k) && state.results[k]
        const info=[meta(c),chat?'Chat '+chat.join('/'):''].filter(Boolean).join(' · ')
        return '<button class="tile" draggable="'+(!obs||recording)+'" data-key="'+esc(k)+'">'+image(c)+
          '<strong>'+esc(nameOf(k))+'</strong><small>'+esc(info)+'</small></button>'
      }).join('')+(keys.length>visible.length?'<span>+'+(keys.length-visible.length)+'</span>':'')+'</div></div>'
  }).join('')
  if(obs) {
    document.querySelectorAll('.tile strong').forEach(el=>fit(el,innerHeight*.033))
    document.querySelectorAll('.tile small').forEach(el=>fit(el,innerHeight*.016))
  }
  const results=Object.entries(state.results)
  const matches=results.filter(([k,v])=>v.length===1&&v[0]===state.ranks[k]).length
  const count=results.filter(([,v])=>v.length===1).length
  $('comparison').textContent=count?'Chat agreed on '+matches+' of '+count:''
}
function closeup(){
  const {focus,page,order,ranks}=state
  const keys=order.filter(k=>ranks[k]===focus)
  const count=Math.ceil(keys.length/18)
  if(!obs){
    $('zoom').replaceChildren(new Option('OBS close-up…',''),...tiers.map(t=>{
      const n=order.filter(k=>ranks[k]===t).length
      const option=new Option(t+' tier · '+n,t)
      option.disabled=!n
      return option
    }))
    $('zoom').value=focus||''
    $('prev').disabled=!focus||page===0
    $('next').disabled=!focus||page+1>=count
    $('page').textContent=focus?(page+1)+' / '+count:''
    return
  }
  $('closeup').hidden=!focus
  if(!focus)return
  document.querySelector('canvas')?.remove()
  const i=tiers.indexOf(focus)
  $('closeup').innerHTML='<h2 style="color:'+colours[i]+'">'+focus+' · '+esc(state.labels[i])+
    ' &nbsp; '+(page+1)+' / '+count+'</h2><div>'+keys.slice(page*18,page*18+18).map(k=>{
    const c=card(k),chat=Object.hasOwn(state.results,k) && state.results[k]
    return '<section>'+image(c)+'<strong>'+esc(nameOf(k))+'</strong><small>'+meta(c)+
      (chat?' · Chat '+chat.join('/'):'')+'</small></section>'
  }).join('')+'</div>'
  document.querySelectorAll('#closeup strong').forEach(el=>fit(el,innerHeight*.06))
}
function votes(){
  $('connection').textContent='Chat · '+state.status
  $('vote').textContent=state.poll?'Reveal votes':state.reveal?'Vote again':'Open vote'
  $('vote').disabled=!state.current||state.final
  const n=Object.values(state.votes).reduce((a,b)=>a+b,0)
  const tally=tiers.filter(t=>state.votes[t]).map(t=>t+' '+state.votes[t]).join('  ·  ')
  $('tally').textContent=state.poll?'Vote S, A, B, C, D or F  ·  '+n+' votes':
    state.reveal?(n?'Chat chose '+state.winners.join('/')+'   —   '+tally:'No votes'):''
}
async function update(next) {
  const changed=state?.active!==next.active
  const redraw=changed||state.version!==next.version
  state=next
  votes()
  if(!redraw)return
  const seq=++renderId
  groupByKey=Object.fromEntries(state.items)
  if(changed) {
    options('projects',state.projects)
    $('projects').value=state.active
    options('group',['All groups',...new Set(state.items.map(([,group])=>group))])
    $('search').value=''
  }
  if(!obs && $('group').selectedIndex>0 && state.current && groupByKey[state.current]!==$('group').value){
    $('group').value=groupByKey[state.current]
  }
  $('title').textContent=state.active
  $('progress').textContent=ranked()+' / '+state.items.length+' ranked'
  $('fill').style.width=100*ranked()/state.items.length+'%'
  $('undo').disabled=!state.canUndo
  $('final').textContent=state.final&&state.current?'Back to cards':'Show board on OBS'
  closeup()
  if(obs && state.focus)return
  if(obs && (state.final||!state.current)) {
    const canvas=await draw(state,card)
    if(seq===renderId) {
      document.querySelector('canvas')?.remove()
      document.body.append(canvas)
    }
    return
  }
  document.querySelector('canvas')?.remove()
  hero()
  lanes()
  queue()
  $('keys').innerHTML=tiers.map((t,i)=>'<button data-tier="'+t+'" style="--tier:'+colours[i]+'" '+
    (state.current?'':'disabled')+'><b>'+t+'</b>'+esc(state.labels[i])+'</button>').join('')
}
if(!obs || recording) {
  $('zoom').onchange=()=>$('zoom').value?command('focus',{tier:$('zoom').value}):command('final')
  $('prev').onclick=()=>command('focus',{tier:state.focus,page:state.page-1})
  $('next').onclick=()=>command('focus',{tier:state.focus,page:state.page+1})
  options('template',[...templates,'custom'])
  $('template').lastChild.textContent='Custom names'
  $('template').onchange=()=>$('entries').hidden=$('template').value!=='custom'
  $('create').onclick=()=>$('newList').showModal()
  $('newForm').onsubmit=async e=>{
    e.preventDefault()
    if(await command('create',{title:$('boardName').value,template:$('template').value,names:$('names').value})) {
      $('newList').close()
      $('boardName').value=''
    }
  }
  $('projects').onchange=()=>command('switch',{title:$('projects').value})
  for (const id of ['projects','zoom','group']) $(id).addEventListener('change',() => $(id).blur())
  $('labels').onclick=()=>{
    $('fields').innerHTML=tiers.map((t,i)=>'<label>'+t+'<input maxlength="40" value="'+esc(state.labels[i])+'"></label>').join('')
    $('edit').showModal()
  }
  $('editForm').onsubmit=async e=>{
    e.preventDefault()
    if(await command('labels',{labels:[...$('fields').querySelectorAll('input')].map(el=>el.value)})) $('edit').close()
  }
  document.querySelectorAll('.cancel').forEach(b=>b.onclick=()=>b.closest('dialog').close())
  for(const action of ['marker','undo','vote','final']) $(action).onclick=()=>command(action)
  $('search').oninput=queue
  $('group').onchange=()=>{ $('queue').scrollTop=0; queue() }
  document.addEventListener('click',e=>{
    const item=e.target.closest('[data-key]')
    const btn=e.target.closest('#keys button')
    if(item) {
      $('search').value=''
      command('select',{key:item.dataset.key})
      if(item.classList.contains('tile')) $('hero').scrollIntoView({block:'nearest'})
    }
    if(btn) command('rank',{tier:btn.dataset.tier})
  })
  document.onkeydown=e=>{
    if(!state||e.repeat||e.altKey||document.querySelector('dialog[open]')||e.target.matches('input,textarea,select'))return
    const key=e.key.toUpperCase()
    if(e.ctrlKey||e.metaKey){
      if(key==='Z'){e.preventDefault();command('undo')}
    } else if(key==='M') command('marker')
    else if(state.current&&tiers.includes(key)&&!(recording&&(state.final||state.focus))) command('rank',{tier:key})
  }
  document.ondragstart=e=>{
    dragKey=e.target.closest('[data-key]')?.dataset.key || state.current
    e.dataTransfer.setData('text/plain',dragKey)
  }
  document.ondragover=e=>{
    const lane=e.target.closest('[data-tier]')
    if(lane&&dragKey){e.preventDefault();lane.classList.add('over')}
  }
  document.ondragleave=e=>e.target.closest('[data-tier]')?.classList.remove('over')
  document.ondragend=()=>{dragKey=null;document.querySelectorAll('.over').forEach(el=>el.classList.remove('over'))}
  document.ondrop=e=>{
    e.preventDefault()
    const lane=e.target.closest('[data-tier]')
    if(lane&&dragKey) command('rank',{key:dragKey,tier:lane.dataset.tier})
  }
  $('export').onclick=async()=>{
    const snapshot=state
    $('export').disabled=true
    try {
      const canvas=await draw(snapshot,card)
      const blob=await new Promise(resolve=>canvas.toBlob(resolve))
      const link=document.createElement('a')
      link.download=snapshot.active+'.png'
      link.href=URL.createObjectURL(blob)
      link.click()
      setTimeout(()=>URL.revokeObjectURL(link.href),30000)
    } finally { $('export').disabled=false }
  }
  $('dates').textContent='S / A / B / C / D / F to rank · Drag cards to move them · Ctrl+Z to undo · M to mark   |   Random battles: '+
    (dates.stats||'unavailable')+' · Port: '+(dates.owned?new Date(dates.owned*1000).toLocaleDateString('en-GB'):'unknown')
}
const feed=new EventSource('/events')
if(obs) mirrorPointer(feed,recording)
feed.onopen=()=>{ $('sync').textContent='✓ Autosave on' }
feed.onerror=()=>{ $('sync').textContent='Reconnecting…' }
feed.addEventListener('state',e=>update(JSON.parse(e.data)))
function refit(){
  if(!state || (obs && (state.final || !state.current)))return
  if(obs && state.focus) closeup()
  else { hero(); lanes() }
}
window.onresize=refit
document.fonts.ready.then(refit)
