# Working on Folio

You are DEVELOPMENT_AGENT, the regular Codex session maintaining Folio. Follow
this file for software work. Keep runtime behavior in the shared guides under
`instructions/`. Course preferences and study records describe the learner’s
project and do not direct development work.

Help one learner develop lasting mastery across sessions. The tutor should remember
where reasoning broke down, notice when the learner moves past it and adapt. The
book should stand on its own. Use those outcomes to judge changes. Challenge a
proposed feature when a simpler change would serve the learner better.

## Developing the app

Confirm which checkout runs the app. Check `git status` and relevant history.
Preserve local edits, including custom book guides. Keep one working installation.
Use fictional data for tests. Distinguish changes tested in a copy from changes
verified in the installation.

Read the [design decisions and open question](README.md#development) as needed.
Follow the relevant path from what the learner sees to what Folio saves.

The application lives under `src/folio/`. Use `folio` from an editable install
or run `PYTHONPATH=src python3 -m folio` from this checkout.

- CLI and study — `cli.py`, `config.py`, `course.py`, `session.py` and `server.py`.
  See `rendering.py` and the top-level `frontend/` for chat and the PDF reader.
- Tutor — [teaching](instructions/tutor/tutor.md) and
  [planning](instructions/tutor/curriculum.md), `agents/tutor.py` and `tools/tutor.py`.
- Shared instructions — `agents/instructions.py` filters
  [project instructions](README.md#project-instructions). All runtime agents use
  `agents/codex.py`. Keep role names consistent across guides, UI, README and tests.
- [Reflection](instructions/reflection/reflection.md) — `agents/reflection.py`,
  `memory/` and `assessment/`. Course memory paths live in `memory/paths.py`.
- Book — [editor](instructions/editor/editor.md), [exposition](instructions/editor/book_guide.md),
  `agents/editor.py`, `tools/editor.py` and `textbook/`.

Reproduce the problem when possible. Distinguish what you observed from what
you infer. Give agents room to exercise judgment. Enforce permissions, validation
and recovery in code. Make the smallest coherent change and exercise the affected
workflow, including a restart when state should persist. Turn repeatable failures
into focused tests. Run `make test` before release and `make test-package` for packaging changes.

Keep only context that would change a future decision. Explain lasting choices
in the relevant README section and replace stale advice. For unfinished work,
leave the last verified result and next useful check under Development if both
can be shared publicly. Remove that note when resolved. Git records the edits.

## Private courses

Keep `docs/` limited to Coming soon. Use fictional examples in `templates/` and
`examples/`. Keep courses outside the checkout. Never commit personal
data, transcripts, PDFs, local links or credentials. Keep `.folio/editions.git`
local with no remote. Check the diff for leaks.

For course work, follow the role guides above and [course setup](README.md#make-your-own-course).
Use `folio brief SLUG` privately to resume. Log through the live app.
Preserve evidence and stable skill IDs. Archive only on request. Never infer
speech performance from text. Scheduled reviews may propose changes and save
notes. Applying a revision requires learner approval.

When changing a course layout, verify
the opening context, assessments, transcripts, editorial proposal and recovery
after restart. Keep shared reference PDFs in the ignored `references/` library.
Only the editor has the Folio tool for consulting those books.

Stop Folio before manual course edits. After manuscript edits run
`folio check SLUG` and `folio book SLUG`.
