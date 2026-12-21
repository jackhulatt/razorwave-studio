// Run with node --test tests/studio_catalogue.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = (name) => fs.readFileSync(`${__dirname}/../dashboard/studio/${name}.js`, "utf8");

test("Formats embeds the root and named reports retain their paths", () => {
  const js = source("studio");
  const context = { document: { body: { dataset: { analytics: "/analytics/" } } }, esc: String };
  vm.runInNewContext(js.slice(js.indexOf("const analyticsPages"), js.indexOf("const PACE")), context);
  context.report = "formats";
  assert.ok(context.analytics().includes('src="/analytics/?embed=true"'));
  context.report = "engagement";
  assert.ok(context.analytics().includes('src="/analytics/engagement?embed=true"'));
});

test("only visible suggestions are saved, partial failure allows retry and manual choices survive", async () => {
  const ids = ["a", "b", "hidden"];
  const data = {
    suggestions: Object.fromEntries(ids.map((id) => [id, { format: "guide" }])),
    videos: ids.map((id) => ({ id })),
    formats: { guide: "Guide" },
  };
  const rows = ids.slice(0, 2).map((video) => {
    const fields = { select: { value: "" }, input: { value: "", validity: {} } };
    return { isConnected: true, dataset: { video }, querySelector: (key) => (fields[key] ??= {}) };
  });
  const button = {}, status = {}, writes = [];
  const context = {
    data, clearTimeout, setTimeout: () => {},
    document: { querySelectorAll: () => rows },
    $: (selector) => selector === "#batchStatus" ? status : selector.includes("acceptAll") ? button : {},
    post: async (_, edit) => {
      writes.push(edit.id);
      return { ok: writes.length !== 2 };
    },
  };
  const js = source("strategy");
  vm.runInNewContext(js.slice(js.indexOf("const catalogueTabs")), context);
  context.updateCatalogueActions();
  assert.equal(button.textContent, "Use all 2 visible");
  await context.acceptAll(button);
  assert.match(status.textContent, /Stopped.*1 of 2/);
  assert.equal(button.disabled, false);
  assert.equal(button.textContent, "Use all 1 visible");
  await context.acceptAll(button);
  assert.deepEqual(writes, ["a", "b", "b"]);
  assert.equal(button.hidden, true);
  data.suggestions.a = { format: "other" };
  assert.equal(await context.saveCatalogue(rows[0], true), false);
  assert.equal(writes.length, 3);
});
