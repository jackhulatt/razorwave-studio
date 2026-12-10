// The stream look: style (soft | flat), font and the framed port's backdrop colour (settings.look,
// checked by live/app.py; tried and saved in /preview). Every stream page calls StreamLook.apply(live)
// on each draw; it only touches the page when something changed.
//
// Fonts: Inter, Anton, Fredoka and Nunito are bundled (/fonts, flat.css). Jack picked Fredoka + Nunito
// (10 Dec). The rest are still on trial from Google Fonts, so they need the internet.
(function () {
  const FONTS = {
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
  const BACKDROPS = { slate: "#2a313b", navy: "#1d2a3a", plum: "#3a2a3e", paper: "#f3eee5" };
  const DEFAULT = { style: "flat", font: "fredoka", backdrop: "slate" };   // Jack, 10 Dec
  let drawn = "";

  function apply(live) {
    const look = { ...DEFAULT, ...(((live || {}).settings || {}).look || {}) };
    const key = JSON.stringify(look);
    if (key === drawn) return;
    drawn = key;
    const f = FONTS[look.font] || FONTS.inter, root = document.documentElement;
    root.classList.toggle("look-soft", look.style === "soft");
    root.classList.toggle("look-flat", look.style !== "soft");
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
    root.style.setProperty("--backdrop", BACKDROPS[look.backdrop] || BACKDROPS.slate);
  }

  window.StreamLook = { apply, FONTS, BACKDROPS, DEFAULT };
})();
