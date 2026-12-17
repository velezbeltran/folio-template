const $ = (id) => document.getElementById(id);
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const btn = (action, label, kind = "minor") =>
  `<button type="button" class="${kind}" data-do="${esc(action)}">${esc(label)}</button>`;
const tiny = (text) => `<div class="tiny">${esc(text)}</div>`;
const side = (title, body) =>
  `<section class="side">${tiny(title)}${body}</section>`;
const date = (d) =>
  d &&
  new Date(d + "T12:00:00").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
const demo = D.mode === "demo";
const original = D.messages.slice();
let plan = D.plan,
  state = D.state,
  messages = D.messages,
  version = D.version,
  focus = D.focus;
let book = D.book,
  view = !state.meta.planning && ["#book","#progress"].includes(location.hash) ? location.hash.slice(1) : "study",
  busy = false,
  draft = "",
  preview = false;
let pollTimer,
  answered = false;

function total() {
  const m = state.mastery;
  return `<div class="skill-total">
    <span><strong>${m.points}</strong> ${m.points === 1 ? "point" : "points"}</span>
    <span>${m.assessed} of ${m.total} skills assessed</span>
    <span>${m.goals} mastered</span></div>`;
}

function bookInfo() {
  if (demo) return "<p>Read the sample textbook typeset in LaTeX.</p>";
  let cadence = "Manual updates only.";
  if (book.retry) {
    cadence = "Review paused. Your current PDF is safe. Retry to resume.";
  } else if (book.interval) {
    cadence = book.progress >= book.interval
      ? (book.busy ? "Review interval reached." : "Review due on the next available study exchange.")
      : `${book.progress ?? 0} of ${book.interval} study ${book.unit || "exchanges"} toward the next book review.`;
  }
  return (book.message ? `<p>${esc(book.message)}</p>` : "") + tiny(cadence) +
    (book.retry && !book.busy && !book.proposal ? btn("retry-book","Retry review") : "");
}

function goalChanges(changes, heading = "Skill map updated") {
  if (!changes) return "";
  if (!changes.length) return tiny("Skills reviewed · Ratings and goals unchanged");
  return `<section class="goal-update">${tiny(heading)}
    ${changes
      .map(
        (c) => `<div class="goal-item">
      <strong>${esc(c.title)}</strong>
      <div>${c.before ? `<span>${esc(c.before)}</span> → ` : ""}${esc(c.after)}</div>
      <p>${esc(c.reason)}</p>
    </div>`,
      )
      .join("")}
  </section>`;
}

function goalButton() {
  return demo ? "" : btn("goals", "Review skills", "link");
}

function proposal() {
  if (!plan?.length) return "";
  return `<section class="plan"><h2>Proposed skill map</h2>
    ${plan.map(x => `<h3>${esc(x.label)}</h3><p>${esc(x.description)}</p>`).join("")}
    <p>Describe any changes in chat, or accept the map to start a short diagnostic.</p>
    ${btn("approve", "Accept map and begin", "primary")}</section>`;
}

let reading = false, editing = false, editChapter = "";
let savedAnswer = "", editText = "";
let activityTimer, turnStart;
let stage = "Thinking";

function pdfURL(isDraft) {
  if (demo) return "least-squares.pdf";
  return location.pathname + (isDraft ? "/draft.pdf" : "/book.pdf") +
    "?v=" + (isDraft ? book.proposal?.id || book.revision : (book.pdf_version || book.revision) + (book.unreviewed?.length ? "-review" : ""));
}

function readerURL(url) {
  return D.renderPages ? url.replace(".pdf?", ".pdf/read?") : url;
}

function reviewInfo(isDraft) {
  const version = isDraft ? book.proposal : book;
  if (!isDraft && !book.unreviewed?.length) return "";
  const count = version.pages?.length;
  const label = count
    ? `<mark>Changes</mark> on ${count} page${count === 1 ? "" : "s"}`
    : "See the source comparison for deletions or changes without visible highlights.";
  const diff = isDraft ? version.diff : book.changes;
  const notes = isDraft && version.notes ? `<details class="changes"><summary>Editorial notes</summary><pre>${esc(version.notes)}</pre></details>` : "";
  return `<div class="book-review">${label}${diff ? `<details class="changes"><summary>Compare LaTeX</summary><pre>${esc(diff)}</pre></details>` : ""}${notes}</div>` +
    (!isDraft && !book.busy ? btn("approve-book","Mark reviewed","primary") : "");
}

// Keep the PDF separate so a new reply doesn't reset the page or zoom.
function syncReader() {
  const show = reading && view === "study" && !state.meta.planning;
  $("reader").hidden = !show;
  document.body.classList.toggle("reading", show);
  $("reader-toggle")?.setAttribute?.("aria-pressed", String(show));
  if (!show) return;
  const isDraft = Boolean(preview && book.proposal);
  const url = pdfURL(isDraft);
  const frame = $("reader-pdf");
  const source = readerURL(url);
  if (frame.getAttribute("src") !== source) frame.setAttribute("src", source);
  $("reader-link").href = url;
  $("reader-title").textContent = isDraft ? "Draft" : "Textbook";
  $("reader-actions").innerHTML = demo ? "" : reviewInfo(isDraft) + (book.proposal
    ? `<div class="draft-summary">${esc(book.proposal.summary)}</div>` +
      btn("toggle", isDraft ? "Current PDF" : "Preview draft") +
      btn("book","Discuss draft","link") + (book.busy ? "" : btn("accept","Add to book","primary"))
    : book.busy ? esc(book.message) : btn("book",book.offer ? "View recommendation" : "Discuss with editor","link") +
      (book.undo && !book.offer ? btn("undo", "Undo last edit", "link") : ""));
}

function option(value, text, selected) {
  return `<option value="${esc(value)}" ${value === selected ? "selected" : ""}>${esc(text)}</option>`;
}

