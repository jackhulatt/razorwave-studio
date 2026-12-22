const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function fixture() {
  const ctx = {data: {}, days: 7, healthSummary: () => "", states: {failed:["Failed"]}};
  for (const file of ["../brief/common", "home"]) {
    vm.runInNewContext(fs.readFileSync(__dirname + "/../dashboard/studio/" + file + ".js","utf8"),ctx);
  }
  return ctx;
}

test("complete comparisons use absolute subscriber changes and handle zero and missing figures", () => {
  const {comparison} = fixture();
  for (const n of [7,28,90]) {
    const rows = Array.from({length:2*n}, (_,i) => i<n ?
      {hours:2,views:0,subs:-1} : {hours:3,views:1,subs:1});
    assert.equal(comparison(rows,n,"hours").change, "+50%");
    assert.equal(comparison(rows,n,"views").change, "+" + n);
    assert.equal(comparison(rows,n,"subs").change, "+" + 2*n);
    rows[0].hours = null;
    assert.equal(comparison(rows,n,"hours"), null);
    assert.equal(comparison(rows.slice(1),n,"views"), null);
  }
});

test("priorities escape source text and resurface changed evidence without browser storage", () => {
  const ctx = fixture();
  ctx.data = undefined;
  const check = {group:"Collection",name:"Daily",state:"failed",latest:"a",detail:"<example>"};
  ctx.health = {checks:[check]};
  assert.match(ctx.priorities(), /&lt;example&gt;/);
  ctx.preferences().dismissed.push("Collection/Daily/failed/a");
  assert.doesNotMatch(ctx.priorities(), /Daily/);
  check.latest = "b";
  assert.match(ctx.priorities(), /Daily/);
});

test("latest broadcast excludes imported games and keeps unsampled peaks missing", () => {
  const ctx = fixture();
  Object.assign(ctx,{badge:String,when:String,val:v => v ?? "—"});
  vm.runInNewContext('extras.streams = [{metadata:{source:"archive"}},{metadata:{title:"<OBS>"},session_id:"abc",youtube_peak:0}]',ctx);
  assert.match(ctx.latestStream(), /&lt;OBS&gt;/);
  assert.match(ctx.latestStream(), /YouTube 0 · Twitch —/);
});
