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
let state = D.state,
  messages = D.messages,
  version = D.version,
  focus = D.focus;
let book = D.book,
  view = "study",
  busy = false,
  draft = "",
  preview = false;
let pollTimer,
  answered = false;

function total() {
  const m = state.mastery;
  const scores = Object.values(state.prior?.scores || {});
  const imported = scores.length
    ? `<p>Prior diagnostic · ${scores.reduce((n, s) => n + s.level, 0)}/${scores.length * 5} (provisional)</p>` +
      tiny("Verified here")
    : "";
  return (
    imported +
    `<div class="score"><strong>${m.points}</strong> / ${m.maximum} points</div>
    <progress aria-label="Mastery points" value="${m.points}" max="${m.maximum}"></progress>
    <p>${m.goals} of ${m.total} goals reached</p>`
  );
}

function bookInfo() {
  if (demo) return "<p>Read the sample textbook typeset in LaTeX.</p>";
  return `<p>${esc(
    book.message ||
      (book.interval
        ? "The editor checks for useful changes every " +
          book.interval +
          " replies."
        : "Manual updates only."),
  )}</p>`;
}

function goalChanges(changes, heading = "Goals updated") {
  if (!changes) return "";
  if (!changes.length) return tiny("Goals reviewed · No changes saved");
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
  return demo ? "" : btn("goals", "Update goals");
}

function study() {
  const transcript = messages
    .map(
      ([role, text, changes]) =>
        `<div class="message ${role === "You" ? "user" : ""}">${tiny(role)}${text}${goalChanges(changes)}</div>`,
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
    composer = `<form id="composer">
      <textarea id="draft" rows="2" maxlength="6000" aria-label="Your message"
        placeholder="Ask a question, share an idea, or suggest a different topic…">${esc(draft)}</textarea>
      <div class="line"><span>Use $…$ for math · Shift + Enter for a new line</span>
      ${btn("send", "Send", "primary")}</div></form>`;
  }
  const current = state.meta.skills.find((s) => s.id === focus);
  const intro =
    !messages.length && !demo
      ? `<div class="welcome">${tiny("Tutor")}
    <p>${busy ? "Looking over your course…" : "Ready when you are."}</p>
    ${busy ? "" : btn("start", "Ask for a starting point")}</div>`
      : "";
  return `<div class="column dialogue">
      ${tiny((demo ? "Guided example" : "Study session") + "   /   " + date(state.today))}
      <h1>${esc(state.meta.title)}</h1>
      <div aria-live="polite" class="thread">${intro}${transcript}</div>
      <div class="actions">${composer}</div>
    </div><aside>
      ${side(
        "Course goal",
        `<p>${esc(state.meta.goal)}</p>` +
          (demo
            ? ""
            : tiny("Current focus") +
              `<p>${esc(current.label)}</p>` +
              goalButton()),
      )}
      ${side("Mastery", total() + btn("progress", "See skills and evidence →", "link"))}
      ${side(
        "Textbook",
        `<h3>${esc(state.chapters.find((c) => c.id === current.chapter).title)}</h3>
        <div id="bookState">${bookInfo()}</div>` +
          btn("book", "Open book →", "link"),
      )}
      ${
        demo
          ? side(
              "Offline example",
              "<p>This conversation is scripted. Start a local study session to talk to Codex.</p>",
            )
          : side(
              "Session",
              `<p>${esc(D.model)} · ${esc(D.effort)}</p>` +
                btn("reset", "New conversation", "link"),
            )
      }
    </aside>`;
}