function modelDetails() {
  const model = D.models.find(m => m.id === $("model-choice").value);
  if (!model) return;
  const effort = model.efforts.includes(D.effort) ? D.effort : model.default;
  $("effort-choice").innerHTML = model.efforts.map(e =>
    option(e, e === "xhigh" ? "Extra high" : e[0].toUpperCase() + e.slice(1), effort)).join("");
  const tiers = [{id:"default", name:"Standard"}, ...model.tiers];
  $("speed-choice").innerHTML = tiers.map(t =>
    option(t.id, t.name, model.id === D.model ? D.speed : "default")).join("");
  $("speed-choice").disabled = !model.tiers.length;
  describeSpeed();
}

function describeSpeed() {
  const model = D.models.find(m => m.id === $("model-choice").value);
  const tier = model.tiers.find(t => t.id === $("speed-choice").value);
  $("speed-help").textContent = tier ? [tier.description, "Faster speeds may use more of your allowance."].filter(Boolean).join(" ") :
    model.tiers.length ? "Standard speed uses the regular service tier." : "Codex lists only standard speed for this model.";
}

function activityLine(detail) {
  if (!detail) return "";
  const label = detail.seconds ? "Worked for " + detail.seconds + "s" : "Worked for less than a second";
  const events = [...new Set(detail.activity || [])].filter(s=>s !== "Thinking").join(" · ");
  const saved = detail.memory ? btn("progress", "View progress", "link") : "";
  if (!events && !saved) return `<div class="activity">${esc(label)}</div>`;
  return `<details class="activity"><summary>${esc(label)}${saved ? " · Notes updated" : ""}</summary>${events ? `<div>${esc(events)}</div>` : ""}${saved}</details>`;
}

function watchTurn() {
  const started = turnStart = Date.now();
  const tick = async () => {
    if (started !== turnStart) return;
    const status = $("live-stage");
    if (status) status.textContent = stage + " · " + Math.floor((Date.now()-started)/1000) + "s";
    try {
      const result = await send("activity");
      if (started !== turnStart) return;
      stage = result.activity?.at(-1) || stage;
    } catch { /* The main request reports any connection error. */ }
    if (started === turnStart) activityTimer = setTimeout(tick, 1000);
  };
  activityTimer = setTimeout(tick, 1000);
}

function toggleEdit() {
  if (!editing && (book.busy || book.proposal)) {
    reading = true;
    syncReader();
    $("notice").textContent = book.message;
    return;
  }
  if (editing) {
    editText = draft;
    draft = savedAnswer;
    editing = false;
  } else {
    savedAnswer = draft;
    draft = editText;
    editing = true;
    editChapter = "*";
  }
  paint();
  $("draft").focus({preventScroll:true});
}

function studyBookTools() {
  if (editing) return `<div class="editor-line">
    <label for="edit-chapter">Edit</label>
    <select id="edit-chapter">${option("*","Whole book",editChapter)}${state.chapters.map((c,i)=>option(c.id,(i+1)+". "+c.title,editChapter)).join("")}</select>
    ${btn("edit-book","Cancel","link")}</div>`;
  if (book.offer) return btn("book","Editor has a suggestion","link");
  if (book.proposal) return btn("review-draft","Review draft","link");
  if (book.busy) return tiny("Editing…");
  if (book.retry) return btn("retry-book","Retry book review","link");
  if (book.unreviewed?.length) return btn("review-book", "Review changes", "review-link");
  return btn("edit-book","Edit book","link");
}
function study() {
  const planning = state.meta.planning;
  const transcript = messages
    .map(
      ([role, text, changes, detail]) =>
        `<article aria-label="${esc(role)}" class="message ${role === "You" ? "user" : ""}">${activityLine(detail)}${role === "Book editor" ? tiny(role) : ""}${text}${goalChanges(changes)}${detail?.ref ? btn("share/"+detail.ref,"Discuss with editor","link send-editor") : ""}</article>`,
    )
    .join("");
  let composer;
  if (demo) {
    composer = answered
      ? btn("restart", "Try the other path") +
        btn("book", "Read the PDF", "primary")
      : tiny("Choose a sample reply") +
        btn("example", "Let's try an example", "primary") +
        btn("intuition", "Start with the geometry");
  } else {
    composer = `${editing ? studyBookTools() : ""}${composerBox(draft,editing ? "Request draft" : "Send message",
      editing ? "Describe the book change, including related chapters" : planning ? "Describe what you want to master" : "Ask anything or work through an idea",busy,"Your message")}
      <div class="tools">${planning ? tiny("Project setup") : editing ? tiny("Draft for review") : `<div class="quick">${goalButton()}<span id="editor-action">${studyBookTools()}</span></div>`}
      <span class="hint">$…$ for math</span>
      ${btn("models", [D.model, D.effort, D.models?.find(m=>m.id===D.model)?.tiers.find(t=>t.id===D.speed)?.name].filter(Boolean).join(" · ") + " ⌄", "model-button link")}</div>`;
  }
  const current = state.meta.skills.find((s) => s.id === focus);
  const intro =
    !messages.length && !demo && !busy
      ? `<div class="welcome">${btn("start", "Start conversation")}</div>`
      : "";
  const settings = demo ? "" : btn("settings", "Project instructions");
  const menu = planning
    ? settings
    : `<details class="menu"><summary>Session</summary>
    <aside>${side("Current focus", `<h3>${esc(current.label)}</h3>`)}
      ${side("Mastery", total() + btn("progress", "View skill map", "link"))}
      ${side("Textbook", `<div id="bookState">${bookInfo()}</div>` + btn("book", "Open book", "link"))}
      ${D.memory ? btn("history","Conversations")+btn("notes","Tutor notes") : ""}
      ${settings}
      ${demo ? "<p>Scripted example</p>" : btn("reset", "New conversation")}
    </aside></details>`;
  return `<div class="dialogue column">
      <div class="context"><div><h1>${esc(state.meta.title)}</h1>
      <div class="sub">${planning ? "Build your skill map" : esc(current.label)}</div></div><div class="context-actions">${planning ? "" : '<button id="reader-toggle" type="button" data-do="reader" aria-controls="reader">Read alongside</button>'}${menu}</div></div>
      <div class="thread" aria-live="polite">${intro}${transcript}${planning ? proposal() : ""}
        ${busy ? '<div class="thinking" role="status"><span id="live-stage">Thinking…</span></div>' : ""}</div>
      <div class="actions">${composer}</div></div>`;
}

