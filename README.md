# Folio

Folio is a single-learner study app. Your signed-in Codex CLI runs a conversation and a separate textbook editor. Study follows the [tutor guide](instructions/tutor/tutor.md). A new learner starts with a short diagnostic. A returning learner gets a suggestion based on the latest handoff and tutor notes. You can redirect the conversation, ask for a proof or choose any skill from Progress. Book opens a conversation with the editor alongside a PDF typeset from the local LaTeX manuscript.

GitHub Pages serves only **Coming soon** from `docs/`. The public repository contains the reusable app and fictional examples. Keep personal courses outside this repository. Never put a course, PDF or walkthrough in `docs/`.

## Math and plots in chat

Type `$x^2$` or `$$\int_0^1 f(x)\,dx$$` to see the live preview inside the composer. The preview also recognizes `\(...\)` and `\[...\]`. Click **Math preview** to collapse it. Drafts are typeset in the browser and the original source is sent when you submit.

Ask the tutor to plot a function, compare several curves or draw points and vectors. Figures stay with saved replies in conversation history. The plot tool samples a finite grid, so use care around narrow features and discontinuities. The PDF editor is separate.

## Study with the book

Select **Read alongside** to keep the PDF beside the conversation. On narrow screens the book sits above chat. The reader keeps its page while you type and send answers. With Poppler installed (pdftotext and pdftoppm), Folio renders pages locally with a chapter and page menu and zoom controls. Use **Open PDF** to search, select text or follow links. Without Poppler, Folio uses the browser’s PDF viewer. Use **Book** for a larger view and the LaTeX diff.

Use **Discuss with editor** to take a specific exchange into the Book tab. You can also ask the tutor for a draft directly. Compare it with the current PDF and request revisions in Book before accepting it.

Click the model name below the message box to choose a model, reasoning effort and speed for the session. Choices come from your local Codex catalog. Faster tiers can consume more of your allowance. The tutor and editor share your model, effort and speed selection for subsequent turns. A live indicator shows elapsed time and available activity labels. Expand the timing above a reply to see activities and a link to new notes when available. Private reasoning and raw tool outputs stay out of the interface.

## Start locally

Use Git 2.29+, Python 3.10+, Pandoc 3, a current Codex CLI with `app-server --stdio` and pdfLaTeX. Chat uses bundled KaTeX and its fonts. For expressions outside its vocabulary, Folio keeps Pandoc’s MathML and embeds Latin Modern Math when available. Check `codex login status` and run `codex login` if needed.

From the checkout, install Folio once with uv. An editable installation picks up changes to Python, instructions, templates and frontend assets on restart. Run subsequent commands from any directory.

```sh
uv tool install --editable .
folio study least-squares --open
```

If your shell cannot find the command, add the directory shown by `uv tool dir --bin` to your PATH. You can also use `python3 -m pip install -e .` inside a virtual environment. To install a fixed copy, omit `-e`. The local distribution name is `folio-study`, and the command and Python package are both `folio`.

On first use this copies a fictional subject into `~/folio-study/least-squares/` by default with an empty history. A Spanish example is also available. Use one tab at the random loopback URL printed by the command. Stop with Control+C before editing the same files by hand. Restart to load those edits. Earlier Markdown courses are converted alongside their originals on first study. Subsequent edits use the LaTeX sources.

In automatic mode Folio checks the Codex model list, prefers `gpt-6.3-astra` with high reasoning and otherwise uses the advertised default or first available model supporting the requested effort. The session shows the selected model. Set `FOLIO_CODEX` to an absolute CLI path to use a specific installation. If Codex rejects the model, choose an available ID in Codex and pass `--model ID`. Set `--effort high` to choose reasoning effort. The environment variables `FOLIO_MODEL` and `FOLIO_EFFORT` provide persistent defaults. Both tutor and editor use those settings.

The server runs on your computer. Messages, relevant chapters, summaries and evidence go to Codex for inference under your account and can consume usage. No API key is stored in this project. The tutor starts in the personal course folder. It can read course files and use available read-only Codex tools to check calculations. The editor can request excerpts from the shared reference library. Material it inspects may be included in model context. The editor and reflection worker each run in temporary directories. All threads are ephemeral, with write access and approvals disabled. Folio saves assessments, insights and handoffs in `memory/shared/history.jsonl`. New conversation clears the visible chat and starts a fresh thread with the latest notes and handoff. It keeps scores and book changes.

