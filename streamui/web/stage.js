// Shared overlay helpers for Razorwave stream tools.
//   fitStage()  scale the 1920x1080 #stage to the browser source size (drawn natively at 1440p, not stretched)
//   fitText(el, maxWidth, base, min)  shrink a single-line label until it fits
const StreamUI = (() => {
  function fitStage() {
    const stage = document.getElementById("stage");
    if (!stage) return;
    const k = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
    stage.style.transform = `scale(${k})`;
  }
  addEventListener("resize", fitStage);
  addEventListener("DOMContentLoaded", fitStage);

  function fitText(el, maxWidth, base, min = 22) {
    let size = base;
    el.style.fontSize = size + "px";
    while (el.scrollWidth > maxWidth && size > min) { size -= 2; el.style.fontSize = size + "px"; }
  }

  return { fitStage, fitText };
})();
