# Folio

Folio is a single-learner study app. Your signed-in Codex CLI runs a conversation and a separate textbook editor. Study follows the [tutor guide](TUTOR.md). A new learner starts with a short diagnostic. A returning learner gets a suggestion based on the latest handoff and tutor notes. You can redirect the conversation, ask for a proof or choose any skill from Progress. Book opens a PDF typeset from the local LaTeX manuscript.

GitHub Pages serves only **Coming soon** from `docs/`. The public repository contains the reusable app and fictional examples. Keep personal courses outside this repository or in its ignored `courses/` directory. Never put a course, PDF or walkthrough in `docs/`.

## Math and plots in chat

Type `$x^2$` or `$$\int_0^1 f(x)\,dx$$` to see the live preview inside the composer. The preview also recognizes `\(...\)` and `\[...\]`. Click **Math preview** to collapse it. Drafts are typeset in the browser and the original source is sent when you submit.

Ask the tutor to plot a function, compare several curves or draw points and vectors. Figures stay with saved replies in conversation history. The plot tool samples a finite grid, so use care around narrow features and discontinuities. The PDF editor is separate.

## Study with the book

Select **Read alongside** to keep the PDF beside the conversation. On narrow screens the book sits above chat. The reader keeps its page while you type and send answers. With Poppler installed (pdftotext and pdftoppm), Folio renders pages locally with a chapter and page menu and zoom controls. Use **Open PDF** to search, select text or follow links. Without Poppler, Folio uses the browser’s PDF viewer. Use **Book** for a larger view and the LaTeX diff.

Ask for a chapter change in chat or choose **Edit book** below the message box to pick a chapter and send a precise instruction. Folio keeps your unfinished answer while you compose an edit. Choose **Whole book** or a starting chapter. The editor can coordinate changes across several chapters in a single draft. Select **Review draft**, compare it with the current PDF and accept or discard the change. An edit request earns no points.

Click the model name below the message box to choose a model, reasoning effort and speed for the session. Choices come from your local Codex catalog. Faster tiers can consume more of your allowance. Speed applies to tutor replies. The editor uses the selected model and effort at its usual speed. A live indicator shows elapsed time and available activity labels. Expand the timing above a reply to see activities and a link to new notes when available. Private reasoning and raw tool outputs stay out of the interface.

## Start locally

Use Git 2.29+, Python 3.10+, Pandoc 3, a current Codex CLI with `app-server --stdio` and pdfLaTeX. Chat uses bundled KaTeX and its fonts. For expressions outside its vocabulary, Folio keeps Pandoc’s MathML and embeds Latin Modern Math when available. Check `codex login status` and run `codex login` if needed.

```sh
python3 folio.py study least-squares --open
```

On first use this copies a fictional subject into `courses/least-squares/` with an empty history. A Spanish example is also available. Use one tab at the random loopback URL printed by the command. Stop with Control+C before editing the same files by hand. Restart to load those edits. Earlier Markdown courses are converted alongside their originals on first study. Subsequent edits use the LaTeX sources.

In automatic mode Folio checks the Codex model list, prefers `gpt-6.3-astra` with high reasoning and otherwise uses the advertised default or first available model supporting the requested effort. The session shows the selected model. Set `FOLIO_CODEX` to an absolute CLI path to use a specific installation. If Codex rejects the model, choose an available ID in Codex and pass `--model ID`. Set `--effort high` to choose reasoning effort. The environment variables `FOLIO_MODEL` and `FOLIO_EFFORT` provide persistent defaults. Both tutor and editor use those settings.

The server runs on your computer. Messages, relevant chapters, summaries and evidence go to Codex for inference under your account and can consume usage. No API key is stored in this project. The tutor starts in the personal course folder. It can read chapters and references and use available read-only Codex tools to check calculations. Material it inspects may be included in model context. The editor and reflection worker each run in temporary directories. All threads are ephemeral, with write access and approvals disabled. Folio saves assessments, insights and handoffs in `history.jsonl`. New conversation clears the visible chat and starts a fresh thread with the latest notes and handoff. It keeps scores and book changes.

## How tutoring works

The tutor writes ordinary Markdown. A follow-up can be just your message. Folio supplies an opening brief and refreshes relevant context when it changes. The tutor can teach, explain, or ask a question without filling out a form. Only the separate editor and reflection jobs return structured documents.

The [course tools](tutor_tools.py) let the tutor act when it needs to.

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

Open **Progress → Tutor notes** to read your priorities, recent observations and the tutor's interpretation of your work. Use **Edit notes** to correct it or change your next steps. New observations and the latest next step appear immediately. Reflection consolidates them into durable notes. Editing either document takes precedence over earlier suggestions for that document. The files `LEARNER.md` and `PLAN.md` live inside your private course. Your teaching preferences live separately in `PROJECT_INSTRUCTIONS.md`.