## How tutoring works

The tutor writes ordinary Markdown. A follow-up can be just your message. Folio supplies an opening brief and refreshes relevant context when it changes. The tutor can teach, explain, or ask a question without filling out a form. The editor also uses free-form conversation and dedicated tools. The reflection task returns structured notes.

The [course tools](src/folio/tools/tutor.py) let the tutor act when it needs to.

| Tool | Purpose |
|---|---|
| `plot` | Draw curves, points and arrows in chat from labeled data or real functions. |
| `inspect_learning`, `search_history`, `consult_book` | Look up evidence, previous conversations and the actual manuscript. |
| `update_learner_model`, `update_plan` | Leave an observation or a next step, with a link back to the exchange. |
| `update_skill` | Revise one skill’s notes, save an observation or change the tutor's rating with a reason. |
| `update_goal` | Add, revise, archive or restore a broad skill or revise the course objective. |
| `request_reflection` | Have a separate session review the evidence and reconcile the notes. |
| `request_book_revision` | Flag an improvement for a scheduled review or request a draft for the learner. |

Actions are staged until the turn succeeds. Quoting a tool call in chat has no effect. A conversation without tools still leaves a discussion record and, if enabled, a transcript. When there is no new handoff, the next tutor can see a short excerpt of the last saved exchange. A new project starts with a separate planning tool that previews a map for your approval.

## Tutor memory

Open **Progress → Tutor notes** to read your priorities, recent observations and the tutor's interpretation of your work. Use **Edit notes** to correct it or change your next steps. New observations and the latest next step appear immediately. Reflection consolidates them into durable notes. Editing either document takes precedence over earlier suggestions for that document. The files `memory/tutor/LEARNER.md` and `memory/tutor/PLAN.md` live inside your private course. Your teaching preferences live separately in `PROJECT_INSTRUCTIONS.md`.

**Reflect on progress** asks a separate Codex thread to review recent observations, relevant excerpts, earlier assessments and the starting diagnostic. It can revise the notes and plan only. By default, it can also run at the tutor's request, after six new study records or when starting a new conversation with at least three new records. A concurrent edit takes precedence over an older reflection. Turn off background reflection in **Edit notes** to run it manually. Reflection uses your Codex allowance.

**Session → Conversations** lets you search or delete saved exchanges. Folio saves completed study turns locally in `memory/shared/conversations/` by default. You can stop saving new transcripts independently under **Edit notes**. Deleting a transcript closes the live chat. It preserves assessments, teaching notes, the manuscript and any source documents. Correct notes separately when necessary.

**Progress** opens with the broad skill map. Expand a skill to see why it has its rating, read the tutor's notes or choose **Study this skill**. **Edit notes** lets you correct the tutor's understanding. An edit reaches the tutor on the next turn and leaves your rating unchanged. The current page lives in `memory/tutor/skills/<id>.md`. Keep these pages in the private course folder. An empty skill needs no file.

The tutor receives a compact index and the page for the current skill. It can retrieve any other page, the reasoning behind a judgment and relevant prior work on demand. The general notes describe patterns across skills. The plan holds current priorities. Reflection can revise those two documents only. The textbook editor can use relevant notes to decide what to explain without including personal details in the manuscript.

## Make your own course

Courses default to `~/folio-study/`. To use another directory, set `courses` in `~/.config/folio/config.json`. An optional `references` key points the editor at your PDF library. Editable installs use the checkout’s `references/` by default. A regular installation uses `~/.config/folio/references/`. The library stays outside the distribution.

```json
{
  "courses": "~/Documents/Folio",
  "references": "~/Documents/Reference books"
}
```

Use absolute paths or paths beginning with `~/`. The environment variables `FOLIO_COURSES` and `FOLIO_REFERENCES` override the corresponding settings. To start a course in the configured directory, run the following commands.

```sh
folio new my-course --title "My subject" --goal "Explain the main idea and apply it to a new problem."
folio check my-course
folio study my-course --open
```

On first opening a blank course, describe your intended use and refine the proposed map in chat. **Accept map and begin** saves the broad skills, then starts placement. Planning earns no points. Until acceptance the proposal lives in the running session. Templates already have a map.

