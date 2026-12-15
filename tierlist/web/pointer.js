// OBS has its own browser viewport. Anchor the cursor to the actual card or
// button so hovering a tier survives a different window size or aspect ratio.
export function mirrorPointer(feed, recording) {
  const queue = document.getElementById('queue')
  const targets = ['#keys button', '.entry', '.tile', '#hero', '.lane', 'aside', 'main']
  if (recording) {
    let latest, pending = false, point
    function sample() {
      const scroll = queue.scrollTop / Math.max(1, queue.scrollHeight - queue.clientHeight)
      latest = {scroll}
      if (!point) return
      const {x,y,down} = point
      const node = document.elementFromPoint(x,y)
      const group = targets.findIndex(selector => node?.closest(selector))
      const elements = group < 0 ? [] : [...document.querySelectorAll(targets[group])]
      const el = group < 0 ? null : node.closest(targets[group])
      const rect = el?.getBoundingClientRect() || {left:0,top:0,width:innerWidth,height:innerHeight}
      latest = {scroll, group, index:elements.indexOf(el), down,
        x:(x-rect.left)/rect.width, y:(y-rect.top)/rect.height}
    }
    function move(e) {
      point = {x:e.clientX, y:e.clientY, down:!!e.buttons}
      sample()
    }
    for (const type of ['pointermove','pointerdown','pointerup','dragover','drop']) {
      document.addEventListener(type, move, true)
    }
    const hide=()=>{point=null; sample()}
    document.documentElement.addEventListener('pointerleave',hide)
    document.addEventListener('visibilitychange',()=>{if(document.hidden)hide()})
    queue.addEventListener('scroll',sample)
    window.addEventListener('resize',sample)
    // Send only fresh movement. A stalled receiver must never build up a backlog.
    setInterval(async ()=>{
      if (!latest || pending) return
      const body = JSON.stringify(latest)
      latest = null
      pending = true
      try {
        await fetch('/pointer',{method:'POST',headers:{'Content-Type':'application/json'},body})
      } catch { /* The main event stream handles reconnection. */ }
      finally { pending=false }
    }, 40)
    return
  }

  const pointer = document.getElementById('pointer')
  let position, hovered
  function paint() {
    hovered?.classList.remove('hover')
    hovered = null
    pointer.toggleAttribute('hidden',true)
    if (!position || document.querySelector('canvas') || !document.getElementById('closeup').hidden) return
    const {scroll,group,index,x,y,down} = position
    queue.scrollTop = scroll * (queue.scrollHeight - queue.clientHeight)
    if (!Number.isFinite(x) || !Number.isFinite(y)) return
    if (group >= 0 && group < targets.length) {
      hovered = document.querySelectorAll(targets[group])[index]
      if (!hovered) return
    }
    const r = hovered?.getBoundingClientRect() || {left:0,top:0,width:innerWidth,height:innerHeight}
    hovered?.classList.add('hover')
    pointer.style.transform = 'translate('+ (r.left+x*r.width) +'px,'+ (r.top+y*r.height) +'px)'
    pointer.classList.toggle('down',!!down)
    pointer.removeAttribute('hidden')
  }
  feed.addEventListener('event',e=>{
    const event=JSON.parse(e.data)
    if (event.type==='pointer') { position=event.position; paint() }
  })
  feed.addEventListener('state',()=>requestAnimationFrame(paint))
  feed.addEventListener('error',()=>{position=null;paint()})
  window.addEventListener('resize',paint)
}
