// The live feed on the page side: one /feed connection per browser page, shared with its iframes.
//
//   <script src="/live/web/bus.js"></script>                  live pages: window.LiveBus
//   <script src="/live/web/bus.js" data-preview="1"></script>  /preview: a bus fed with fake data, never connected
//   <script src="/live/web/bus.js" data-feed="chaos"></script> added by the server to the old chaos/selector
//        pages: their EventSource("/events") and fetch("/api/...", "/state") are pointed at the shared feed
//
// LiveBus.on(fn) → fn(kind, module, data) with kind "st" (state), "ev" (event), "conn" (true/false),
// "ui" (preview controls). The current states are replayed to a new listener. Returns an unsubscribe.
// LiveBus.post(module, cmd, body) → Promise of the JSON reply (rejects with the error message).
// In preview nothing is sent: posts go to LiveBus.onPreviewPost (or are refused).
(function () {
  "use strict";
  const script = document.currentScript;
  const nativeFetch = window.fetch.bind(window);
  const NativeES = window.EventSource;

  function parentBus() {
    let w = window;
    try {
      while (w.parent && w.parent !== w) {
        w = w.parent;
        if (w.LiveBus) return w.LiveBus;
      }
    } catch (e) { /* another origin: make our own */ }
    return null;
  }

  function createBus(preview) {
    const subs = new Set();
    const bus = {
      preview, states: {}, connected: false, ui: {},
      on(fn) {
        subs.add(fn);
        setTimeout(() => {
          if (!subs.has(fn)) return;
          for (const m of Object.keys(bus.states)) safe(fn, "st", m, bus.states[m]);
          safe(fn, "conn", null, bus.connected || bus.preview);
        }, 0);
        return () => subs.delete(fn);
      },
      deliver(kind, m, data) {
        if (kind === "st") bus.states[m] = data;
        if (kind === "conn") bus.connected = data;
        for (const fn of Array.from(subs)) safe(fn, kind, m, data);
      },
      // a WebSocket, not SSE: OBS's browser sources share one browser, which allows only 6 HTTP
      // connections to one site, and every overlay element is its own source (live/feed.py)
      connect(path) {
        // While the app is closed, ask with a plain request whether it's back, and only then open the
        // WebSocket: browsers make a site's failed WebSockets wait longer each time (Firefox up to a
        // minute, even after a refresh), which left the dashboard empty long after the app had started.
        const again = () => setTimeout(async () => {
          try { await nativeFetch("/live/ping", { cache: "no-store" }); } catch (e) { return again(); }
          open();
        }, 1000);
        const open = () => {
          const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path || "/feed"}`);
          ws.onopen = () => bus.deliver("conn", null, true);
          ws.onmessage = e => {
            const d = JSON.parse(e.data);
            if (d.k === "hi") {
              // the app restarted (maybe with new page code): reload, so OBS sources need no refresh
              if (bus.boot && bus.boot !== d.boot) { ws.onclose = null; ws.close(); location.reload(); return; }
              bus.boot = d.boot;
              return;
            }
            if (d.k === "st") bus.deliver("st", d.m, d.s); else if (d.k === "ev") bus.deliver("ev", d.m, d.e);
          };
          ws.onclose = () => {
            if (bus.connected) bus.deliver("conn", null, false);
            again();
          };
          bus.source = ws;
        };
        open();
      },
      async post(module, cmd, body) {
        if (bus.preview) {
          if (bus.onPreviewPost) return bus.onPreviewPost(module, cmd, body || {});
          throw new Error("Preview: nothing is sent");
        }
        const r = await nativeFetch(`/api/${module}/${cmd}`, {
          method: "POST", headers: { "X-Live": "1", "Content-Type": "application/json" },
          body: JSON.stringify(body || {}),
        });
        let data = {};
        try { data = await r.json(); } catch (e) { data = { ok: false, error: `HTTP ${r.status}` }; }
        if (!r.ok || data.ok === false) throw new Error(data.error || `HTTP ${r.status}`);
        return data;
      },
    };
    function safe(fn, kind, m, data) {
      try { fn(kind, m, data); } catch (e) { subs.delete(fn); console.error(e); }   // a page that went away
    }
    return bus;
  }

  let bus = parentBus();
  if (!bus) {
    bus = createBus(!!(script && script.dataset.preview));
    if (!bus.preview) bus.connect("/feed");
  }
  window.LiveBus = bus;

  // ---- shim for the old chaos / selector pages ----------------------------------------------
  const module = script && script.dataset.feed;
  if (!module) return;

  function FakeEventSource(url) {
    this.url = url;
    this.readyState = 0;
    this.listeners = {};
    this.onopen = this.onerror = this.onmessage = null;
    setTimeout(() => {                 // after the page has added its listeners
      this.readyState = 1;
      this._off = bus.on((kind, m, data) => {
        if (kind === "conn") return this._fire(data ? "open" : "error", {});
        if (m !== module) return;
        if (kind === "st") this._fire("state", { data: JSON.stringify(data) });
        else if (kind === "ev") this._fire(module, { data: JSON.stringify(data) });
      });
    }, 0);
  }
  FakeEventSource.prototype.addEventListener = function (name, fn) {
    (this.listeners[name] = this.listeners[name] || []).push(fn);
  };
  FakeEventSource.prototype.removeEventListener = function (name, fn) {
    this.listeners[name] = (this.listeners[name] || []).filter(f => f !== fn);
  };
  FakeEventSource.prototype._fire = function (name, ev) {
    for (const fn of this.listeners[name] || []) fn(ev);
    const prop = this["on" + name];
    if (typeof prop === "function") prop(ev);
  };
  FakeEventSource.prototype.close = function () { if (this._off) this._off(); this.readyState = 2; };

  window.EventSource = function (url, opts) {
    const path = String(url).split("?")[0];
    return path === "/events" ? new FakeEventSource(url) : new NativeES(url, opts);
  };

  const json = (data, status) => new Response(JSON.stringify(data),
    { status: status || 200, headers: { "Content-Type": "application/json" } });
  window.fetch = function (input, init) {
    let url = typeof input === "string" ? input : input.url;
    const method = ((init && init.method) || "GET").toUpperCase();
    if (url === "/state") {
      if (bus.preview) return Promise.resolve(json(bus.states[module] || {}));
      url = `/${module}/state`;
    } else if (url.startsWith("/api/")) {
      url = `/api/${module}/${url.slice(5)}`;
    }
    if (bus.preview && method !== "GET") return Promise.resolve(json({ ok: false, error: "Preview: nothing is sent" }));
    return nativeFetch(url, init);
  };

  // Wargaming won't show its sign-in page inside a frame: open it in a new tab instead.
  document.addEventListener("click", ev => {
    const a = ev.target.closest && ev.target.closest('a[href^="/auth/"]');
    if (a && window.top !== window) { ev.preventDefault(); window.open(a.getAttribute("href"), "_blank"); }
  }, true);
})();