**Reflect on progress** asks a separate Codex thread to review recent observations, relevant excerpts, earlier assessments and the starting diagnostic. It can revise the notes and plan only. By default, it can also run at the tutor's request, after six new study records or when starting a new conversation with at least three new records. A concurrent edit takes precedence over an older reflection. Turn off background reflection in **Edit notes** to run it manually. Reflection uses your Codex allowance.

**Session → Conversations** lets you search or delete saved exchanges. Folio saves completed study turns locally in `conversations/` by default. You can stop saving new transcripts independently under **Edit notes**. Deleting a transcript closes the live chat. It preserves assessments, teaching notes, the manuscript and any source documents. Correct notes separately when necessary.

**Progress** opens with the broad skill map. Expand a skill to see why it has its rating, read the tutor's notes or choose **Study this skill**. **Edit notes** lets you correct the tutor's understanding. An edit reaches the tutor on the next turn and leaves your rating unchanged. The current page lives in `skills/<id>.md`. Keep these pages in the private course folder. An empty skill needs no file.

The tutor receives a compact index and the page for the current skill. It can retrieve any other page, the reasoning behind a judgment and relevant prior work on demand. The general notes describe patterns across skills. The plan holds current priorities. Reflection can revise those two documents only. The textbook editor can use relevant notes to decide what to explain without including personal details in the manuscript.

## Make your own course

To keep your personal data in a separate folder, set `FOLIO_COURSES` to its absolute path for every command.

```sh
export FOLIO_COURSES="$HOME/folio-study"
python3 folio.py new my-course --title "My subject" --goal "Explain the main idea and apply it to a new problem."
python3 folio.py check my-course
python3 folio.py study my-course --open
```

On first opening a blank course, describe your intended use and refine the proposed map in chat. **Accept map and begin** saves the broad skills, then starts placement. Planning earns no points. Until acceptance the proposal lives in the running session. Templates already have a map.

Each skill in `course.json` has an ID, a broad `label`, a related `chapter` and optionally a `description` of what mastery means. A single ability can span many topics. Earlier courses with `area` groups or a `skill-map.json` file open as one skill per group, using its first active ID. The old examples, chapter references and observations stay accessible. The original config stays intact until you revise the map. That revision preserves the old rows as source material, so subsequent changes and restarts keep the same IDs.

Blank courses start with a single chapter. To expand the manuscript, add chapters and associate skills with them in `course.json`. Define notation in `conventions.tex`. Add numbered LaTeX files under `book/`. Begin each file with `\chapter{Title}\label{chapter-id}` and give each section a stable label. Older section-based chapters are promoted automatically in memory. See the [book guidelines](BOOK_GUIDE.md) for the writing and proof standards. Back up the entire personal directory, including hidden revision files.

For a previous conversation, add an optional `prior.json` in the personal course. Use the current skill IDs and explain the reasoning behind each starting rating. For example,

```json
{
  "focus": "explain",
  "resume": "Offer to revisit the last example or try a different one.",
  "scores": {
    "explain": {"level": 3, "evidence": "Completed a proof after a hint."}
  }
}
```

A prior rating starts a standalone skill. For a newly grouped skill the older judgments remain evidence about particular examples. Use **Review skills** for a fresh judgment of the whole ability, or provide a private `skills/initial.json` containing an object keyed by broad skill ID, each with `level` and `evidence` as in the scores above. A later explicit judgment supersedes the starting assessment. Use `python3 folio.py brief my-course` to inspect the opening context.

## Project instructions

Open **Study → Session → Project instructions**. During initial setup, **Project instructions** is directly beside the project title. Edit the teaching preferences, then choose **Save instructions**. Save an empty field to clear them. The next tutor message uses the change, including when planning or reviewing skills. Saving does not start a new conversation, score an attempt or run the editor.

Folio keeps these preferences in the private course's PROJECT_INSTRUCTIONS.md and sends them to the tutor through your Codex account. They are separate from the shared [tutor guide](TUTOR.md) and the textbook. Stop the app before editing that file by hand.

## Book updates

By default, a separate Codex editor reviews the book after eight study exchanges. One learner message and its tutor reply count once. Openings, skill navigation, goal reviews and manual edits do not count. A manual draft leaves the automatic count intact. If a draft or another edit is still in progress, the review waits for the next study exchange after it finishes.

The editor follows [BOOK_GUIDE.md](BOOK_GUIDE.md). It can leave the manuscript alone, save an idea for later, revise a passage, move a section across chapters or reorganize the manuscript. Each review uses a temporary Codex thread and dedicated tools that work on a private staged copy. The editor can read or search complete chapters, look up archived exchanges and their plots, and compile or inspect the typeset book. It can consult PDF pages in the course’s references/ folder with Poppler. For scans, install Tesseract with English data. OCR can misread equations. Retrieved passages go to the selected Codex model.

