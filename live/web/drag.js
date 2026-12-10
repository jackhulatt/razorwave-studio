// Moving things on a 2560x1440 stage in /preview ("Move widget and panels"). Never active on stream.
// attach(el, stage, onDrop): stage.dataset.k holds the page's current scale; onDrop(x, y) gets stage pixels.
const LiveDrag = (() => {
  function enabled() {
    return !!(window.LiveBus && LiveBus.preview && LiveBus.ui && LiveBus.ui.move);
  }

  function attach(el, stage, onDrop) {
    let d = null;
    el.addEventListener("pointerdown", ev => {
      if (!enabled()) return;
      const k = parseFloat(stage.dataset.k) || 1;
      d = { k, x0: ev.clientX, y0: ev.clientY, left: el.offsetLeft, top: el.offsetTop };
      el.classList.add("dragging");
      el.setPointerCapture(ev.pointerId);
    });
    el.addEventListener("pointermove", ev => {
      if (!d) return;
      d.x = Math.round(Math.max(0, Math.min(2560 - 40, d.left + (ev.clientX - d.x0) / d.k)));
      d.y = Math.round(Math.max(0, Math.min(1440 - 40, d.top + (ev.clientY - d.y0) / d.k)));
      el.style.left = d.x + "px";
      el.style.top = d.y + "px";
    });
    el.addEventListener("pointerup", () => {
      if (!d) return;
      const { x, y } = d;
      d = null;
      el.classList.remove("dragging");
      if (x !== undefined) onDrop(x, y);
    });
  }

  return { attach, enabled, dragging: el => el.classList.contains("dragging") };
})();
