// Run the actual bundled script with a small DOM shim. No browser or model required.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync("dist/demo/index.html", "utf8");
const code = html.match(/<script>([\s\S]+)<\/script>/)[1];
const data = JSON.parse(code.match(/const D=(.+);/)[1]);

function page(source, fetch, hash = "") {
  const elements = {}, listeners = {};
  const get = (id) => elements[id] ??= {
    querySelectorAll(){return [];}, focus(){}, scrollIntoView(){}, showModal(){}, close(){},
    setAttribute(k,v){this[k]=v;}, getAttribute(k){return this[k];}
  };
  const ctx = {
    document: {getElementById: get, body: {classList: {toggle(){}}},
      addEventListener: (name, fn) => listeners[name] = fn},
    window: {scrollTo(){}}, location: {pathname: "/test",hash},
    clearTimeout, setTimeout, fetch
  };
  vm.runInNewContext(source, ctx);
  return {get, act: ctx.act, content: () => get("app").innerHTML, listeners};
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
  assert.match(demo.content(), /2 of 4 skills assessed/);
  assert.match(demo.content(), /<strong>8<\/strong> points/);

  Object.assign(data, {mode: "live", version: "1", messages: []});
  data.state.stats.kernel.initial = {level: 3, evidence: "Previous attempt"};
  const baseline = JSON.parse(JSON.stringify(data));
  Object.assign(baseline.state.mastery, {points: 11, maximum: 15, assessed: 3});
  baseline.state.stats.kernel.notes = "Try <another> case";
  Object.assign(baseline.state.stats.kernel, {level: 3, status: "Solve with help", checks: []});
  const sample = () => page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify({...baseline, mode:"demo"}) + ";"));
  const placed = sample();
  placed.act("progress");
  assert.match(placed.content(), /<strong>3\/5<\/strong>/);
  assert.match(placed.content(), /Try &lt;another&gt; case/);
  assert.match(placed.content(), /3 of 4 skills assessed/);
  assert.match(placed.content(), /<strong>11<\/strong> points/);
  assert.doesNotMatch(placed.content(), /provisional|verified here/i);
  Object.assign(baseline.state.mastery, {points: 0, maximum: 0, assessed: 0});
  const fresh = sample();
  fresh.act("progress");
  assert.match(fresh.content(), /0 of 4 skills assessed/);
  assert.doesNotMatch(fresh.content(), /max="0"|0 \/ 0/);
  assert.equal((placed.content().match(/class="skill-row"/g)||[]).length,4);
  assert.doesNotMatch(placed.content(), /criterion|criteria|unlock|demonstration/i);
  assert.ok(placed.content().indexOf("skill-list") < placed.content().indexOf("Goal and scoring"));
  const direct = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(data) + ";"),
    () => {throw new Error("Unexpected tutor turn on Progress");}, "#progress");
  assert.match(direct.content(), /class="skill-list"/);
  const calls = [];
  const live = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(data) + ";"),
    async (_, {body}) => {
      const p = JSON.parse(body);
      calls.push(p);
      if (p.action === "goals") {
        const changes = [{title:"Added goal", before:"", after:"Check uniqueness", reason:"Relate <two> examples."}];
        data.state.updates = [{date:"2026-11-01", changes}];
        return {ok:true, json:async () => ({...data, messages:[["Tutor", "Let's compare two solutions.", changes]]})};
      }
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
  assert.match(live.content(), /Review skills/);
  live.act("progress");
  assert.match(live.content(), /Review skills/);
  await live.act("goals");
  assert.equal(calls[3].action, "goals");
  assert.match(live.content(), /Skill map updated/);
  assert.match(live.content(), /Relate &lt;two&gt; examples/);
  live.act("progress");
  assert.match(live.content(), /Recent skill changes/);
  assert.match(live.content(), /Check uniqueness/);
  const marked = {...data, messages:[["Tutor","Ready."]], renderPages:true, book:{...data.book, unreviewed:["projection"],
      pages:[4,6], changes:"+A <useful> explanation."}};
  const checking = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(marked) + ";"),
    async (_, {body}) => {
      assert.equal(JSON.parse(body).action, "approve-book");
      return {ok:true, json:async()=>({...marked,book:data.book})};
    });
  assert.match(checking.content(), /Review changes/);
  checking.act("review-book");
  assert.match(checking.get("reader-actions").innerHTML,/Mark reviewed/);
  assert.match(checking.get("reader-actions").innerHTML,/&lt;useful&gt;/);
  assert.match(checking.get("reader-pdf").src, /-review/);
  await checking.act("approve-book");
  assert.doesNotMatch(checking.get("reader-pdf").src, /-review/);
  assert.doesNotMatch(checking.get("reader-actions").innerHTML, /Approve changes/);
  const h = "ab".repeat(20);
  const editorial = {...data, messages:[["Tutor","Ready.",null,{ref:"prior"}]],
    book:{...data.book, unit:"sessions", interval:10, offer:{summary:"Add one proof."},
          dialogue:[{role:"Editor",html:"<p>One short proof belongs here.</p>"}]}};
  const desk = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(editorial) + ";"),
    async (_, {body}) => {
      const req = JSON.parse(body);
      assert.equal(req.action,"editor-chat");
      assert.equal(req.ref,"prior");
      assert.equal(req.text,"Explain the change.");
      return {ok:true,json:async()=>({...editorial,book:{...editorial.book,dialogue:[
        {role:"Editor",html:"<p>It explains the identity.</p>"}]}})};
    });
  desk.listeners.input({target:{id:"draft",value:"Unfinished answer"}});
  desk.act("share/prior");
  assert.match(desk.content(),/Approve and apply/);
  assert.match(desk.content(),/One short proof/);
  desk.listeners.input({target:{id:"draft",value:"Explain the change."}});
  await desk.act("send");
  assert.match(desk.content(),/It explains the identity/);
  desk.act("study");
  assert.match(desk.content(),/Unfinished answer/);
  const archival = {...data, messages:[["Tutor","Ready."]], book: {...data.book, versions:[{id:h, date:17, summary:"Previous <edition>"}],
    retry:true, editorial:{"BOOK_PLAN.md":"Main <concepts>"}}};
  const historyUI = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(archival) + ";"),
    async (_, {body}) => {
      const req = JSON.parse(body);
      assert.equal(req.ref,h);
      if (req.action==="compare-book") return {ok:true,json:async()=>({diff:"+<change>"})};
      assert.equal(req.action,"restore");
      return {ok:true,json:async()=>({...archival,book:{...data.book,proposal:{id:"v2",summary:"Restore preview"}}})};
    });
  historyUI.act("book");
  assert.match(historyUI.content(), /Version history/);
  assert.match(historyUI.content(), /Previous &lt;edition&gt;/);
  assert.match(historyUI.content(), /Retry review/);
  assert.match(historyUI.content(), /Main &lt;concepts&gt;/);
  await historyUI.act("compare/"+h);
  assert.match(historyUI.get("compare-"+h).innerHTML, /&lt;change&gt;/);
  await historyUI.act("restore/"+h);
  assert.match(historyUI.content(), /Restore preview/);
  assert.match(historyUI.content(), /draft\.pdf/);
  const readerData = {...data, renderPages:true, messages: [["Tutor", "Ready.", null,
    {activity:["Thinking","Writing a response"],seconds:4,approach:"<p>Compare directions.</p>"}]],
    model:"example", effort:"high", speed:"default", models:[{id:"example", name:"Example",
      efforts:["low","high"],tiers:[{id:"priority",name:"Fast"}]}]};
  const reader = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(readerData) + ";"),
    async (_, {body}) => {
      const req = JSON.parse(body);
      if (req.action === "edit") {
        assert.equal(req.text, "Clarify this definition.");
        assert.equal(req.chapter, "projection");
        readerData.book = {...readerData.book, proposal:{id:"sample", summary:"New draft"}};
      } else if (req.action === "configure") {
        assert.equal(req.speed,"priority");
        readerData.speed = req.speed;
      } else throw Error("Unexpected action " + req.action);
      return {ok:true,json:async()=>readerData};
    });
  assert.match(reader.content(), /Worked for 4s/);
  reader.act("reader");
  const pdf = reader.get("reader-pdf");
  assert.match(pdf.src, /book\.pdf\/read\?/);
  const type = value => reader.listeners.input({target:{id:"draft",value}});
  type("My unfinished answer");
  reader.act("edit-book");
  assert.match(reader.content(), /Whole book/);
  reader.listeners.change({target:{id:"edit-chapter",value:"projection"}});
  type("Clarify this definition.");
  await reader.act("send");
  assert.match(reader.content(), /My unfinished answer/);
  assert.match(reader.content(), /Review draft/);
  reader.act("review-draft");
  assert.match(pdf.src, /draft\.pdf\/read\?/);
  reader.act("toggle");
  assert.match(pdf.src, /book\.pdf\/read\?/);
  reader.get("model-choice").value = "example";
  reader.act("models");
  assert.match(reader.get("speed-choice").innerHTML,/Fast/);
  reader.get("speed-choice").value = "priority";
  reader.get("effort-choice").value = "high";
  await reader.act("apply-model");
  assert.match(reader.content(), /high · Fast/);
  reader.act("reader");
  assert.equal(reader.get("reader").hidden, true);
  const notesData = {...readerData, memory:{learner:"Reasoning", learner_html:"<p>Reasoning</p>",
    plan:"Test again", plan_html:"<p>Test again</p>", revision:"note1", save:true, auto:true}};
  const notes = page(code.replace(/const D=.+;/, () => "const D=" + JSON.stringify(notesData) + ";"),
    async (_, {body}) => {
      const req = JSON.parse(body);
      let res = notesData;
      if (req.action === "skill-note") {
        assert.equal(req.skill,"kernel");
        notesData.state.stats.kernel.notes = req.notes;
      } else if (req.action === "history") {
        res = {matches:[{id:"test",at:"2026-01-01",excerpt:"<test>",ref:"1"}]};
      } else if (req.action === "transcript") {
        assert.equal(req.id,"test");
        res = {rows:[{learner:"Question",tutor:"Answer",ref:"1"}]};
      } else if (req.action === "notes") {
        assert.equal(req.memory_revision,"note1");
        assert.equal(req.plan,"Look for a counterexample");
        notesData.memory.plan_html = "<p>Look for a counterexample</p>";
      } else if (req.action === "reflect") {
        notesData.memory.message = "Review complete";
      } else throw Error("Unexpected action " + req.action);
      return {ok:true,json:async()=>res};
    });
  notes.act("progress");
  notes.act("skill-note/kernel");
  notes.get("skill-text").value = "Use a rank example";
  await notes.act("save-skill");
  assert.match(notes.content(), /Use a rank example/);
  assert.equal(notes.get("skill-kernel").open, true);
  assert.match(notes.content(), /Test again/);
  notes.act("notes");
  assert.equal(notes.get("learner-text").value,"Reasoning");
  notes.get("plan-text").value = "Look for a counterexample";
  await notes.act("save-notes");
  assert.match(notes.content(), /Look for a counterexample/);
  await notes.act("reflect");
  assert.match(notes.content(), /Review complete/);
  await notes.act("history");
  assert.match(notes.get("archive-list").innerHTML,/&lt;test&gt;/);
  await notes.act("read/0");
  assert.match(notes.get("archive-list").innerHTML,/Question.*Answer/s);
  await notes.act("exchange/1");
  assert.match(notes.get("archive-list").innerHTML,/Question.*Answer/s);
  console.log("PASS chat, reading pane, draft requests, models, PDF, progress, tutor notes and archives");
}
main().catch(e => {console.error(e); process.exitCode = 1;});