The editor can keep three short private pages under .folio/. BOOK_PLAN.md describes the development and where the ideas belong. EDITORIAL_NOTES.md keeps durable preferences and deliberate omissions. BOOK_INBOX.md holds ideas to revisit. Book → Manuscript shows saved pages. Ask for a change using **Edit book**. The tutor receives the review summary on the next turn.

The review count survives restarts. The editor sees the unreviewed study records, recent exchanges, and excerpts of earlier saved exchanges from the batch. It can request complete exchanges by reference. If you turn off transcript saving, the current chat buffer still provides recent exchanges in memory. Existing saved transcripts remain accessible until deleted. An edit request is kept locally while work is in flight or awaiting retry. Personal assessments stay out of the manuscript.

Folio validates the assembled manuscript, preserves chapters tied to skills and checks all internal links. Labels can move across chapters. Removing an existing label triggers a draft for approval. Each changed manuscript must compile successfully before it can be installed. Review mathematical correctness yourself.

### Reviewing the PDF

Automatic edits accumulate until you select **Approve changes** in the Book tab or the study reader. **Review changes** opens the reader at the first marked page. Use **Next change** to move between marked pages. Approval removes the yellow highlights from the reader and local PDF and keeps the revised text. You can still undo the latest edit.

Manual drafts can span multiple chapters. Accepting one approves the affected chapters together. Outstanding edits in other chapters remain marked. Discarding a draft preserves the current edition. Review state stays in the private course across restarts.

Highlights compare the typeset words with the approved edition using Poppler’s `pdftotext`. Layout changes, hyphenation and mathematical symbols can affect word matching. **Compare LaTeX** shows exact source changes including deletions, even if highlighting is unavailable. Highlighting never changes the LaTeX manuscript.

Existing courses retain their configured `edit_every`. Use `--edit-every 8` to override an earlier interval or `--edit-every 0` for manual updates only. **Request an edit** lets you preview a draft PDF and accept or discard the change. The editor saves revisions in `.folio/`. The working PDF is `book.pdf` inside the course. Run `python3 folio.py book my-course` to rebuild it after a manual change.

### Recovery and disk use

Each course has a local bare Git repository in .folio/editions.git. It has no remote. It stores the ordered chapter sources and three editorial pages. It never tracks rendered PDFs, reference files, conversations, skill records or credentials. Git reuses unchanged blobs and periodically packs older objects. The first review imports a verified sequence of earlier revisions when available. Older revision files are preserved. Keep a separate backup of the entire course directory, including conventions.tex, course.json and .folio/. Local history cannot recover a lost disk.

**Book → Manuscript → Version history** lets you inspect a source diff or open an older version as a draft. Accepting it creates a new revision and leaves your learning record alone. **Undo last edit** restores the previous sources and editorial pages. Drafts and failed checks remain in local history. An invalid version may have a source diff only. Git history grows with edits. During publication there is one temporary recovery copy of the current PDF.

Folio checkpoints staged changes and keeps the current PDF while it works. If the final validation fails, the editor gets one repair turn. A failed job pauses automatic retries without consuming study exchanges. Choose **Retry review** to resume it. Restarting the app recovers an interrupted publication before loading the book. If another program changed a file involved in an interrupted operation, preserve those edits before resolving the conflict.

## Updating goals

Use **Review skills** in Study or Progress to ask the tutor to review the map and existing work. You can also ask for specific edits in chat. The tutor can initiate changes when it finds a real gap in the curriculum or its judgment changes. There is no schedule for changing goals or ratings.

Folio stores the curriculum in `course.json` and the reasons for rating changes in `history.jsonl`. The tutor explains material changes. Progress shows the last 20 sets of changes and the history of each skill. Archiving a skill preserves its evidence. Reviewing skills does not advance the textbook schedule.

## Mastery

A skill has one current rating. The points total sums the ratings. The number of skills assessed and the number mastered are shown separately. Unassessed skills have no grade. The scale runs from 1 (introduced), through 2 (developing), 3 (working with guidance) and 4 (independent transfer) to 5 (mastery). At mastery the learner can reason from first principles, handle new situations and explain the limits of an argument.

The tutor judges the whole body of work and can revise a rating in either direction. Exercises, hints and notes never move the score automatically. A single substantial proof may change the judgment of several skills. The app validates IDs, levels and a reason for every change. It does not impose an exercise count, a recall flag or a mandatory sequence of tests. Earlier records keep their history.

## Development

`make test` runs unit tests, a simulated Codex session through the HTTP handler, PDF checks and a JavaScript interface test. Node is needed for that last step. `python3 qa/smoke.py` exercises a loopback port. `make demo` builds the scripted example and sample PDFs under `dist/demo/` without opening a personal course.
