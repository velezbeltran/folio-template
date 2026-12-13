// Run the actual bundled script with a small DOM shim. No browser or model required.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync("dist/demo/index.html", "utf8");
const code = html.match(/<script>([\s\S]+)<\/script>/)[1];
const data = JSON.parse(code.match(/const D=(.+);/)[1]);

function page(source, fetch) {
  const elements = {}, listeners = {};
  const get = (id) => elements[id] ??= {focus(){}, scrollIntoView(){}};
  const ctx = {
    document: {getElementById: get, body: {classList: {toggle(){}}},
      addEventListener: (name, fn) => listeners[name] = fn},
    window: {scrollTo(){}}, location: {pathname: "/test"},
    clearTimeout, setTimeout, fetch
  };
  vm.runInNewContext(source, ctx);
  return {act: ctx.act, content: () => get("app").innerHTML, listeners};
}

async function main() {
  const demo = page(code);
  assert.match(demo.content(), /choose a sample reply/i);
  demo.act("example");
  assert.match(demo.content(), /pairs of coefficients/);
  demo.act("restart");
  demo.act("intuition");
  assert.match(demo.content(), /walking along/);
  demo.act("book");
  assert.match(demo.content(), /iframe.*least-squares\.pdf/);
  assert.equal(fs.readFileSync("dist/demo/least-squares.pdf").subarray(0, 4).toString(), "%PDF");
  demo.act("progress");
  assert.match(demo.content(), /2 of 4 goals reached/);
  assert.match(demo.content(), /<strong>8<\/strong> \/ 20/);

  Object.assign(data, {mode: "live", version: "1", messages: []});
  data.state.prior = {scores: {kernel: {level: 3, evidence: "Previous attempt"}}};
  const calls = [];
  const live = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(data) + ";"),
    async (_, {body}) => {
      const p = JSON.parse(body);
      calls.push(p);
      return {ok: true, json: async () => ({...data, messages: [["Tutor", "Start with geometry?"]]})};
    });
  await new Promise(setImmediate);
  assert.equal(calls[0].action, "start");
  assert.match(live.content(), /Start with geometry/);
  live.listeners.input({target: {id: "draft", value: "Another topic"}});
  await live.act("send");
  assert.equal(calls[1].text, "Another topic");
  live.act("progress");
  assert.match(live.content(), /Previous attempt/);
  await live.act("focus/fitted");
  assert.equal(calls[2].skill, "fitted");
  console.log("PASS offline choices, PDF, progress, live opening and topic changes");
}
main().catch(e => {console.error(e); process.exitCode = 1;});