function versionList(rows) {
  return rows.map(row => `<div class="edition">
    ${tiny(new Date(row.date*1000).toLocaleString() + " · " + row.id.slice(0,7))}
    <p>${esc(row.summary)}</p>
    ${row.id === book.current ? tiny("Current edition") :
      book.busy || book.proposal || book.offer ? "" :
      btn("restore/"+row.id,"Preview version","link") + btn("compare/"+row.id,"Source diff","link")}
    <div id="compare-${esc(row.id)}" class="changes"></div></div>`).join("");
}

function editorialHistory() {
  const notes = Object.entries(book.editorial || {}).filter(([,v]) => v.trim());
  const names = {"BOOK_PLAN.md":"Book plan","EDITORIAL_NOTES.md":"Editorial decisions","BOOK_INBOX.md":"Ideas to revisit"};
  const memo = notes.map(([k,v]) => `<details class="editor-memo"><summary>${esc(names[k]||k)}</summary>
    <div>${esc(v)}</div></details>`).join("");
  const versions = book.versions || [];
  const history = versions.length ? `<details class="editions"><summary>Version history</summary>
    ${tiny("Local to this course. Preview a version before restoring it.")}
    <div id="editions-list">${versionList(versions)}</div>
    <div id="older-editions">${versions.length===20 ? btn("older-editions","Earlier versions","link") : ""}</div>
    </details>` : "";
  return memo || history ? side("Manuscript",memo + history) : "";
}

async function showEditions(action) {
  try {
    if (action.startsWith("compare/")) {
      const ref = action.slice(8);
      const id = "compare-"+ref;
      if ($(id).innerHTML) { $(id).innerHTML=""; return; }
      const result = await send("compare-book",{ref});
      if ($(id)) $(id).innerHTML = `<pre>${esc(result.diff || "No source differences.")}</pre>`;
      return;
    }
    const {versions} = await send("editions",{offset:book.versions.length});
    book.versions = book.versions.concat(versions);
    $("editions-list").innerHTML += versionList(versions);
    if (versions.length < 20) $("older-editions").innerHTML = "";
  } catch (e) { $("notice").textContent = e.message; }
}

let editorDraft = "", sharedExchange = "", bookPane = "chat";

function composerBox(text,label,placeholder,blocked,access=label) {
  return `<form id="composer">
      <details id="math-preview" hidden ${previewOpen ? "open" : ""}>
        <summary>Math preview<span id="math-hint"></span></summary>
        <div id="preview-content" dir="auto"></div>
      </details>
      <textarea id="draft" rows="1" maxlength="6000" aria-label="${esc(access)}"
        placeholder="${esc(placeholder)}">${esc(text)}</textarea>
      <button type="submit" aria-label="${esc(label)}" title="${esc(label)}" id="send" class="primary" ${!text.trim() || blocked ? "disabled" : ""}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20V4m-7 7 7-7 7 7"/></svg></button></form>`;
}

function decisions() {
  if (book.busy) return "";
  const pending = book.proposal;
  const item = pending || book.offer;
  if (!item) return "";
  const title = pending ? "Draft ready" : "Proposed revision";
  const primary = pending
    ? btn("accept","Add to book","primary") + btn("toggle",preview?"Current PDF":"Preview draft")
    : btn("apply-plan","Approve and apply","primary") + btn("preview-plan","Preview draft");
  return `<section class="decision">
    <details><summary>${title}</summary><div>${item.html || esc(item.summary)}</div></details>
    <div class="choice-row">${primary}
    ${btn("defer","Defer","link")}${pending ? btn("discard","Discard","link") : btn("dismiss","Dismiss","link")}</div>
    </section>`;
}

function editorSettings() {
  const interval = book.interval;
  const unit = interval ? (book.unit || "exchanges") : "manual";
  const queue = (book.shelf || []).map(row=>`<div class="saved-idea"><p>${esc(row.summary)}</p>
    ${!row.stale && !book.offer && !book.proposal ? btn("reopen/"+row.id,"Reopen") : ""}
    ${btn("revisit/"+row.id,"Discuss again","link")}</div>`).join("");
  return `<details class="menu book-menu"><summary>Options</summary><aside>
    ${side("Review schedule", bookInfo() +
      `<div class="cadence"><input id="cadence" type="number" min="1" max="1000" value="${interval || 10}" aria-label="Review every">
       <select id="unit" aria-label="Review frequency">${option("sessions","Study sessions",unit)}
       ${option("exchanges","Exchanges",unit)}${option("manual","Manual only",unit)}</select>
       ${btn("set-cadence","Save")}</div>
       <p class="quiet">A new study chat or an hour away starts a session once you exchange messages. Automatic reviews only suggest changes.</p>`)}
    ${queue ? side("Deferred",queue) : ""}
    ${book.undo && !book.proposal && !book.offer ? btn("undo","Undo last edit") : ""}
    ${editorialHistory()}
    <p class="quiet">Messages follow the conversation saving setting. Plans, drafts, notes and recovery data stay in this course. Codex receives relevant context when it works.</p>
  </aside></details>`;
}