function bookPage() {
  const showingDraft = preview && book.proposal;
  const url = demo
    ? "least-squares.pdf"
    : location.pathname +
      (showingDraft ? "/draft.pdf" : "/book.pdf") +
      "?v=" +
      book.revision;
  const review = book.proposal
    ? `<p>${esc(book.proposal.summary)}</p>${btn("toggle", showingDraft ? "Show current PDF" : "Preview draft")}
     ${btn("accept", "Accept edit", "primary")}${btn("discard", "Discard", "link")}`
    : book.busy
      ? ""
      : btn("propose", "Request an edit") +
        (book.undo ? btn("undo", "Undo last edit", "link") : "");
  const diff = book.proposal?.diff || book.diff;
  return `<div class="column">
      <div class="pdfbar">${tiny(showingDraft ? "Draft PDF" : "Current edition")}
        <a href="${esc(url)}" target="_blank" rel="noopener">Open PDF in a new tab ↗</a></div>
      <iframe class="pdf" title="Textbook PDF" src="${esc(url)}"></iframe>
    </div><aside>
      ${side(
        "Textbook",
        `<h3>${esc(state.meta.title)}</h3><p>${state.chapters.length} chapters · LaTeX</p>
        <a href="${esc(url)}" download="${showingDraft ? "draft" : "textbook"}.pdf">Download PDF</a>`,
      )}
      ${
        demo
          ? ""
          : side(
              "Book editor",
              bookInfo() +
                review +
                (diff
                  ? `<details class="changes"><summary>View LaTeX changes</summary><pre>${esc(diff)}</pre></details>`
                  : ""),
            )
      }
      ${side(
        "Contents",
        state.chapters
          .map(
            (c, i) => `<p class="outline"><b>${i + 1}</b>${esc(c.title)}</p>`,
          )
          .join(""),
      )}
      ${btn("study", "Return to study →", "link")}
    </aside>`;
}

function mastery() {
  const m = state.mastery;
  const stages = {
    practice: "Reach each skill target to unlock the mixed assessment.",
    final:
      "Mixed assessment · " + m.remaining.length + " skills left to check.",
    integration: "One final problem combining your skills remains.",
    complete: "Mixed assessment complete.",
  };
  const archived = state.meta.skills.filter((s) => s.archived);
  const history = (state.updates || []).slice().reverse();
  const rows = state.meta.skills
    .filter((s) => !s.archived)
    .map((s) => {
      const p = state.stats[s.id];
      const prior = state.prior?.scores?.[s.id];
      const evidence = p.checks
        .slice()
        .reverse()
        .map(
          (e) => `<div class="check">
      ${tiny(date(e.date) + " / " + e.outcome + " / " + e.earned + " of 5")}
      <b>${esc(e.task)}</b><p>${esc(e.evidence)}</p>
      ${e.recall ? "<small>Unaided recall</small>" : ""}</div>`,
        )
        .join("");
      return `<details class="row" ${s.id === focus ? "open" : ""}>
      <summary><span>${esc(s.label)}</span><strong>${p.level}/5</strong></summary>
      <div class="inner">
        <progress max="5" value="${p.level}" aria-label="${esc(s.label)}"></progress>
        <p>${esc(p.status)} · Goal ${p.target}/5${p.ready ? " reached" : ""}</p>
        ${prior ? `<p><b>Prior diagnostic · ${prior.level}/5</b><br>${esc(prior.evidence)}</p>` : ""}
        ${p.due ? `<p class="quiet">Review ${date(p.due)}${p.review ? " (due)" : ""}</p>` : ""}
        ${!p.ready && p.checks.length ? `<p class="quiet">${p.demonstrations} distinct demonstrations · ${p.recalled ? "Recall recorded" : "Still need unaided recall"}</p>` : ""}
        ${demo ? "" : btn("focus/" + s.id, "Discuss this topic")}
        ${evidence || '<p class="quiet">No checks yet.</p>'}
      </div></details>`;
    })
    .join("");
  const latest = history.length
    ? `<details class="goal-log">
    <summary>Recent goal changes</summary>
    ${history.map((item) => goalChanges(item.changes, date(item.date))).join("")}</details>`
    : "";
  const inactive = archived.length
    ? `<details class="goal-log">
    <summary>Archived goals (${archived.length})</summary>
    ${archived.map((s) => `<p>${esc(s.label)}</p>`).join("")}
    <p>Ask your tutor to restore a goal and its evidence.</p></details>`
    : "";
  return `<div class="column">${tiny("Mastery goals")}<h1>${esc(state.meta.title)}</h1>
    ${
      demo
        ? ""
        : `<div class="goal-actions"><p>${esc(state.meta.goal)}</p>
      ${goalButton()}<p class="quiet">Ask the tutor to review the plan now, or describe a change in Study.</p>
      ${latest}</div>`
    }
    ${rows}${inactive}</div>
    <aside>${side("Course progress", total() + `<p>${stages[m.stage]}</p>`)}
    ${side(
      "How points work",
      "<p>Your tutor explains each score change. An increase needs two distinct demonstrations, including one unaided recall. A missed review can lower a score.</p>" +
        m.rubric
          .map((v, i) => `<p class="outline"><b>${i}</b>${esc(v)}</p>`)
          .join(""),
    )}
    ${btn("study", "Return to study →", "link")}</aside>`;
}

