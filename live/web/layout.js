// Placing things from the saved layout (settings.layout, see live/layout.py). Used by /overlay
// (in battle) and /intermission (between battles); /preview's editor changes the layout and the pages
// redraw from it. Boxes are {x, y, w, h, show} on the 2560x1440 stage.
//
// Chat and alerts aren't wired up yet (Streamer.bot comes later), so on stream their boxes stay empty;
// in /preview they show sample messages so the space can be judged. Sample names are made up.
const StreamLayout = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function scene(live, name) {
    const saved = ((live.settings || {}).layout || {})[name];
    return saved || (live.layout_defaults || {})[name] || {};
  }

  function hide(el, off) { el.style.display = off ? "none" : ""; }

  // our cards: scaled to the box's width, top-left at the box
  function scaled(el, box, natural) {
    hide(el, !box || !box.show);
    if (!box) return;
    el.style.left = box.x + "px"; el.style.top = box.y + "px";
    el.style.transformOrigin = "0 0";
    el.style.transform = `scale(${box.w / natural})`;
  }

  // filled to the box
  function filled(el, box) {
    hide(el, !box || !box.show);
    if (!box) return;
    Object.assign(el.style, { left: box.x + "px", top: box.y + "px", width: box.w + "px", height: box.h + "px" });
  }

  // a full-stage page (the selector's card and spin) moved so that `rect` on it lands in the box
  function framed(iframe, box, rect) {
    hide(iframe, !box || !box.show);
    if (!box) return;
    const [rx, ry, rw] = rect, k = box.w / rw;
    iframe.style.transformOrigin = "0 0";
    iframe.style.transform = `translate(${box.x - rx * k}px, ${box.y - ry * k}px) scale(${k})`;
  }

  // ---- what /preview shows in the not-yet-built boxes -------------------------------------------
  function samples() {
    return !!(window.LiveBus && LiveBus.preview && (LiveBus.ui || {}).samples !== false);
  }
  const CHAT = [
    ["sam_k", "evening all"], ["quietfox", "that torp spread was lovely"], ["Mo", "which ship next?"],
    ["pennyroyal", "gl in this one"], ["sam_k", "go on, do the bingo square"], ["dunlin", "first time here, hi"],
    ["quietfox", "nice dodge"], ["Mo", "o7"], ["teacup", "how many battles tonight?"], ["dunlin", "lol"],
  ];
  function chat(el, box, big) {
    filled(el, box);
    const on = box && box.show && samples();
    el.classList.toggle("empty", !on);
    el.classList.toggle("big", !!big);
    el.innerHTML = on ? `<div class="msgs">${CHAT.map(([who, text]) =>
      `<div class="msg"><b>${esc(who)}</b> ${esc(text)}</div>`).join("")}</div>` : "";
    // drop the oldest messages until the card fits its box, so no line is ever cut in half
    const msgs = el.querySelector(".msgs");
    while (msgs && msgs.children.length > 1 && msgs.offsetHeight > el.clientHeight) msgs.firstElementChild.remove();
  }
  function alert(el, box) {
    filled(el, box);
    const on = box && box.show && samples();
    el.classList.toggle("empty", !on);
    el.innerHTML = on ? `<div class="kind">New member</div><div class="who">teacup</div>` : "";
  }
  // the camera is an OBS source: we draw its frame; /preview also fills it so the space shows
  function cam(el, box) {
    filled(el, box);
    el.classList.toggle("sample", samples());
    el.innerHTML = samples() ? "<span>Camera</span>" : "";
  }

  return { scene, scaled, filled, framed, chat, alert, cam, samples, esc };
})();