function bookPage() {
  if (demo) return demoBookPage();
  const isDraft = Boolean(preview && book.proposal);
  const url = pdfURL(isDraft);
  const log = (book.dialogue || []).map(m=>m.role==="Folio"
    ? `<div class="editor-event">${m.html}</div>`
    : `<article aria-label="${esc(m.role)}" class="message ${m.role==="You"?"user":""}">${m.html}</article>`).join("");
  const intro = `<div class="editor-start"><h2>What would improve this book?</h2>
    <p>Ask about a passage or let the editor review your recent study conversations and suggest revisions.</p></div>`;
  const review = book.busy || book.proposal || book.offer ? "" : btn("propose","Review recent study","link");
  const wait = book.busy ? `<div class="thinking" role="status" id="editor-stage">${esc(book.activity?.at(-1)||book.message)}</div>` : "";
  const error = book.retry && !book.busy ? `<div class="editor-event" role="alert">${esc(book.failure)} ${btn("retry-book","Retry review")}</div>` : "";
  const switcher = `<div class="book-switch">${btn("book-chat","Editor",bookPane==="chat"?"primary":"minor")}
    ${btn("book-read",isDraft?"Draft PDF":"Textbook",bookPane==="pdf"?"primary":"minor")}</div>`;
  return `${switcher}<section class="book-column" aria-label="Textbook">
    <div class="book-toolbar"><strong>${isDraft ? "Draft" : "Current edition"}</strong>
      ${book.proposal ? btn("toggle",isDraft?"Show current":"Show draft","link") : ""}
      <a href="${esc(url)}" target="_blank" rel="noopener">Open PDF ↗</a>
      <a href="${esc(url)}" download="${isDraft?"draft":"textbook"}.pdf">Download</a></div>
    <iframe class="pdf" id="book-frame" title="Textbook PDF" src="${esc(readerURL(url))}"></iframe>
    <div id="book-changes">${reviewInfo(isDraft)}</div></section>
    <section class="dialogue column" aria-label="Book editor">
    <div class="book-toolbar"><strong>Book editor</strong>${review}${editorSettings()}</div>
    <div class="thread" aria-live="polite">
      ${book.older ? btn("older-chat","Earlier messages","link older-chat") : ""}
      ${log || (!book.busy ? intro : "")}
      ${wait}${error}
    </div>
    <div class="actions">
      ${decisions()}
      ${sharedExchange ? `<div class="attached">Study exchange and figures ${btn("detach","Remove","link")}</div>` : ""}
      ${composerBox(editorDraft,"Send to editor",book.busy ? "Write your next message…" : "Discuss the book or request a change",busy||book.busy)}
      <div class="tools"><span>${D.memory?.save === false ? "Chat saving off" : "Private editorial conversation"}</span>
        ${btn("models", [D.model,D.effort,D.models?.find(m=>m.id===D.model)?.tiers.find(t=>t.id===D.speed)?.name].filter(Boolean).join(" · ")+" ⌄","model-button link")}</div>
    </div></section>`;
}

function discussPassage(text, page) {
  if (busy || !text) return;
  const quote = (preview && book.proposal ? "Draft" : "Current edition")+
    ", page " + page + "\n> " + text.trim().replace(/\n/g,"\n> ").slice(0,3000) + "\n\n";
  if (editorDraft.length + quote.length > 6000) {
    $("notice").textContent = "Shorten the current message or select a shorter passage.";
    return;
  }
  editorDraft = quote + editorDraft;
  bookPane = "chat";
  act("book");
  $("draft").focus({preventScroll:true});
}

window.addEventListener?.("message", e=>{
  if (demo || e.origin!==location.origin || e.data?.action!=="discuss-passage") return;
  const frame = view==="book" ? $("book-frame") : reading && $("reader-pdf");
  if (frame && e.source===frame.contentWindow && typeof e.data.text==="string" && Number.isInteger(e.data.page))
    discussPassage(e.data.text, e.data.page);
});

function demoBookPage() {
  return `<div class="column">
      <div class="pdfbar">${tiny("Current edition")}
        <a href="${esc(pdfURL(false))}" target="_blank" rel="noopener">Open PDF in a new tab ↗</a></div>
      <iframe class="pdf" title="Textbook PDF" src="${esc(pdfURL(false))}"></iframe></div>
    <aside>${side("Textbook", `<h3>${esc(state.meta.title)}</h3><p>${state.chapters.length} chapters · LaTeX</p>
      <a href="${esc(pdfURL(false))}" download="textbook.pdf">Download PDF</a>`)}
      ${side("Contents",state.chapters.map((c,i)=>`<p class="outline"><b>${i+1}</b>${esc(c.title)}</p>`).join(""))}
      ${btn("study","Return to study →","link")}
    </aside>`;
}

let noteVersion, results = [], historyRequest = 0;

function evidenceLink(ref) {
  return !demo && D.memory && ref && /^[a-z0-9-]{1,72}$/.test(ref)
    ? btn("exchange/" + ref, "View exchange", "link") : "";
}

function memoryPanel() {
  const m = D.memory;
  if (demo || !m) return "";
  const updates = m.updates || [];
  const next = [...updates].reverse().find(v=>v.priority);
  const observations = updates.filter(v=>v.note).map(v=>`<div class="note-body">${v.note_html || esc(v.note)}${evidenceLink(v.ref)}</div>`).join("");
  return `<section class="memory">
    <div class="archive-bar"><h2>Tutor notes</h2>${btn("notes","Edit notes","link")}</div>
    ${next ? `<div class="note-body"><strong>Next step</strong>${next.priority_html || esc(next.priority)}${evidenceLink(next.ref)}</div>` : ""}
    ${m.plan && next ? `<details><summary>Earlier plan</summary><div class="note-body">${m.plan_html}</div></details>`
      : m.plan ? `<div class="note-body">${m.plan_html}</div>` : next ? "" : '<p class="quiet">Use reflection to identify patterns across sessions and suggest next steps.</p>'}
    ${m.learner ? `<details><summary>Understanding and teaching strategies</summary><div class="note-body">${m.learner_html}</div></details>` : ""}
    ${observations ? `<details open><summary>Recent observations</summary>${observations}</details>` : ""}
    <div class="memory-tools">${m.busy ? "Reflecting…" : btn("reflect","Reflect on progress")}${btn("history","Conversations")}</div>
    <div class="quiet" role="status">${esc(m.message || (m.at ? "Updated " + date(m.at.slice(0,10)) : "Reflection leaves scores and goals unchanged."))}</div>
  </section>`;
}

