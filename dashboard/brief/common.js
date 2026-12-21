"use strict";
const $ = (s) => document.querySelector(s);

const fmt = (x) => x.toLocaleString("en-GB", { maximumFractionDigits: 1 });
const date = (d) =>
  new Date(d + "T12:00:00").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
const esc = (x) =>
  String(x)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

function button(label, action, id = "", cls = "") {
  return `<button class="${cls}" data-action="${action}" data-id="${esc(id)}">${label}</button>`;
}
function controls(options, current, action) {
  return (
    '<div class="controls">' +
    options
      .map(
        (x) =>
          `<button data-action="${action}" data-id="${x}" aria-pressed="${x === current}">${x}${action === "days" ? " days" : ""}</button>`,
      )
      .join("") +
    "</div>"
  );
}
function chart() {
  const series = data.periods[days];
  if (!series)
    return "<section>Two complete weeks of channel data are needed for comparisons.</section>";
  const values = series.map((r) => r[metric]);
  const picker = `<select aria-label="Channel metric" id="metric">${Object.entries({
    hours: "Watch hours",
    views: "Views",
    subs: "Net subscribers",
  })
    .map(([k, v]) => `<option value="${k}" ${metric === k ? "selected" : ""}>${v}</option>`)
    .join("")}</select>`;
  if (values.includes(null))
    return `<section>${picker}<p>Some daily figures are missing for this metric.</p></section>`;
  const prev = values.slice(0, days),
    now = values.slice(days);
  const sum = (a) => a.reduce((x, y) => x + y, 0);
  const diff = sum(now) - sum(prev);
  const delta = metric === "subs" || sum(prev) === 0 ? fmt(diff) : fmt((diff / sum(prev)) * 100) + "%";
  const high = Math.max(1, ...values),
    low = Math.min(0, ...values);
  const x = (i) => (i * 490) / (days - 1),
    y = (v) => 145 - (136 * (v - low)) / (high - low);
  const points = (a) => a.map((v, i) => x(i) + "," + y(v)).join(" ");
  // Uploads and streams in the current period, as small marks along the bottom.
  const start = series[days].day;
  const offset = (d) => Math.round((new Date(d + "T12:00:00") - new Date(start + "T12:00:00")) / 864e5);
  const marks = (data.videos || [])
    .filter((v) => v.date >= start && v.date <= data.end)
    .map((v) => {
      const cx = x(offset(v.date)),
        live = v.kind === "live";
      const shape = live
        ? `<path d="M${cx} 141l5 5-5 5-5-5z" fill="#f47230"/>`
        : `<path d="M${cx} 141l5 9h-10z" fill="#5644c8"/>`;
      return `<g class="mark">${shape}<title>${date(v.date)} · ${live ? "Stream" : "Upload"}: ${esc(v.title)}</title></g>`;
    })
    .join("");
  return `<section class="chart"><div class="row"><h2>Channel pulse</h2>${picker}</div>
    <p><span class="value" style="color:var(--ink)">${fmt(sum(now))}</span>
    <b class="${diff < 0 ? "negative" : "positive"}">${diff > 0 ? "+" : ""}${delta}</b> vs previous ${days} days</p>
    <svg viewBox="-4 0 498 154" role="img" aria-label="Daily ${metric} for two consecutive periods">
      <defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#5644c8" stop-opacity=".26"/><stop offset="1" stop-color="#5644c8" stop-opacity=".02"/></linearGradient></defs>
      ${[9, 54, 99, 145].map((v) => `<path d="M0 ${v}H490" stroke="#e4e4f1"/>`).join("")}
      <polygon points="0,${y(0)} ${points(now)} 490,${y(0)}" fill="url(#fill)"/>
      <polyline points="${points(prev)}" fill="none" stroke="#bbb5de" stroke-width="2.5" stroke-dasharray="5 4"/>
      <polyline points="${points(now)}" fill="none" stroke="#5644c8" stroke-linejoin="round" stroke-width="3"/>
      ${now.map((v, i) => `<rect x="${x(i) - 245 / (days - 1)}" width="${490 / (days - 1)}" height="150" fill="transparent"><title>${date(series[i + days].day)} · ${fmt(v)}&#10;${date(series[i].day)} · ${fmt(prev[i])}</title></rect>`).join("")}
      ${marks}
    </svg>
    <div class="legend"><span><i></i>${date(series[days].day)} – ${date(data.end)}</span><span><i></i>Previous · ${fmt(sum(prev))}</span>${marks ? '<span class="marks">▲ Upload ◆ Stream</span>' : ""}</div>
    ${metric === "views" && series[0].day < "2026-08-27" && data.end >= "2026-08-27" ? "<small>View counting changed on 27 Aug 2026. Compare hours instead.</small>" : ""}
  </section>`;
}
function suggestion(v) {
  const subject = v.title.split(/ – | \| /)[0];
  if (v.action === "Review") {
    if (v.hookMedian != null && v.hookMedian - v.hook >= 0.08)
      return [
        "Review the opening",
        "Retention around 30 seconds trails comparable uploads by " +
          fmt((v.hookMedian - v.hook) * 100) +
          " percentage points. Check how long it takes to deliver the title’s promise.",
      ];
    return [
      "Check the reach",
      "Compare first-month impressions and click-through rate with the other " +
        v.format +
        " uploads in Studio before deciding whether to change the packaging.",
    ];
  }
  if (
    v.format === "Idiot's Guide" &&
    v.title.includes(" – ") &&
    !subject.toLowerCase().includes("guide")
  )
    return [
      `Revisit ${subject}`,
      `Try a short follow-up on the mistakes you still make in ${subject}. Check recent comments for a question the guide missed.`,
    ];
  if (v.format === "Buyer's guide")
    return [
      "Revisit the verdict",
      "Would you still spend the resources today? Compare your original verdict with one current alternative.",
    ];
  if (v.format === "Stream VOD")
    return ["Cut a highlight", "Look for a retention peak that works as a standalone challenge clip."];
  if (v.format === "Short")
    return ["Try a second cut", "Look for another replay with the same setup and a different ending."];
  return [
    "Test a follow-up",
    "Review the biggest retention peak and check whether it could carry a standalone video.",
  ];
}

const method = `<details><summary>How are suggestions chosen?</summary>
<p>Public uploads from the last 365 days appear newest first. We compare the first 28 days of watch hours against the median of at least three other public uploads with the same game, format and content type across the catalogue. Each needs 28 reported days.</p>
<p>Follow-up starts at 1.5× the median. Review applies at 0.6× or below. Small samples, upload timing and changing audience size can affect results. Treat these as editing prompts. The figures alone cannot explain demand or retention.</p></details>`;

function modal(html) {
  $("article").innerHTML = html;
  $("dialog").showModal();
}
