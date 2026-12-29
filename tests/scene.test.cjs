// Run with node --test tests/scene.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const web = (name) => fs.readFileSync(`${__dirname}/../live/web/${name}`, "utf8");

const context = { window: {} };
vm.runInNewContext(web("look.js"), context);
context.StreamLook = context.window.StreamLook;
vm.runInNewContext(`${web("scene.js")}; globalThis.Scene = Scene;`, context);
const { Scene } = context;
const live = (style, title = "wows") => ({ title, settings: { look: { style } } });
const SIZES = ["card", "grind", "strip"];

test("the other looks draw nothing and keep their own pictures", () => {
  for (const style of ["combined", "soft", "flat", undefined]) {
    for (const size of SIZES) assert.equal(Scene.back(live(style), size), "");
    assert.equal(Scene.pic(live(style), "/ship.png"), null);
  }
});

test("ships get a sea and tanks get ground, with a sun on neither", () => {
  for (const size of SIZES) {
    const sea = Scene.back(live("nightfall"), size), ground = Scene.back(live("nightfall", "wot"), size);
    assert.ok(sea.includes('data-kind="sea"') && sea.includes("--ripple") && !sea.includes("--fold-1"));
    assert.ok(ground.includes('data-kind="ground"') && ground.includes("--fold-1") && !ground.includes("--ripple"));
  }
});

test("stars stay below the second line of text and off the strip", () => {
  assert.ok(!Scene.back(live("nightfall"), "strip").includes("<circle"));
  const rows = [...Scene.back(live("nightfall"), "card").matchAll(/cy="([\d.]+)"/g)].map((m) => Number(m[1]));
  assert.ok(rows.length && rows.every((y) => y > 170 && y < 300));
});

test("a picture's address can't break out of the page", () => {
  assert.ok(!Scene.pic(live("nightfall"), '"><script>').includes("<script>"));
  assert.equal(Scene.pic(live("nightfall"), ""), '<div class="pic"></div>');
});

test("every colour the drawings use is in the look, in every sky", () => {
  const css = web("look.css"), names = new Set(SIZES.flatMap((size) => ["wows", "wot"].flatMap((title) =>
    [...Scene.back(live("nightfall", title), size).matchAll(/var\((--[\w-]+)\)/g)].map((m) => m[1]))));
  names.add("--foam").add("--panel");
  names.delete("--u");
  const block = (start) => { const from = css.indexOf(start); assert.ok(from >= 0, start); return css.slice(from, css.indexOf("}", from)); };
  const base = block("html.look-nightfall {");
  assert.ok(base.includes("--white: var(--panel)"));
  names.delete("--white");
  for (const name of names) assert.ok(base.includes(`${name}: #`), name);
  for (const sky of Object.keys(context.StreamLook.SKIES).filter((s) => s !== "dusk")) {
    const colours = block(`html.look-nightfall[data-sky="${sky}"] {`);
    for (const name of [...names, "--frame"]) assert.ok(colours.includes(`${name}: #`), `${sky} ${name}`);
  }
});

test("stars come out at night and never in the day", () => {
  const stars = (sky) => (Scene.back({ ...live("nightfall"), sky }, "card").match(/<circle/g) || []).length;
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6, 7].map(stars), [4, 7, 16, 3, 0, 0, 0, 0]);
  assert.equal(stars(undefined), 7);
});

test("only pages between battles lean with the sky, and only in Nightfall", () => {
  const set = {}, dataset = {};
  context.document = { documentElement: { dataset, classList: { toggle() {} },
    style: { setProperty: (k, v) => { set[k] = v; }, removeProperty() {} } }, getElementById: () => true };
  const { apply, SKIES } = context.StreamLook;
  const at = (style, port, backdrop = "nightfall") => { apply({ sky: 5, settings: { look: { style, backdrop } } }, port); return [dataset.sky, set["--backdrop"]]; };
  assert.deepEqual(at("nightfall", true), ["daylight", SKIES.daylight]);
  assert.deepEqual(at("nightfall", false), ["dusk", SKIES.dusk]);
  assert.deepEqual(at("nightfall", true, "slate"), ["daylight", "#2a313b"]);
  assert.deepEqual(at("combined", true, "charcoal"), [undefined, "#0e1620"]);
});
