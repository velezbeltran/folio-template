// Use the original TeX in Pandoc's annotations. Native MathML remains a
// fallback for extensions outside KaTeX's vocabulary.
function formula(tex, display) {
  const node = document.createElement("span");
  try {
    katex.render(tex, node, {
      displayMode: display, throwOnError: true, trust: false,
      strict: "ignore", maxExpand: 500, maxSize: 20,
    });
    return node;
  } catch {
    return null;
  }
}

function typeset(root) {
  for (const math of root.querySelectorAll("math")) {
    if (math.closest(".katex")) continue;
    const tex = math.querySelector('annotation[encoding="application/x-tex"]');
    if (!tex) continue;
    const rendered = formula(tex.textContent, math.getAttribute("display") === "block");
    if (rendered) math.replaceWith(rendered);
  }
  for (const label of root.querySelectorAll(".plot-label")) {
    const el = document.createElement("span");
    if (composeMath(el, label.textContent, false)) label.replaceChildren(el);
  }
}

// Leave the textarea (and its selection, IME and undo stack) untouched.
// Preview text is always text, never learner-supplied HTML.
function composeMath(el, text, partial) {
  const tokens = /\x60+|\\[([]|\\.|[$]{1,2}/g;
  let from = 0, count = 0, hint = "", token;
  while ((token = tokens.exec(text))) {
    const open = token[0];
    if (open.startsWith("\x60")) {
      const end = text.indexOf(open, tokens.lastIndex);
      if (end === -1) break;
      tokens.lastIndex = end + open.length;
      continue;
    }
    const close = {"$":"$", "$$":"$$", "\\(":"\\)", "\\[":"\\]"}[open];
    if (!close) continue;
    const start = tokens.lastIndex;
    if (open === "$" && /\s/.test(text[start])) continue;
    let end = start;
    while (end < text.length && !text.startsWith(close, end))
      end += text[end] === "\\" ? 2 : 1;
    const incomplete = end >= text.length;
    if (incomplete && !partial) break;
    const raw = text.slice(start, end);
    if (incomplete && (!raw || (open === "$" && /^\d+([.,]\d+)?\s/.test(raw)))) break;
    const block = open === "$$" || open === "\\[";
    const rendered = formula(raw, block);
    el.append(text.slice(from, token.index));
    from = tokens.lastIndex = Math.min(text.length, end + close.length);
    if (rendered) {
      if (block) rendered.classList.add("equation");
      el.append(rendered);
    } else {
      el.append(text.slice(token.index, from));
      hint = "Check the TeX";
    }
    if (incomplete) hint = "Close with " + close;
    count++;
  }
  el.append(text.slice(from));
  if (partial) $("math-hint").textContent = hint;
  return count;
}

function pendingMessage(text) {
  if (!document.createElement) return "<p>" + esc(text) + "</p>";
  const el = document.createElement("div");
  el.className = "pending";
  composeMath(el, text, false);
  return el.outerHTML;
}

let previewTimer, previewOpen = true;
function bindPreview() {
  const pane = $("math-preview");
  if (!pane?.addEventListener) return;
  pane.addEventListener("toggle", () => { previewOpen = pane.open; });
  schedulePreview(true);
}

function schedulePreview(now = false) {
  clearTimeout(previewTimer);
  const pane = $("math-preview");
  if (!pane?.addEventListener) return;
  const value = typeof view !== "undefined" && view === "book" ? editorDraft : draft;
  if (!/[$]|\\[([]/.test(value)) {
    pane.hidden = true;
    $("preview-content").replaceChildren();
    return;
  }
  function update() {
    if (!pane.isConnected) return;
    const area = $("preview-content");
    const stick = area.scrollHeight - area.clientHeight - area.scrollTop < 8;
    const thread = document.querySelector(".thread");
    const tail = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 10;
    const body = document.createDocumentFragment();
    pane.hidden = !composeMath(body, value, true);
    area.replaceChildren(body);
    if (stick) area.scrollTop = area.scrollHeight;
    if (tail) thread.scrollTop = thread.scrollHeight;
  }
  if (now) update();
  else previewTimer = setTimeout(update, 70);
}