Each skill in `course.json` has an ID, a broad `label`, a related `chapter` and optionally a `description` of what mastery means. A single ability can span many topics. Earlier courses with `area` groups or a `skill-map.json` file open as one skill per group, using its first active ID. The old examples, chapter references and observations stay accessible. The original config stays intact until you revise the map. That revision preserves the old rows as source material, so subsequent changes and restarts keep the same IDs.

Blank courses start with a single chapter. To expand the manuscript, add chapters and associate skills with them in `course.json`. Define notation in `conventions.tex`. Add numbered LaTeX files under `book/`. Begin each file with `\chapter{Title}\label{chapter-id}` and give each section a stable label. Older section-based chapters are promoted automatically in memory. See the [book guidelines](instructions/editor/book_guide.md) for the writing and proof standards. Back up the entire personal directory, including hidden revision files.

For a previous conversation, add an optional `memory/shared/prior.json` in the personal course. Use the current skill IDs and explain the reasoning behind each starting rating. For example,

```json
{
  "focus": "explain",
  "resume": "Offer to revisit the last example or try a different one.",
  "scores": {
    "explain": {"level": 3, "evidence": "Completed a proof after a hint."}
  }
}
```

A prior rating starts a standalone skill. For a newly grouped skill the older judgments remain evidence about particular examples. Use **Review skills** for a fresh judgment of the whole ability, or provide a private `memory/tutor/skills/initial.json` containing an object keyed by broad skill ID, each with `level` and `evidence` as in the scores above. A later explicit judgment supersedes the starting assessment. Use `folio brief my-course` to inspect the opening context.

## Project instructions

Open **Study → Session → Project instructions**. During setup the same control appears beside the project title. Save up to 6,000 characters in the course’s optional `PROJECT_INSTRUCTIONS.md`. Stop Folio before editing the file by hand. Each agent receives its current preferences on its next turn. Saving preferences starts no model calls and never changes scores or approves a book edit.

| Role | Shared instructions | Purpose |
|---|---|---|
| `TUTOR_AGENT` | [Teaching](instructions/tutor/tutor.md) and [curriculum planning](instructions/tutor/curriculum.md) | Plan the course, teach, assess work and maintain skill notes. |
| `EDITOR_AGENT` | [Editing](instructions/editor/editor.md) and [book guide](instructions/editor/book_guide.md) | Discuss and revise the manuscript with the learner’s approval. |
| `REFLECTION_AGENT` | [Reflection](instructions/reflection/reflection.md) | Consolidate the learner profile and study plan. |
| `DEVELOPMENT_AGENT` | [AGENTS.md](AGENTS.md) | The regular Codex session working on Folio’s code. It runs separately from study sessions. |

For general teaching preferences, write ordinary Markdown. As in earlier courses, the tutor and reflection worker receive this text. For finer control, use any of these headings on a separate line.

```markdown
## ALL_AGENTS
Use the notation of the current textbook.

## TUTOR_AGENT
Let me try the decisive proof step before offering a hint.

## EDITOR_AGENT
Introduce each new space with one geometric example.

## REFLECTION_AGENT
Record which estimates I found independently and which required help.
```

A heading applies until the next agent heading. Other Markdown headings stay inside the current section. `ALL_AGENTS` reaches the three runtime agents. Use the repository’s `AGENTS.md` for development instructions. Folio filters the project text before sending it to Codex. Role selection directs preferences, while the agents still share relevant study evidence. The tutor can also read files in the course. Keep secrets out of project instructions.

Shared guides live in the application. Restart Folio after changing a guide to use it across existing courses. Each course keeps its own preferences and memory. Copying a template only supplies starting material.

### Course storage

New courses use `schema_version` 2 in `course.json`. Each course has one active curriculum. A grouped skill may retain earlier topics under `sources` so that older evidence still resolves to the correct skill. The book, its notation, the project instructions and the curriculum stay at the root.

| Location | Contents |
|---|---|
| `memory/tutor/` | Learner profile, plan and skill pages |
| `memory/editor/` | Book plan, editorial decisions and ideas to revisit |
| `memory/shared/` | Study history, imported evidence and saved conversations |
| `.folio/` | Editor conversation and pending work, reflection cursor, private editions, locks and recovery journals |

Unversioned courses still use their original paths. Folio leaves them in place. Back up the complete course before converting it. Changing a version number alone cannot move the files.

## Book updates