async function saveMemory() {
  const dialog = $("notes-dialog");
  $("notes-error").textContent = "";
  const controls = dialog.querySelectorAll("button");
  controls.forEach(b => b.disabled = true);
  try {
    const res = await send("notes", {learner:$("learner-text").value,plan:$("plan-text").value,
      auto:$("auto-reflect").checked,save:$("save-chats").checked,memory_revision:noteVersion});
    version = res.version;
    D.memory = res.memory;
    dialog.close();
    paint();
    $("notice").textContent = D.memory.message;
  } catch(e) { $("notes-error").textContent = e.message; }
  finally { controls.forEach(b => b.disabled = false); }
}

async function findHistory(ref = "") {
  const list = $("archive-list"), seq = ++historyRequest;
  list.textContent = "Searching…";
  try {
    const res = await send("history", {query:$("query").value,ref});
    if (seq !== historyRequest) return;
    results = res.matches;
    if (ref) {
      if (results.length) return readHistory(0);
      list.textContent = "This exchange was not saved or its transcript has been deleted.";
      return;
    }
    list.innerHTML = results.map((v,i)=>`<button class="history-result" data-do="read/${i}">
      <strong>${esc(v.at.replace("T"," ").slice(0,16))} · ${esc(v.skill || "Study")}</strong>
      <span>${esc(v.excerpt)}</span></button>`).join("") ||
      '<p class="quiet">No matching conversations. New sessions are saved locally when enabled in Tutor notes.</p>';
    list.scrollTop = 0;
  } catch(e) { list.textContent = e.message; }
}

async function readHistory(i) {
  const list = $("archive-list"), hit = results[i], seq = ++historyRequest;
  list.textContent = "Loading…";
  try {
    const res = await send("transcript", {id:hit.id});
    if (seq !== historyRequest) return;
    list.innerHTML = `<div class="archive-bar">${btn("find","Back to results","link")}${btn("forget/"+i,"Delete transcript","link")}</div>` +
      res.rows.map(r=>`<article class="archived-turn" ${r.ref===hit.ref?'id="hit"':""}>
        ${r.learner ? tiny("You")+r.learner : ""}
        ${tiny(r.kind==="editor"?"Book editor":r.kind==="source"?r.ref:"Tutor")}${r.tutor}</article>`).join("");
    list.scrollTop = 0;
    typeset(list);
    if ($("hit")) $("hit").scrollIntoView({block:"nearest"});
  } catch(e) { list.textContent = e.message; }
}

let editedSkill, noteRevision;

function skillRow(s) {
  const key = s.id;
  const p = state.stats[key];
  const current = key === focus;
  const judgment = p.judgment;
  const original = p.initial;
  const reason = p.reason_html || esc(judgment?.reason || original?.evidence);
  const score = p.level ? `${p.level}/5` : "—";
  const segments = Array.from({length:5}, (_,i) => `<i class="${i < p.level ? "filled" : ""}"></i>`).join("");
  const earlier = (p.judgments || []).slice(0,-1).reverse().map(j =>
    `<div class="check">${tiny(date(j.date) + " · " + (j.level ? j.level + "/5" : "Unassessed"))}
       <p>${esc(j.reason)}</p>${evidenceLink(j.ref)}</div>`).join("");
  const work = p.checks.slice().reverse().map(e =>
    `<div class="check">${tiny(date(e.date))}${e.task ? `<b>${esc(e.task)}</b>` : ""}
       <p>${esc(e.evidence)}</p>${evidenceLink(e.ref)}</div>`).join("");
  const source = (p.diagnostic || []).filter(x=>x.evidence !== original?.evidence).map(x=>
    `<p>${esc(x.evidence)}</p>`).join("");
  const starting = original && judgment ? `<p><b>Starting assessment</b> · ${esc(original.evidence)}</p>` : "";
  const history = earlier + work + starting + source;
  const note = p.notes_html || esc(p.notes);
  return `<details class="skill-row" id="skill-${esc(key)}">
    <summary>
      <span class="skill-name">${esc(s.label)}${current ? '<small>Current focus</small>' : ""}</span>
      <span class="level-name">${esc(p.status)}</span>
      <span class="meter" aria-hidden="true">${segments}</span>
      <strong>${score}</strong>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </summary>
    <div class="skill-body">
      ${s.description ? `<p><strong>What mastery looks like</strong><br>${esc(s.description)}</p>` : ""}
      ${reason ? `<div class="assessment">${tiny(judgment ? "Tutor’s judgment · " + date(judgment.date) : "Starting assessment")}${reason} ${evidenceLink(judgment?.ref)}</div>` : ""}
      ${note ? `<div class="note-body">${note}</div>` : ""}
      ${!note && !reason && !history ? '<p class="quiet">There is no assessment for this skill yet.</p>' : ""}
      ${history ? `<details class="evidence"><summary>Earlier work and evidence</summary>${history}</details>` : ""}
      ${demo ? "" : `<div class="skill-actions">${btn("focus/" + key, "Study this skill", "primary")}${btn("skill-note/" + key, note ? "Edit notes" : "Add notes")}</div>`}
    </div></details>`;
}