function paint() {
  document.title = state.meta.title + " · Folio";
  $("mode").textContent = demo ? "Offline example" : "Local · Codex";
  $("tabs").innerHTML = ["study", "book", "progress"]
    .map((v) =>
      btn(
        v,
        v[0].toUpperCase() + v.slice(1),
        "tab " + (v === view ? "on" : ""),
      ),
    )
    .join("");
  $("app").className = view;
  $("app").innerHTML = { study, book: bookPage, progress: mastery }[view]();
  if ($("draft")) $("draft").readOnly = busy;
  document.body.classList.toggle("busy", busy);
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
  if (!book.busy) return;
  pollTimer = setTimeout(async () => {
    if (busy) return monitor();
    try {
      const update = await send("status");
      if (busy) return;
      book = update.book;
      if (!book.busy) {
        if (view === "book") paint();
        if ($("bookState")) $("bookState").innerHTML = bookInfo();
        $("notice").textContent = book.message;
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
  if (action === "goals") view = "study";
  $("notice").textContent =
    action === "start"
      ? "Starting your Codex session…"
      : action === "goals"
        ? "Your tutor is reviewing the goals…"
        : ["turn", "focus"].includes(action)
          ? "Codex is thinking…"
          : "Updating…";
  if (action === "turn") {
    messages = messages.concat([["You", "<p>" + esc(draft) + "</p>"]]);
    draft = "";
  }
  paint();
  if (action === "turn") $("composer").scrollIntoView({ block: "nearest" });
  try {
    const result = await send(action, params);
    ({ state, version, focus, messages, book } = result);
    D.model = result.model;
    preview = false;
    const changes = messages.at(-1)?.[2];
    $("notice").textContent =
      ["turn", "goals", "focus"].includes(action) && changes?.length
        ? "Goals updated · See Progress for details"
        : "";
    if (action === "goals" || (action === "turn" && changes?.length))
      view = "study";
    if (action === "turn" || action === "reset") draft = "";
    if (action === "focus" || action === "reset") view = "study";
  } catch (e) {
    if (action === "turn") {
      messages = messages.slice(0, -1);
      draft = params.text;
    }
    $("notice").textContent = e.message;
  } finally {
    busy = false;
    paint();
    monitor();
    if ($("draft")) {
      $("draft").focus({ preventScroll: true });
      if (messages.length > 1)
        $("composer").scrollIntoView({ block: "nearest" });
    }
  }
  if (action === "reset" && !messages.length) return request("start");
}

function act(action) {
  if (!busy) $("notice").textContent = "";
  if (["study", "book", "progress"].includes(action)) {
    view = action;
    paint();
    window.scrollTo(0, 0);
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
    return;
  }
  if (action === "toggle") {
    preview = !preview;
    paint();
    return;
  }
  if (action.startsWith("focus/"))
    return request("focus", { skill: action.slice(6) });
  if (action === "send")
    return draft.trim() && request("turn", { text: draft });
  return request(action);
}
document.addEventListener("click", (e) => {
  const button = e.target.closest("button[data-do]");
  if (button) act(button.dataset.do);
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  act("send");
});
document.addEventListener("input", (e) => {
  if (e.target.id === "draft") draft = e.target.value;
});
document.addEventListener("keydown", (e) => {
  if (
    e.target.id === "draft" &&
    e.key === "Enter" &&
    !e.shiftKey &&
    !e.isComposing
  ) {
    e.preventDefault();
    act("send");
  }
});
paint();
monitor();
if (!demo && !messages.length) request("start");
