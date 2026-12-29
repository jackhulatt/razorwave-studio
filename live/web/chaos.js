// Gives the chaos display Nightfall's look. The page is chaos/web/overlay.html, which also runs without the live
// app, so live/server.py adds this and chaos.css to it. In every other look it keeps its own. Hidden until the
// look is known.
(function () {
  "use strict";
  const page = document.documentElement;
  page.classList.add("look-waiting");
  LiveBus.on((kind, module, live) => {
    if (kind !== "st" || module !== "live") return;
    StreamLook.apply(live);
    if (!StreamLook.nightfall(live)) page.classList.remove("look-combined", "look-soft", "look-flat");
    page.classList.remove("look-waiting");
  });
})();