function mastery() {
  const archived = state.meta.skills.filter(s=>s.archived);
  const history = (state.updates || []).slice().reverse();
  const rows = state.meta.skills.filter(s=>!s.archived).map(skillRow).join("");
  return `<div class="column">
    <div class="progress-heading">
      <div>${tiny(state.meta.title)}<h1>Progress</h1></div>
      ${demo ? "" : btn("goals", "Review skills")}
    </div>
    ${total()}
    <section class="skill-list" aria-label="Skills">${rows}</section>
    <div class="details-list">
      ${!demo && D.memory ? `<details><summary>Tutor notes and priorities</summary><div id="memory-panel">${memoryPanel()}</div></details>` : ""}
      <details><summary>Goal and scoring</summary>
        <p>${esc(state.meta.goal)}</p>
        <p>Points add up the current ratings of assessed skills. A skill without a rating stays open. Each rating reflects the tutor’s judgment of your work across the whole skill. It can change in either direction as you learn.</p>
        <p>At 3 you can reason through meaningful problems with help. At 4 you can solve unfamiliar ones independently. Mastery at 5 means you also explain why the ideas work, connect them and adapt when assumptions change.</p>
        <p class="quiet">Open a skill to see the reasoning. Ask for a reassessment in Study or use Review skills.</p>
      </details>
      ${history.length ? `<details><summary>Recent skill changes</summary>${history.map(item => goalChanges(item.changes,date(item.date))).join("")}</details>` : ""}
      ${archived.length ? `<details><summary>Archived skills (${archived.length})</summary>
        ${archived.map(s=>`<p>${esc(s.label)}</p>`).join("")}
        <p>Ask your tutor to restore a skill and its evidence.</p></details>` : ""}
    </div></div>`;
}

async function saveSkillNote() {
  const error = $("skill-error");
  error.textContent = "";
  const key = editedSkill;
  const save = $("save-skill");
  save.disabled = true;
  try {
    const res = await send("skill-note", {skill:key, notes:$("skill-text").value, revision:noteRevision});
    state = res.state;
    if (res.memory) D.memory = res.memory;
    version = res.version;
    $("skill-dialog").close();
    paint();
    $("skill-" + key).open = true;
    $("skill-" + key).querySelector?.("summary")?.focus({preventScroll:true});
    $("notice").textContent = "Notes saved. Your tutor will see the correction on the next turn.";
  } catch(e) { error.textContent = e.message; }
  finally { save.disabled = false; }
}

function paint() {
  const hash = view==="study" ? "" : "#"+view;
  if (!demo && location.hash !== hash) window.history?.replaceState(null,"",location.pathname+hash);
  document.title = state.meta.title + " · Folio";
  $("mode").textContent = demo ? "Offline example" : "Local · Codex";
  $("tabs").innerHTML = (
    state.meta.planning ? ["study"] : ["study", "book", "progress"]
  )
    .map((v) =>
      btn(
        v,
        v[0].toUpperCase() + v.slice(1),
        "tab " + (v === view ? "on" : "") + (v==="book" && (book.offer||book.proposal) ? " has-idea" : ""),
      ),
    )
    .join("");
  const previous = document.querySelector?.(".thread")?.scrollTop;
  const workspace = $("app");
  const keepPage = view==="book" && !demo && workspace.querySelector?.("#book-frame");
  workspace.className = view==="book" && !demo ? "book desk pane-"+bookPane : view;
  const markup = { study, book: bookPage, progress: mastery }[view]();
  if (keepPage) {
    // Replace the conversation and navigation without disturbing PDF scroll or zoom.
    const temp = document.createElement("template");
    temp.innerHTML = markup;
    for (const selector of [".book-switch",".book-column .book-toolbar","#book-changes",".dialogue"])
      workspace.querySelector(selector).replaceWith(temp.content.querySelector(selector));
    const source = temp.content.querySelector("#book-frame").getAttribute("src");
    if (keepPage.getAttribute("src") !== source) keepPage.setAttribute("src",source);
  } else workspace.innerHTML = markup;
  typeset(workspace);
  if ((view === "study" || view==="book") && !demo) {
    $("draft").readOnly = busy;
    resizeDraft($("draft"));
    bindPreview();
  }
  document.body.classList.toggle("busy", busy);
  syncReader();
  const thread = document.querySelector?.(".thread");
  if (thread && previous != null) thread.scrollTop = previous;
}

function resizeDraft(el) {
  if (!el.style) return;
  el.style.height = "auto";
  el.style.height = el.scrollHeight + "px";
}

function showLatest() {
  if (view !== "study" && view !== "book") return;
  const thread = document.querySelector?.(".thread");
  if (!thread) return;
  if (view === "book") {thread.scrollTop=thread.scrollHeight; return;}
  const last =
    thread.querySelector(".plan") ||
    [...thread.querySelectorAll(".message")].at(-1);
  if (last)
    thread.scrollTop = Math.min(last.offsetTop - 16, thread.scrollHeight);
}

async function send(action, params = {}) {
  const result = await fetch(location.pathname, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      action,
      version,
      revision: book.revision,
      ...params,
    }),
  });
  const body = await result.json();
  if (!result.ok) throw Error(body.error || "Request failed.");
  return body;
}

function monitor() {
  clearTimeout(pollTimer);
  if (!book.busy && !D.memory?.busy) return;
  pollTimer = setTimeout(async () => {
    if (busy) return monitor();
    try {
      const update = await send("status");
      if (busy) return monitor();
      const wasEditing = book.busy, priorDraft = book.proposal?.id;
      if (update.book.models?.length && !D.models?.length) D.models = update.book.models;
      if (D.model==="auto" && update.book.model) D.model=update.book.model;
      book = update.book;
      if (book.chapters) state.chapters = book.chapters;
      if (update.memory) {
        const done = D.memory?.busy && !update.memory.busy;
        D.memory = update.memory;
        if (done) {
          if ($("memory-panel")) {
            $("memory-panel").innerHTML = memoryPanel();
            typeset($("memory-panel"));
          }
          $("notice").textContent = D.memory.message;
        }
      }
      if (book.busy && $("editor-stage"))
        $("editor-stage").textContent=book.activity?.at(-1) || book.message;
      if (wasEditing && !book.busy) {
        if (!book.proposal) preview = false;
        $("tabs").querySelector?.('[data-do="book"]')?.classList.toggle("has-idea",!!(book.offer||book.proposal));
        if (book.proposal && book.proposal.id!==priorDraft && (view === "book" || reading)) preview = true;
        if (view === "book") {
          const composing = document.activeElement === $("draft");
          const pos = $("draft").selectionStart;
          paint();
          showLatest();
          if (composing) {
            $("draft").focus({preventScroll:true});
            $("draft").setSelectionRange?.(pos,pos);
          }
        }
        if (view === "study") {
          if ($("editor-action")) $("editor-action").innerHTML = studyBookTools();
          syncReader();
        }
        if ($("bookState")) $("bookState").innerHTML = bookInfo();
        $("notice").textContent = book.retry || (view!=="book" && (book.proposal||book.offer)) ? book.message : "";
      }
    } catch (e) {
      $("notice").textContent = e.message;
      return;
    }
    monitor();
  }, 1500);
}