Open **Book** at any time. The editor works alongside the current PDF in a conversation of its own. Use **Discuss** in the reader to quote a passage, or **Discuss with editor** on a study reply to attach the exchange and its figures. You can ask for advice, debate an idea, suggest a change or request a draft. Your unfinished study answer stays in its own composer. Editorial conversations do not affect mastery scores.

### When the editor takes the initiative

Folio normally invites a review every **10 study sessions**. The first real study exchange in a new conversation or after an hour away starts a session. Opening the app, changing focus, reviewing goals and talking to the editor do not advance the count. Reviews wait while a proposal or draft is open. Study can continue. A successful review covers the study records available when it began. Asking a question or requesting a draft leaves the count alone.

Use **Book → Options** to choose a different number of sessions, count individual exchanges or turn automatic reviews off. A saved course preference takes priority over the startup defaults. Existing courses with automatic updates disabled stay manual. For other courses, use `--review-sessions 10` or `--edit-every 8` for an initial cadence. Use **Review recent study** for an early review or start with `folio study my-course --open --review-book`.

The editor follows [editor guide](instructions/editor/editor.md) and [book guide](instructions/editor/book_guide.md). It looks across the manuscript, recent discussions, suggestions, references and earlier editorial decisions. It can propose cutting a detour, connecting two proofs, reordering chapters, adding missing material or leaving the book alone. It can inspect the original exchange behind a study record and its plot data. With Poppler installed it can consult individual PDF pages in the application’s [shared reference library](references/README.md). All courses can use the same books. Git ignores these PDFs. Codex receives their names and any requested excerpts. For scans, install Tesseract with English data. Check equations transcribed by OCR.

### Making a decision

A review can update the editor's private notes and propose revisions. It cannot change the manuscript. The proposal describes the plan and the chapters involved. Discuss it in the same chat to refine it.

- **Approve and apply** authorizes the current plan. The editor writes a staged copy, then Folio checks cross-references and compiles it. Changes outside the approved chapters, changes to chapter order or removal of existing labels require a preview. Within a chapter the editor exercises judgment. Choose a preview first if you want to check the exact text.
- **Preview draft** opens a working PDF beside the discussion. Ask for another pass or compare it with the current edition. **Add to book** installs that draft. **Discard** keeps the current edition.
- **Defer** saves the idea or draft under **Options**. Reopen it later or discuss it against a newer edition. **Dismiss** closes a recommendation.

Every applied revision accumulates yellow highlights against the last reviewed edition. **Mark reviewed** clears the highlights and keeps the new text. **Next change** moves between marked pages. Poppler compares typeset words, so layout changes, hyphenation and mathematical symbols can affect matching. **Compare LaTeX** gives the exact source differences, including deletions. The current PDF is `book.pdf` in the course. Run `folio book my-course` to rebuild it after manual changes. Check mathematical correctness before relying on an edit.

### Editorial memory

The editor keeps one Codex thread while Folio is running. After a restart, a fresh thread receives the current book outline, recent saved discussion, active proposal or draft and editorial notes. Earlier messages, editions and exchanges are available through tools. **Book → Options** shows the private planning pages in `memory/editor/`. `BOOK_PLAN.md` describes the order of ideas and their prerequisites. `EDITORIAL_NOTES.md` records durable choices and reasons. `BOOK_INBOX.md` holds ideas to revisit.

Conversation saving controls new chat history. When it is off, recent exchanges are available in memory. Existing archives, editorial notes, proposals, drafts and decisions remain local. A request is stored while in flight or awaiting recovery. Codex receives relevant material when it works. Personal assessments stay out of the manuscript.

### Recovery and disk use

Each course has a local bare Git repository in .folio/editions.git. It has no remote. It stores the ordered chapter sources and three editorial pages. It never tracks rendered PDFs, reference files, conversations, skill records or credentials. Git reuses unchanged blobs and periodically packs older objects. The first review imports a verified sequence of earlier revisions when available. Imports leave older revision files in place. Keep a separate backup of the entire course directory, including conventions.tex, course.json and .folio/. Local history cannot recover a lost disk.

**Book → Options → Version history** lets you inspect a source diff or open an older version as a draft. Accepting it creates a new revision and leaves your learning record alone. **Undo last edit** restores the previous sources and editorial pages. Drafts and failed checks remain in local history. An invalid version may have a source diff only. Git history grows with edits. During publication there is one temporary recovery copy of the current PDF.

