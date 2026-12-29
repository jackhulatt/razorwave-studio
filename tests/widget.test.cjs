// Run with node --test tests/widget.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const web = (name) => fs.readFileSync(`${__dirname}/../live/web/${name}`, "utf8");

const context = { window: {}, document: { createElement: () => ({ getContext: () => ({}) }) } };
vm.runInNewContext(web("look.js"), context);
context.StreamLook = context.window.StreamLook;
vm.runInNewContext(`${web("scene.js")}; globalThis.Scene = Scene;`, context);
vm.runInNewContext(`${web("widget.js")}; globalThis.Widget = Widget;`, context);

const EMIL = { next: "Emil II", need: 184000, xp: 81000, known: true };
function draw({ style = "nightfall", hud = "flat", footer = "grind", now = EMIL, title = "wot", options = {}, topic = "Road to Tier X" } = {}) {
  const el = { querySelector: () => null, querySelectorAll: () => [] };      // nothing to measure here
  context.Widget.render(el, {
    title, mode: "freeplay", phase: "battle", battles: [], grinds: { now },
    current: { n: 7, map: "Malinovka", battle_type: "Random", ship: { name: "Emil I", tier_roman: "VIII", class_short: "HT", nation_label: "Sweden" } },
    settings: { look: { style }, topic: { mode: "text", text: topic }, battle_widget: { footer, ...options } },
  }, hud);
  return el;
}

test("the grind shows the next tank, a bar and a percentage in every look", () => {
  for (const style of ["nightfall", "combined", "soft", "flat"]) {
    const html = draw({ style }).innerHTML;
    assert.ok(html.includes("to Emil II") && html.includes("width:44.0%") && html.includes("<b>44%</b>"), style);
    assert.ok(!html.includes("Road to Tier X"));
  }
});

test("it never says 100% before the XP is there, and says so when it is", () => {
  assert.ok(draw({ now: { ...EMIL, xp: 183999 } }).innerHTML.includes("<b>99%</b>"));
  assert.ok(draw({ now: { ...EMIL, xp: 184000, ready: true } }).innerHTML.includes("Emil II ready to research"));
});

test("with no grind to show, the topic does", () => {
  for (const now of [null, { ...EMIL, known: false }, { ...EMIL, need: null }, { ...EMIL, next: null }, { ...EMIL, researched: true }]) {
    const html = draw({ now }).innerHTML;
    assert.ok(html.includes("Road to Tier X") && !html.includes("w-grind"));
  }
  assert.ok(draw({ title: "wows" }).innerHTML.includes("Road to Tier X"));
});

test("Nightfall has one slash, only with something under it, and only in its own look", () => {
  assert.equal(draw().innerHTML.split("w-slash").length, 2);
  assert.ok(!draw({ footer: "hidden" }).innerHTML.includes("w-slash"));
  assert.ok(!draw({ topic: "", now: null }).innerHTML.includes("w-slash"));
  for (const other of [{ style: "combined" }, { style: "soft" }, { style: "flat" }, { hud: "synthwave" }]) {
    assert.ok(!draw(other).innerHTML.includes("w-slash"));
  }
});

test("the tick boxes still take things off, and text is escaped", () => {
  const off = draw({ options: { number: false, map: false, type: false, tier: false, class: false, nation: false } }).innerHTML;
  assert.ok(!/w-top|w-sub|Battle 7|Malinovka|Sweden/.test(off) && off.includes("Emil I"));
  assert.ok(draw({ now: { ...EMIL, next: "<b>x</b>" } }).innerHTML.includes("to &lt;b&gt;x&lt;/b&gt;"));
});
