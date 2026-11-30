// The chat answer renderer (md() in app.js): tables, math, code, citations. Run: node tests/test_md.mjs
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";

const src = readFileSync(new URL("../hanpaper/static/app.js", import.meta.url), "utf8");
const start = src.indexOf("function md(src)");
const end = src.indexOf("/* ================================================================== dialogs");
assert.ok(start > 0 && end > start, "md() not found in app.js");
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const app = { units: new Map([["u1", { page: 2, text: "x" }]]) };
const md = new Function("esc", "app", src.slice(start, end) + "\nreturn md;")(esc, app);

let n = 0;
const t = (name, fn) => { fn(); n++; console.log("ok -", name); };

t("table with alignment", () => {
  const out = md("| 모델 | 정확도 |\n|---|---:|\n| A | **91%** |");
  assert.match(out, /<table><thead><tr><th>모델<\/th><th style="text-align:right">정확도<\/th>/);
  assert.match(out, /<td style="text-align:right"><b>91%<\/b><\/td>/);
});
t("pipes in a sentence are not a table", () => {
  assert.doesNotMatch(md("a | b"), /<table>/);
  assert.doesNotMatch(md("a | b\n\nc | d"), /<table>/);
  assert.doesNotMatch(md("a | b\n---\nnext"), /<table>/);       // a horizontal rule is not a separator row
});
t("table rows separated by blank lines", () => {
  const out = md("기관별 장비\n\n| 항목 | 기관 1 | 기관 2 |\n\n|:---|:---:|:---:|\n\n| 제조사 | Siemens | GE |\n\n| 두께 | 1.0 mm | **1.25 mm** |\n\n그래도 깨지면");
  assert.match(out, /<th>항목<\/th><th style="text-align:center">기관 1<\/th>/);
  assert.equal((out.match(/<tr>/g) || []).length, 3);
  assert.match(out, /<td style="text-align:center"><b>1.25 mm<\/b><\/td>/);
  assert.match(out, /<p>기관별 장비<\/p>/);
  assert.match(out, /<p>그래도 깨지면<\/p>/);
});
t("table without outer pipes", () => {
  const out = md("항목 | 값\n---|---\na | 1\nb | 2");
  assert.match(out, /<th>항목<\/th><th>값<\/th>/);
  assert.equal((out.match(/<tr>/g) || []).length, 3);
});
t("inline and display math", () => {
  const out = md("식 $T_i = D_i / B$ 와\n$$\\sum_i x_i$$");
  assert.match(out, /<span class="tex">T_i = D_i \/ B<\/span>/);
  assert.match(out, /<span class="tex d">\\sum_i x_i<\/span>/);
});
t("math with | inside a table cell", () => {
  const out = md("| a | b |\n|---|---|\n| $|x|$ | 1 |");
  assert.match(out, /<td><span class="tex">\|x\|<\/span><\/td><td>1<\/td>/);
});
t("prices are not math", () => {
  const out = md("가격은 $5 에서 $10 사이, \\$3 도");
  assert.doesNotMatch(out, /class="tex"/);
  assert.match(out, /\$3/);
});
t("code keeps dollars and markup", () => {
  const out = md("`$x$ <b>`");
  assert.match(out, /<code>\$x\$ &lt;b&gt;<\/code>/);
});
t("citations", () => {
  assert.match(md("근거 [¶u1]"), /<span class="cite" data-id="u1"[^>]*>¶3쪽<\/span>/);
});
t("html is escaped", () => {
  assert.doesNotMatch(md("<script>alert(1)</script>"), /<script>/);
});
console.log(`${n} passed`);
