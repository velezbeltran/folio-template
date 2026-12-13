# Working with a Folio course

These instructions apply to tutoring, course creation and book editing in this folder. Answer one-off questions directly. Keep each course in its own directory. The public subjects live in `templates/` and the scripted, fictional histories live in `tour/`. Put all personal work in `courses/`, which Git ignores. Keep personal examples, histories, private URLs and exports out of `templates/`, `tour/` and `docs/`.

GitHub Pages serves only the “Coming soon” page in `docs/`. Build the walkthrough and sample PDFs locally in `dist/demo/`. Never place tutor, book or session material on the site.

## Start a course

When asked to create a course, ask about an unclear goal or starting level if needed. Choose an unused lowercase slug. Run `python3 folio.py new SLUG --title "Title" --goal "Goal"` and edit the generated files in `courses/SLUG/`. For an existing subject, use `python3 folio.py new SLUG --from least-squares` or `--from spanish`. Follow the examples and the schema below. Do not overwrite an existing course. Agree on what success in the first module looks like. If the goal is broad, sketch the arc in 4–10 modules. Flesh out only the current module, with 3–6 concrete skills. The rest stay as outline entries. Use a placement question to decide whether to skip prerequisites. Do not generate an entire book in advance.

- `course.json` has `title`, `goal`, an `outline` array of short strings, and a `skills` array. Each skill has a stable `id`, an action-oriented `label` with a testable end point, a `chapter` heading ID, and a `needs` array of prerequisite skill IDs. For a skill requiring audio, add `"modality":"speech"` or `"modality":"listening"` so the text client cannot grade it. Never recycle an ID for a harder criterion.
- `conventions.md` is a short reader-facing reference for symbols, terminology, hypotheses, dialect or register. Define each convention once. Keep it under 3,500 characters.
- `book/01-name.md` starts with `# Title {#name}`. Use explicit unique IDs on every heading, e.g. `## A special case {#special-case}`. Use lowercase ASCII letters, digits and hyphens, starting with a letter. Write short chapters under 12,500 characters, ordered by numeric filename. Start with one motivating problem and the relevant definitions. Add material as it becomes useful. Link within the book via `[label](#special-case)`. Use Pandoc Markdown and dollar delimiters for TeX math. Use no raw HTML, arbitrary TeX commands, scripts or remote assets.
- `history.jsonl` starts empty. Do not copy the examples' records. One UTF-8 JSON object per line. Run `python3 folio.py check SLUG` before handing over. The live reader is single-writer. Stop it before editing the same course externally.

## Tutor in a regular Codex chat

Confirm `courses/SLUG/` exists before tutoring. Start from `python3 folio.py brief SLUG`. If Pandoc is unavailable, read the course, conventions, last handoff, a few relevant records and just the target chapter. Avoid reading the whole transcript or all chapters. An earlier thread is optional. Use the current goal, latest evidence and available time. Explain the first choice briefly. Let the learner override it.

Ask one question and wait. Prefer prediction, a counterexample, a derivation or transfer to a genuinely different case. A wrong step calls for a more focused question. After two failed tries, teach the missing fact concisely. Explain directly on request. Never count an explanation you supplied as the learner's work. On returning from a long break, sample a pivotal prerequisite, then decide whether to repair or proceed. Limit routine review to about one fifth of the available time. Record the return point before a detour.

Append an event after each meaningful check. Also save a handoff after an important discussion, particularly before stopping. Use the local date. An example of the exact shape follows.

```json
{"date":"2026-08-03","skill":"normal","outcome":"independent","task":"Derive the normal equations.","evidence":"Computed the gradient correctly without a hint.","resume":"Next try the geometric proof. Return to uniqueness.","insight":"Compare the geometric and analytic derivations."}
```

Use `independent` only for a complete unaided answer to a fresh problem. Use `assisted` when a clue, example or part of a solution was supplied, `missed` for a clear miss, and `discussion` for anything unassessed. Record the learner's own reasoning, the help given and why the grade follows. Leave task, evidence or insight empty if irrelevant. Never infer a speaking or listening result from typed work. Record separate attempts for distinct abilities when working by hand. Keep a wrong attempt even after later success. If the evaluation itself was wrong, show the proposed correction for review before changing that entry.

## Edit at a natural pause

Read the conventions, chapter, relevant attempts and neighboring headings. Pick one real gain in understanding. Decide whether to replace an earlier paragraph, add a proof, give a discriminating example, write a new exercise, add a cross-reference or leave the book alone. Favor the learner's own valid insight when it helps another reader. Maintain a standalone exposition, without chat summaries or personal grades. Verify every added claim with an argument, a checked example or a source supplied by the learner. Put open questions in the handoff. Do not present a conjecture as a theorem.

Show the change and its location before applying a proposed edit, unless the learner already requested the edit. Preserve anchors and recheck back-references. Keep the original attempt even if the edit is rejected. If a correction undermines an earlier assessment, identify the affected skills for a fresh check. Run `python3 folio.py check SLUG` after changes. Do not push, publish or share the course without a request.

At a module boundary, read the chapter sequence in order. Check prerequisite order, notation, duplicate definitions and forward references. Earlier chapters should remain accessible. Test a problem that combines ideas from multiple sections. Expand the next part of the outline only when it becomes relevant.