async function request(action, params = {}) {
  busy = true;
  const tutorTurn = ["turn", "start", "goals", "focus"].includes(action);
  if (tutorTurn) { stage = "Thinking"; watchTurn(); }
  if (["goals", "focus"].includes(action)) view = "study";
  $("notice").textContent =
    view === "study"
      ? ""
      : action === "start"
        ? "Starting your Codex session…"
        : action === "goals"
          ? "Your tutor is reviewing the goals…"
          : ["turn", "focus"].includes(action)
            ? "Codex is thinking…"
            : "Updating…";
  if (action === "turn") {
    messages = messages.concat([["You", pendingMessage(draft)]]);
    draft = "";
  }
  paint();
  if (view === "study" && tutorTurn) {
    showLatest();
    const thread = document.querySelector?.(".thread");
    if (thread && action === "turn") thread.scrollTop = thread.scrollHeight;
  }
  try {
    const result = await send(action, params);
    ({ state, version, focus, messages, book, plan } = result);
    if (result.memory) D.memory = result.memory;
    for (const key of ["model","models","effort","speed"]) D[key] = result[key];
    if (action === "edit" || (action === "turn" && messages.at(-1)?.[0] === "Book editor")) {
      reading = true;
      preview = false;
      if (editing) { draft = savedAnswer; editText = ""; editing = false; }
    }
    if (action === "reset") { editing = false; savedAnswer = ""; editText = ""; }
    if (action === "editor-chat") {editorDraft="";sharedExchange="";}
    if (action === "restore" || action==="reopen") preview = Boolean(book.proposal);
    if (!book.proposal) preview = false;
    const changes = messages.at(-1)?.[2];
    $("notice").textContent =
      ["turn", "goals", "focus"].includes(action) && changes?.length
        ? "Skill map updated · See Progress for details"
        : "";
    if (result.warning) $("notice").textContent = result.warning;
    if (action === "goals" || (action === "turn" && changes?.length))
      view = "study";
    if (["turn", "reset", "approve"].includes(action)) draft = "";
    if (action === "focus" || action === "reset") view = "study";
  } catch (e) {
    if (action === "turn") {
      messages = messages.slice(0, -1);
      draft = params.text;
    }
    $("notice").textContent = e.message;
  } finally {
    busy = false;
    turnStart = null;
    clearTimeout(activityTimer);
    paint();
    monitor();
    if (tutorTurn || action === "edit" || view==="book") showLatest();
    if ((view === "study" || view==="book") && !demo) {
      $("draft").focus({ preventScroll: true });
    }
  }
  if (["reset", "approve"].includes(action) && !messages.length)
    return request("start");
}

async function saveSettings() {
  const field = $("settings-text");
  const dialog = $("preferences");
  if (field.readOnly) return;
  $("settings-error").textContent = "";
  field.readOnly = true;
  for (const button of dialog.querySelectorAll("button"))
    button.disabled = true;
  try {
    const result = await send("instructions", { text: field.value });
    version = result.version;
    D.project_instructions = result.project_instructions;
    dialog.close();
    $("notice").textContent = D.project_instructions.trim()
      ? "Project instructions saved for the next message."
      : "Project instructions cleared.";
  } catch (error) {
    $("settings-error").textContent = error.message;
  } finally {
    field.readOnly = false;
    for (const button of dialog.querySelectorAll("button"))
      button.disabled = false;
  }
}

