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

test("every colour the drawings use is in the look", () => {
  const css = web("look.css"), names = SIZES.flatMap((size) => ["wows", "wot"].flatMap((title) =>
    [...Scene.back(live("nightfall", title), size).matchAll(/var\((--[\w-]+)\)/g)].map((m) => m[1])));
  const block = css.slice(css.indexOf("html.look-nightfall {"));
  for (const name of new Set([...names, "--foam"]).values()) {
    if (name !== "--u") assert.ok(block.includes(`${name}: #`), name);
  }
});
