// A screen's countdown (live/screens.py), read the same way by the OBS page and the dashboard.
const Countdown = {
  // whole seconds left
  left: s => Math.max(0, Math.ceil(s.end == null ? s.left : s.end - Date.now() / 1000)),
  text(t) {
    const p = n => String(n).padStart(2, "0"), h = Math.floor(t / 3600);
    return (h ? `${h}:` : "") + `${p(Math.floor(t % 3600 / 60))}:${p(t % 60)}`;
  },
};
