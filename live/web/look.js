// The stream look: style, font and the framed port's backdrop colour (settings.look,
// checked by live/app.py; tried and saved in /preview). Every stream page calls StreamLook.apply(live)
// on each draw; it only touches the page when something changed.
//
// Only entries marked google need an internet connection.
(function () {
  const FONTS = {
    montserrat: { name: "Montserrat", sans: "Montserrat", display: "Montserrat", weight: 740 },
    inter:    { name: "Inter", display: "Inter", weight: 800 },
    anton:    { name: "Anton + Inter (old)", display: "Anton", weight: 400 },
    nunito:   { name: "Nunito", sans: "Nunito", display: "Nunito", weight: 800 },
    lexend:   { name: "Lexend", sans: "Lexend", display: "Lexend", weight: 700, google: "Lexend:wght@400;500;600;700;800" },
    atkinson: { name: "Atkinson Hyperlegible", sans: "Atkinson Hyperlegible", display: "Atkinson Hyperlegible", weight: 700,
                google: "Atkinson+Hyperlegible:wght@400;700" },
    fredoka:  { name: "Fredoka + Nunito", sans: "Nunito", display: "Fredoka", weight: 600 },
    rubik:    { name: "Rubik", sans: "Rubik", display: "Rubik", weight: 700, google: "Rubik:wght@400;500;600;700;800;900" },
    outfit:   { name: "Outfit", sans: "Outfit", display: "Outfit", weight: 700, google: "Outfit:wght@400;500;600;700;800;900" },
  };
  const BACKDROPS = { charcoal: "#0e1620", nightfall: "#0a0719", slate: "#2a313b", navy: "#1d2a3a", plum: "#3a2a3e", paper: "#f3eee5" };
  const DEFAULT = { style: "nightfall", font: "montserrat", backdrop: "nightfall" };
  // what each style's button in /preview also sets
  const PRESETS = { combined: { ...DEFAULT, style: "combined", backdrop: "charcoal" }, nightfall: DEFAULT };
  // Nightfall is Combined's layout in its own colours (docs/build/16-overlay-look.md): it has both classes
  const CLASSES = { soft: ["soft"], flat: ["flat"], combined: ["combined"], nightfall: ["combined", "nightfall"] };
  // Nightfall's skies in the order of live/sky.py, and the port's backdrop leaning the same way
  const SKIES = { sunset: "#0c0716", dusk: BACKDROPS.nightfall, night: "#050513", "first-light": "#060918",
    sunrise: "#090a19", daylight: "#050d1b", afternoon: "#070b1a", golden: "#0e0716" };
  let drawn = "";

  // Combined's layout, whichever colours it's in
  const combined = live => (CLASSES[live?.settings?.look?.style] || []).includes("combined");

  const nightfall = live => live?.settings?.look?.style === "nightfall";

  const sky = live => Object.keys(SKIES)[live?.sky ?? 1] || "dusk";

  // port: a page between battles, which leans with the sky. In battle Nightfall is always dusk
  function apply(live, port = false) {
    const look = { ...DEFAULT, ...(((live || {}).settings || {}).look || {}) };
    const now = nightfall({ settings: { look } }) ? port ? sky(live) : "dusk" : "";
    const key = JSON.stringify([look, now]);
    if (key === drawn) return;
    drawn = key;
    const f = FONTS[look.font] || FONTS.inter, root = document.documentElement;
    for (const c of Object.keys(CLASSES)) root.classList.toggle("look-" + c, (CLASSES[look.style] || []).includes(c));
    if (now) root.dataset.sky = now; else delete root.dataset.sky;
    if (f.google && !document.getElementById(`font-${look.font}`)) {
      const l = document.createElement("link");
      l.id = `font-${look.font}`; l.rel = "stylesheet";
      l.href = `https://fonts.googleapis.com/css2?family=${f.google}&display=swap`;
      document.head.appendChild(l);
    }
    // headings use the font's own display face in both styles; only Anton is set in capitals
    const caps = f.display === "Anton";
    root.style.setProperty("--sans", `"${f.sans || "Inter"}", "Inter", Arial, sans-serif`);
    root.style.setProperty("--display", `"${f.display}", "Inter", Arial, sans-serif`);
    root.style.setProperty("--display-weight", f.weight);
    root.style.setProperty("--display-case", caps ? "uppercase" : "none");
    if (caps) root.style.removeProperty("--display-lh"); else root.style.setProperty("--display-lh", 1.08);
    root.style.setProperty("--backdrop", now && look.backdrop === "nightfall" ? SKIES[now]
      : BACKDROPS[look.backdrop] || BACKDROPS.slate);
  }

  window.StreamLook = { apply, combined, nightfall, sky, FONTS, BACKDROPS, SKIES, DEFAULT, PRESETS };
})();
