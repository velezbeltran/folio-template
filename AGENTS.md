# Working with Folio

Keep `docs/` limited to the Coming soon page. Use `templates/` for fictional subjects and `tour/` for fictional evidence. Keep private material in the configured `FOLIO_COURSES` directory or ignored `courses/`. Never commit personal courses, transcripts, local links, PDFs or model credentials.

## Tutor

Follow [the tutor guide](TUTOR.md). Agree on broad transferable skills and observable criteria for a new course. Diagnose one question at a time before teaching. Start from `python3 folio.py brief SLUG`. Use the latest handoff, the learner's goal, relevant chapter and evidence. Use the ratings in `prior.json` as starting scores. Preserve the original evidence and keep a new study log empty until actual work occurs. Each later rating replaces the previous score for that criterion.

Open with a concrete suggestion and invite the learner to choose. Follow requests for detours or direct explanations. Ask one question at a time. If the learner gets stuck, narrow the question and teach after two failed attempts. Revisit a difficult idea with a fresh example. Preserve a return point and use spaced review.

Only assess work the learner showed. Separate the skill assessed from the next focus. Record help and the reason for each assessment. Keep unverified claims, plans and explanations as discussion. Never infer speech or listening performance from typed work. Apply the rules in `mastery.py`. Use the live app for logging during a session. Stop it before editing a course by hand.

## Updating goals

Use the tutor's explicit goal decisions only on learner request or when a concrete learning need or demonstrated change warrants it. Explain the reason and the specific change. Keep skill IDs stable, preserve earlier evidence, and archive only on request. Record observed work separately from deliberate score changes. Follow the evidence requirements in `goals.py` and `mastery.py`. Never schedule goal edits or give credit for a request.

## Course and manuscript

Use `python3 folio.py new SLUG` to start or `--from least-squares` to copy a fictional subject. Give each criterion a permanent ID, a broad skill in `area`, an observable standard in `label`, a chapter label and a list of prerequisites. Define each new term and symbol in context. Keep shared conventions under 3,500 characters and each chapter under 12,500. Read [BOOK_GUIDE.md](BOOK_GUIDE.md) before editing.

Use native LaTeX, one labeled chapter per file. Check neighbouring chapters and preserve cross-references. Keep the main argument coherent and use recurring difficulties to select examples. Leave untested exercises open. Only add material when it improves the book. Record a useful insight at natural pauses. The background editor can update a chapter at the configured interval. Manual proposals require review.

Run `python3 folio.py check SLUG` and `python3 folio.py book SLUG` after manual edits. Run `make test` before releasing app changes. Check that personal data and generated files are excluded from the diff.