function act(action) {
  if (!busy) $("notice").textContent = "";
  if (["study", "book", "progress"].includes(action)) {
    view = action;
    paint();
    window.scrollTo(0, 0);
    showLatest();
    return;
  }
  if (action === "reader") {
    reading = !reading;
    syncReader();
    return;
  }
  if (busy) return;
  if (demo) {
    if (action === "restart") {
      messages = original.slice();
      answered = false;
    } else if (D.choices[action]) {
      messages = original.concat(D.choices[action]);
      answered = true;
    }
    paint();
    showLatest();
    return;
  }
  if (action.startsWith("share/")) {
    sharedExchange = action.slice(6);
    bookPane = "chat";
    act("book");
    $("draft").focus({preventScroll:true});
    return;
  }
  if (action==="detach") {sharedExchange="";paint();return;}
  if (action==="book-read" || action==="book-chat") {
    bookPane=action==="book-read"?"pdf":"chat";
    paint();
    return;
  }
  if (action==="older-chat") return send("editor-history",{limit:(book.dialogue?.length||0)+60})
    .then(update=>{book=update.book;paint();}).catch(e=>{$("notice").textContent=e.message;});
  if (action==="set-cadence") {
    const unit=$("unit").value, interval=Number($("cadence").value);
    if (unit!=="manual" && (!Number.isInteger(interval) || interval<1 || interval>1000)) {
      $("notice").textContent="Choose a number from 1 to 1000."; return;
    }
    return request("editor-cadence",{unit:unit==="manual"?"sessions":unit,interval:unit==="manual"?0:interval});
  }
  if (action.startsWith("reopen/")) return request("reopen",{ref:action.slice(7)});
  if (action.startsWith("revisit/")) {
    const idea = book.shelf.find(row=>row.id===action.slice(8));
    if (!idea) return;
    editorDraft=(editorDraft+"\nPlease reconsider this earlier proposal against the current book.\n"+idea.summary).trim().slice(0,6000);
    bookPane="chat";
    paint();
    $("draft").focus({preventScroll:true});
    return;
  }
  if (["models","edit-book"].includes(action) && D.speed === undefined) {
    $("notice").textContent = "Restart Folio to load the updated tutor controls.";
    return;
  }
  if (action.startsWith("skill-note/")) {
    editedSkill = action.slice("skill-note/".length);
    noteRevision = state.stats[editedSkill].revision;
    $("skill-heading").textContent = state.meta.skills.find(s=>s.id===editedSkill).label;
    $("skill-text").value = state.stats[editedSkill].notes || "";
    $("skill-error").textContent = "";
    $("skill-dialog").showModal();
    return;
  }
  if (action === "save-skill") return saveSkillNote();
  if (action === "cancel-skill") return $("skill-dialog").close();
  if (action === "notes") {
    const m = D.memory;
    noteVersion = m.revision;
    $("learner-text").value = m.learner;
    $("plan-text").value = m.plan;
    $("auto-reflect").checked = m.auto;
    $("save-chats").checked = m.save;
    $("notes-error").textContent = "";
    $("notes-dialog").showModal();
    return;
  }
  if (action === "close-notes") return $("notes-dialog").close();
  if (action === "save-notes") return saveMemory();
  if (action.startsWith("exchange/")) {
    $("archive-dialog").showModal();
    $("query").value = "";
    return findHistory(action.slice(9));
  }
  if (action === "history") {
    $("archive-dialog").showModal();
    $("query").value = "";
    $("query").focus();
    return findHistory();
  }
  if (action === "find") return findHistory();
  if (action.startsWith("read/")) return readHistory(Number(action.slice(5)));
  if (action === "close-history") return $("archive-dialog").close();
  if (action.startsWith("forget/")) {
    if (!window.confirm("Permanently delete this transcript and close the active chat? Your scores, evidence, notes and book are kept.")) return;
    $("archive-dialog").close();
    return request("forget",{id:results[Number(action.slice(7))].id,confirm:true});
  }
  if (action === "models") {
    if (!D.models?.length) {
      $("notice").textContent = "Model choices load when Codex connects.";
      return;
    }
    $("model-choice").innerHTML = D.models.map(m => option(m.id, m.name, D.model)).join("");
    modelDetails();
    $("model-dialog").showModal();
    return;
  }
  if (action === "cancel-model") return $("model-dialog").close();
  if (action === "apply-model") {
    $("model-dialog").close();
    return request("configure",{model:$("model-choice").value,effort:$("effort-choice").value,speed:$("speed-choice").value});
  }
  if (action === "review-book") { reading = true; preview = false; syncReader(); return; }
  if (action === "review-draft") {
    reading = true; preview = true; syncReader(); return;
  }
  if (action === "edit-book") {
    if (view === "book") view = "study";
    return toggleEdit();
  }
  if (action.startsWith("restore/")) return request("restore",{ref:action.slice(8)});
  if (action === "older-editions" || action.startsWith("compare/")) return showEditions(action);
  if (action === "settings") {
    const menu = document.querySelector(".menu[open]");
    if (menu) menu.open = false;
    $("settings-text").value = D.project_instructions || "";
    $("settings-course").textContent = state.meta.title;
    $("settings-error").textContent = "";
    $("preferences").showModal();
    $("settings-text").focus();
    return;
  }
  if (action === "save-settings") return saveSettings();
  if (action === "cancel-settings") return $("preferences").close();
  if (action === "toggle") {
    preview = !preview;
    if (view === "study") syncReader();
    else {bookPane="pdf";paint();}
    return;
  }
  if (action.startsWith("focus/"))
    return request("focus", { skill: action.slice(6) });
  if (action === "send") {
    if (view==="book") {
      if (book.busy || !editorDraft.trim()) return;
      return request("editor-chat",{text:editorDraft,ref:sharedExchange});
    }
    if (!draft.trim()) return;
    if (editing) return request("edit",{chapter:editChapter,text:draft});
    return request("turn", { text: draft });
  }
  return request(action);
}
function closeMenu(e) {
  const menu = document.querySelector?.(".menu[open]");
  if (menu && (e.key === "Escape" || !menu.contains(e.target)))
    menu.open = false;
}
document.addEventListener("click", (e) => {
  closeMenu(e);
  const button = e.target.closest("button[data-do]");
  if (button) act(button.dataset.do);
});
document.addEventListener(
  "cancel",
  (e) => {
    if (e.target.id === "preferences" && $("settings-text").readOnly)
      e.preventDefault();
  },
  true,
);
document.addEventListener("submit", (e) => {
  e.preventDefault();
  act(e.target.id === "find-chat" ? "find" : "send");
});
document.addEventListener("change", (e) => {
  if (e.target.id === "model-choice") modelDetails();
  if (e.target.id === "speed-choice") describeSpeed();
  if (e.target.id === "edit-chapter") editChapter = e.target.value;
});
document.addEventListener("input", (e) => {
  if (e.target.id === "draft") {
    if (view==="book") editorDraft=e.target.value; else draft = e.target.value;
    resizeDraft(e.target);
    schedulePreview();
    $("send").disabled = busy || (view==="book" && book.busy) || !e.target.value.trim();
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeMenu(e);
  if (
    e.target.id === "draft" &&
    e.key === "Enter" &&
    !e.shiftKey &&
    !e.isComposing
  ) {
    e.preventDefault();
    act(e.target.id === "find-chat" ? "find" : "send");
  }
});
window.addEventListener?.("hashchange", () => {
  if (!demo && !state.meta.planning) act(["#book","#progress"].includes(location.hash) ? location.hash.slice(1) : "study");
});
paint();
showLatest();
monitor();
if (!demo && view === "study" && !messages.length) request("start");
