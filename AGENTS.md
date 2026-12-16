# Working with Folio

Keep `docs/` limited to the Coming soon page. Use `templates/` for fictional subjects and `tour/` for fictional evidence. Keep private material in the configured `FOLIO_COURSES` directory or ignored `courses/`. Never commit personal courses, transcripts, local links, PDFs or model credentials.

## Tutor

Follow [the tutor guide](TUTOR.md). Agree on a few broad transferable skills and describe what mastery looks like. Read the current context with `python3 folio.py brief SLUG`. Build on previous work and learner corrections. Use the current skill page and retrieve details as needed. Keep the live question in view while following useful detours.

Assess only work the learner showed. Let the tutor judge each skill as a whole, with a specific reason for a change. Never infer audio performance from text. Preserve history and original diagnostic evidence. Use the live app for logging and stop it before editing a course by hand.

## Updating goals

Use explicit tutor decisions on learner request or when a concrete need or demonstrated change warrants it. Explain the reason. Keep skill IDs stable. Archive only on request. An observation or review request earns no points. Keep private Markdown pages in the personal course's `skills/` folder.

## Course and manuscript

Use `python3 folio.py new SLUG` to start or `--from least-squares` to copy a fictional subject. Give each skill a permanent ID, a broad label, an optional mastery description, a chapter label and an optional list of related prerequisites. Define each new term and symbol in context. Keep shared conventions compact. Organize chapters by mathematical purpose. Read [BOOK_GUIDE.md](BOOK_GUIDE.md) before editing.

Use native LaTeX, one labeled chapter per file. Check neighbouring chapters and preserve cross-references. Keep the main argument coherent and use recurring difficulties to select examples. Leave untested exercises open. Only add material when it improves the book. Record a useful insight at natural pauses. Follow [EDITOR.md](EDITOR.md) for the continuing editorial conversation. Scheduled reviews can suggest changes and save editorial notes only. Keep edits staged until the learner approves the plan or accepts the draft. Marking a revision reviewed clears the accumulated highlights. Keep the course-local Git history in .folio/editions.git private and disconnected from GitHub. Never include PDFs, transcripts, references or personal notes in the application repository.

Run `python3 folio.py check SLUG` and `python3 folio.py book SLUG` after manual edits. Run `make test` before releasing app changes. Check that personal data and generated files are excluded from the diff.
