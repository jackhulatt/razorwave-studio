export const tiers = [...'SABCDF']
export const colours = ['#ff8887','#ffb27c','#f7d674','#84eed0','#85bcff','#b89bf9']

// Draw the entire list independently of the operator's viewport or scroll position.
export async function draw(state, card) {
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  const groups = tiers.map(t => state.order.filter(k => state.ranks[k] === t))
  const cols = 15
  const heights = groups.map(g => Math.max(1,Math.ceil(g.length / cols)) * 158 + 16)
  canvas.width = 3840
  canvas.height = Math.max(2160, 264 + heights.reduce((a,b)=>a+b,0))
  const extra = (canvas.height - 264 - heights.reduce((a,b)=>a+b,0)) / tiers.length
  const images = new Map()
  await Promise.all(Object.keys(state.ranks).map(async k => {
    const src = card(k).image
    if (!src) return
    const img = new Image()
    img.src = src
    try { await img.decode(); images.set(k,img) } catch { /* Keep the name if offline. */ }
  }))
  await document.fonts.load('700 30px Montserrat').catch(()=>{})
  function rect(x,y,w,h,colour) {
    ctx.fillStyle=colour
    ctx.fillRect(x,y,w,h)
  }
  function text(value,x,y,size,width,colour='#fff',align='center') {
    ctx.textAlign=align
    ctx.fillStyle=colour
    ctx.font='700 '+size+'px Montserrat, Arial, sans-serif'
    ctx.fillText(value,x,y,width)
  }
  rect(0,0,3840,canvas.height,'#0e1620')
  text(state.active,60,136,84,2800,'#fff','left')
  text(Object.keys(state.ranks).length+' / '+state.items.length+'   •   RAZORWAVE',3780,126,38,800,'#ffac48','right')
  let top=204
  groups.forEach((g,i)=>{
    const h=heights[i]+extra
    rect(60,top,3720,h-10,'#151e2a')
    rect(60,top,344,h-10,colours[i])
    text(tiers[i],232,top+h/2+9,84,300,'#0e1620')
    text(state.labels[i],232,top+h/2+50,30,316,'#0e1620')
    g.forEach((k,j)=>{
      const x=522+(j%cols)*224, y=top+extra/2+158*Math.floor(j/cols)
      const img=images.get(k)
      if (img) {
        const scale=Math.min(212/img.width,100/img.height)
        ctx.drawImage(img,x-img.width*scale/2,y+54-img.height*scale/2,img.width*scale,img.height*scale)
      }
      text(card(k).name,x,y+(img?124:80),25,216)
      const c = card(k)
      const meta = c.tier_roman ? c.tier_roman+' '+c.class_short : ''
      const vote = Object.hasOwn(state.results,k) ? 'Chat '+state.results[k].join('/') : ''
      text([meta,vote].filter(Boolean).join('  ·  '),x,y+(img?149:110),21,210,'#ffac48')
    })
    top+=h
  })
  return canvas
}
