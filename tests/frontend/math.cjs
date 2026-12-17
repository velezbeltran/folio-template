// Exercise the same preview tokenizer and KaTeX version as the live composer.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const katex = require("../../frontend/vendor/katex/katex.min.js");
const hint = {};
const ctx = {
  document: {createElement: () => ({classList:{add() {}}})},
  katex: {render(tex, el, options) {
    el.tex = tex;
    el.display = options.displayMode;
    el.html = katex.renderToString(tex, options);
  }},
  $: () => hint,
};
vm.runInNewContext(fs.readFileSync("frontend/math.js","utf8"), ctx);
function preview(text) {
  const parts=[];
  ctx.composeMath({append(p) {parts.push(p);}},text,true);
  return parts.filter(p=>p.html);
}
const original = String.raw`\|\tilde f-f\|_1\leq 10^{-6}.`;
const eq = preview("$$"+original+"$$")[0];
assert.equal(eq.tex,original);
assert.match(eq.html,/class="accent/);
assert.equal(eq.display,true);
assert.equal(preview("Here is $x^2")[0].tex,"x^2");
assert.equal(hint.textContent, "Close with $");
assert.equal(preview("Here is $x^2$.")[0].display,false);
assert.equal(hint.textContent,"");
assert.equal(preview("Here is \\(x\\) and \\[\\int_0^1 f(x)\\,dx\\]")[1].display,true);
assert.equal(preview("Bad $\\frac{1}$ and good $x$")[0].tex,"x");
assert.equal(preview("`$x$` and \\$5").length,0);
assert.equal(preview("$\\frac{1}{x}$")[0].tex,"\\frac{1}{x}");
assert.doesNotMatch(preview("$\\href{https://example.com}{x}$")[0].html,/<a /);
console.log("PASS LaTeX preview, accents, delimiters and unfinished math");