Folio checkpoints staged changes and keeps the current PDF while it works. If the final validation fails, the editor gets one repair turn. A failed job pauses automatic retries without consuming study exchanges. Choose **Retry review** to resume it. A failed attempt to apply an approved plan always returns as a preview on retry. Restarting the app recovers an interrupted publication before loading the book. If another program changed a file involved in an interrupted operation, preserve those edits before resolving the conflict.

## Updating goals

Use **Review skills** in Study or Progress to ask the tutor to review the map and existing work. You can also ask for specific edits in chat. The tutor can initiate changes when it finds a real gap in the curriculum or its judgment changes. There is no schedule for changing goals or ratings.

Folio stores the curriculum in `course.json` and the reasons for rating changes in `memory/shared/history.jsonl`. The tutor explains material changes. Progress shows the last 20 sets of changes and the history of each skill. Archiving a skill preserves its evidence. Reviewing skills does not advance the textbook schedule.

## Mastery

A skill has one current rating. The points total sums the ratings. The number of skills assessed and the number mastered are shown separately. Unassessed skills have no grade. The scale runs from 1 (introduced), through 2 (developing), 3 (working with guidance) and 4 (independent transfer) to 5 (mastery). At mastery the learner can reason from first principles, handle new situations and explain the limits of an argument.

The tutor judges the whole body of work and can revise a rating in either direction. Exercises, hints and notes never move the score automatically. A single substantial proof may change the judgment of several skills. The app validates IDs, levels and a reason for every change. It does not impose an exercise count, a recall flag or a mandatory sequence of tests. Earlier records keep their history.

## Development

| Location | Responsibility |
|---|---|
| [src/folio](src/folio/) | Command line, configuration, course storage, study sessions, rendering and HTTP server |
| [agents](src/folio/agents/) and [tools](src/folio/tools/) | Codex sessions, context assembly and validated agent actions |
| [memory](src/folio/memory/) and [assessment](src/folio/assessment/) | Course paths, evidence, notes, objectives and ratings |
| [textbook](src/folio/textbook/) | LaTeX compilation, editorial workflow and recovery |
| [frontend](frontend/) | Browser pages, scripts, CSS and bundled KaTeX |
| [instructions](instructions/), [templates](templates/) and [examples](examples/) | Role guides, fictional starting courses, LaTeX layout and demo data |
| [tests](tests/) | Unit tests, integration workflows, frontend checks and fixtures |

Run `make test` from the checkout with Python and Node. It exercises the working tree using fictional courses and a simulated Codex server. `make smoke` repeats the integration workflow over loopback. `make demo` writes the standalone walkthrough and sample PDFs to `dist/demo/`.

Use `uv build` to produce a source archive and wheel. `make test-package` builds in a temporary directory and checks the installed wheel outside the checkout, including its assets and offline study workflow. Reinstall after changing packaging metadata or entry points.

### Why Folio works this way

- **A conversation can be enough.** Requiring a report after each answer makes
  tutoring rigid. Let the tutor choose how to teach and when to call a tool.
  Folio validates proposed changes and saves them after a successful turn.
- **A note and a grade answer different questions.** A recurring difficulty may
  change tomorrow’s lesson. Changing the rating for a broad skill takes an
  explicit judgment grounded in the learner’s own work. Exercise counts alone
  cannot tell us how much help the learner needed.
- **Memory is selective and correctable.** Start with the current skill, the
  learner’s corrections and the unfinished question. Retrieve earlier evidence
  when it matters. If a tutor forgets something, first check what was saved,
  what reached the next turn and how the tutor used it.
- **The learner helps shape the book.** Adding a paragraph for every useful
  exchange can bury the main argument. The editor can propose a rewrite, a
  cut or no change. The learner approves a plan or draft before the manuscript
  changes. Marking the result reviewed clears the highlights.

### Open question

Does a returning tutor actually use a correction? In the fictional least-squares
course, replace “needs help deriving the normal equations” with “can derive
the normal equations but can't explain why two coefficient vectors can give
the same fit.” Start a new conversation.

[Conversation tests](tests/unit/test_conversation.py) check what reaches the tutor.
To assess the response itself, repeat the same case before and after a change
with the same model settings. Count how often the opening explores the
coefficient ambiguity and how often it assumes the old difficulty. Report
both counts, the number of trials and an example of a miss if there was one.
