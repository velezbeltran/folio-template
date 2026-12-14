# Folio

Folio is a single-learner study app. Your signed-in Codex CLI runs a conversation and a separate textbook editor. Study follows the [tutor guide](TUTOR.md). A new learner starts with a short diagnostic. A returning learner gets a suggestion based on the latest handoff and tutor notes. You can redirect the conversation, ask for a proof or choose any skill from Progress. Book opens a PDF typeset from the local LaTeX manuscript.

GitHub Pages serves only **Coming soon** from `docs/`. The public repository contains the reusable app and fictional examples. Keep personal courses outside this repository or in its ignored `courses/` directory. Never put a course, PDF or walkthrough in `docs/`.

## Study with the book

Select **Read alongside** to keep the PDF beside the conversation. On narrow screens the book sits above chat. The reader keeps its page while you type and send answers. With Poppler installed (pdftotext and pdftoppm), Folio renders pages locally with a chapter and page menu and zoom controls. Use **Open PDF** to search, select text or follow links. Without Poppler, Folio uses the browser’s PDF viewer. Use **Book** for a larger view and the LaTeX diff.

Ask for a chapter change in chat or choose **Edit book** below the message box to pick a chapter and send a precise instruction. Folio keeps your unfinished answer while you compose an edit. Requests create a draft for one chapter at a time. Select **Review draft**, compare it with the current PDF and accept or discard the change. An edit request earns no points.

Click the model name below the message box to choose a model, reasoning effort and speed for the session. Choices come from your local Codex catalog. Faster tiers can consume more of your allowance. Speed applies to tutor replies. The editor uses the selected model and effort at its usual speed. A live indicator shows elapsed time and available activity labels. Expand the timing above a reply to see activities and a link to new notes when available. Private reasoning and raw tool outputs stay out of the interface.

## Start locally

Use Python 3.10+, Pandoc 3, a current Codex CLI with `app-server --stdio` and pdfLaTeX. Install the TeX Live lm-math package for Latin Modern Math in chat. Folio embeds latinmodern-math.otf from TeX Live locally using kpsewhich. When unavailable, the browser uses an installed math font. Check `codex login status` and run `codex login` if needed.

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
| `inspect_learning`, `search_history`, `consult_book` | Look up evidence, previous conversations and the actual manuscript. |
| `update_learner_model`, `update_plan` | Leave an observation or a next step, with a link back to the exchange. |
| `record_evidence` | Record the learner's work and assistance. A single solution can provide evidence for several criteria while counting as one exchange. |
| `update_mastery`, `update_goal` | Propose a rating or a change to the curriculum. Folio checks the proposals against the same rules used to calculate Progress. |
| `request_reflection` | Have a separate session review the evidence and reconcile the notes. |
| `request_book_revision` | Flag an improvement for a scheduled review or request a draft for the learner. |

Actions are staged until the turn succeeds. Quoting a tool call in chat has no effect. A conversation without tools still leaves a discussion record and, if enabled, a transcript. When there is no new handoff, the next tutor can see a short excerpt of the last saved exchange. A new project starts with a separate planning tool that previews a map for your approval.

## Tutor memory

Open **Progress → Tutor notes** to read your priorities, recent observations and the tutor's interpretation of your work. Use **Edit notes** to correct it or change your next steps. New observations and the latest next step appear immediately. Reflection consolidates them into durable notes. Editing either document takes precedence over earlier suggestions for that document. The files `LEARNER.md` and `PLAN.md` live inside your private course. Your teaching preferences live separately in `PROJECT_INSTRUCTIONS.md`.

**Reflect on progress** asks a separate Codex thread to review recent observations, relevant excerpts, earlier assessments and the starting diagnostic. It can revise the notes and plan only. By default, it can also run at the tutor's request, after six new study records or when starting a new conversation with at least three new records. A concurrent edit takes precedence over an older reflection. Turn off background reflection in **Edit notes** to run it manually. Reflection uses your Codex allowance.

**Session → Conversations** lets you search or delete saved exchanges. Folio saves completed study turns locally in `conversations/` by default. You can stop saving new transcripts independently under **Edit notes**. Deleting a transcript closes the live chat. It preserves assessments, teaching notes, the manuscript and any source documents. Correct notes separately when necessary.

The tutor receives a compact opening brief and changes as the conversation continues. It can inspect evidence, search earlier exchanges, read a chapter, leave an observation or request a draft. Folio commits observations after a successful reply. Retries share a problem ID. An independent solution can supersede a hinted attempt without counting as a second problem. If a score increase lacks support, Folio keeps the work and explains why the increase was deferred.

## Make your own course

To keep your personal data in a separate folder, set `FOLIO_COURSES` to its absolute path for every command.

```sh
export FOLIO_COURSES="$HOME/folio-study"
python3 folio.py new my-course --title "My subject" --goal "Explain the main idea and apply it to a new problem."
python3 folio.py check my-course
python3 folio.py study my-course --open
```

On first opening a blank course, describe your intended use and refine the proposed map in chat. **Accept map and begin** saves the criteria, prerequisite links and targets, then starts placement. Planning earns no points. Until acceptance the proposal lives in the running session. Templates already have a map.

Each broad skill has one or more observable criteria. Each entry in the `skills` array in `course.json` stores an `area` (the broad skill), a `label` (one criterion), an ID, prerequisites and a chapter label. Entries without an area stand alone. For an existing course you can supply initial groupings in an optional `skill-map.json` such as `{"Interpreting a model": ["normal","fitted"]}`. Existing area fields take precedence. Progress shows each skill with its criteria and evidence. A skill meets its target when every criterion meets its own target. Its displayed level is the lowest score among its assessed criteria. Coverage shows how many criteria have a score. Each scored criterion contributes up to five points. Unassessed criteria stay out of the points total until scored.

Blank courses start with a single chapter. To expand the manuscript, add chapters and assign criteria to them in `course.json`. Define notation in `conventions.tex`. Add numbered LaTeX files under `book/`. Begin each file with `\chapter{Title}\label{chapter-id}` and give each section a stable label. Older section-based chapters are promoted automatically in memory. See the [book guidelines](BOOK_GUIDE.md) for the writing and proof standards. Back up the entire personal directory, including hidden revision files.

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

The diagnostic supplies the starting scores and informs the first suggestion. Each later score replaces the earlier one for that criterion. Original evidence stays available in Progress. A discussion or a new check alone leaves the current score unchanged. Use `python3 folio.py brief my-course` to inspect the current teaching context.

## Project instructions

Open **Study → Session → Project instructions**. During initial setup, **Project instructions** is directly beside the project title. Edit the teaching preferences, then choose **Save instructions**. Save an empty field to clear them. The next tutor message uses the change, including when planning or reviewing skills. Saving does not start a new conversation, score an attempt or run the editor.

Folio keeps these preferences in the private course's PROJECT_INSTRUCTIONS.md and sends them to the tutor through your Codex account. They are separate from the shared [tutor guide](TUTOR.md) and the textbook. Stop the app before editing that file by hand.

## Book updates

After four learner turns with something useful to review, a separate Codex thread reviews the relevant chapter, other chapters, notation, study evidence and the recent exchange. The editor uses [BOOK_GUIDE.md](BOOK_GUIDE.md) and the current learner notes to decide which explanations might help. Personal assessments stay out of the manuscript. The tutor receives the editor’s status or change summary on its next turn. The editor receives up to 12 recent exchanges from the current conversation (40,000 characters total, at most 9,000 per tutor reply), plus up to 32,000 characters of related chapters. New conversation clears this in-memory context. The editor does not automatically load archived chats. It may leave the text unchanged. Automatic revisions must preserve labels and pass a PDF build. Book shows the latest diff and an undo action. A compile checks layout and references. Review mathematical correctness yourself.

Use `--edit-every 8` for a longer interval or `--edit-every 0` for manual updates only. The course setting is `edit_every`. **Request an edit** lets you preview a draft PDF and accept or discard the change. The editor saves revisions in `.folio/`. The working PDF is `book.pdf` inside the course. Run `python3 folio.py book my-course` to rebuild it after a manual change.

## Updating goals

Use **Review skills** on Study or Progress to ask the tutor to review the whole plan. You can also type a specific request in chat, such as “Add a goal about interpreting residuals” or “Raise my target for projections to 5.” The tutor can initiate a change when your work reveals a persistent gap or demonstrates a new level. There is no schedule for goal changes.

The tutor explains its decision in chat. A confirmation under the reply shows each saved change and its reason. Progress updates immediately and retains the last 20 sets of changes under **Recent skill changes**. If the plan still fits, the tutor can leave it unchanged. Ask the tutor to archive or restore a goal to keep its evidence.

The app stores the course objective, active and archived skills, targets and prerequisites in `course.json`. It saves decisions and observed work in `history.jsonl`. A new observation alone cannot change a score. Python checks the tutor's explicit decisions against the evidence rules below. Older records keep the scoring method that applied when they were saved. The book editor has its own schedule. Clicking **Review skills** neither earns credit nor advances that schedule.

## Mastery

Folio adapts the [Socratic Tutor rubric](https://github.com/janestreet/agent_skills/blob/master/socratic-tutor/SKILL.md). Each criterion carries 0–5 points. Levels are unassessed, recognition, following an argument, solving with help, solving independently, and teaching with edge cases.

Increasing a score requires two distinct demonstrations, including unaided recall. Help caps a demonstration at 3. For level 4 the tutor looks for two independent demonstrations showing intuition, reconstruction and transfer to a new case. At level 5 the learner also teaches the idea, connects it to other concepts and justifies what changes when an assumption fails. The tutor judges depth from the reasoning shown. The app checks the minimum evidence for a score change. Discussion earns no points. A missed review can lower the score. The review intervals progress through 1, 7, 30 and 90 days. New plans propose 5 for core ideas and 4 for supporting skills. Existing targets remain in effect until explicitly revised. After all targets are met, a fresh check of each criterion and one integrated problem complete the assessment.

## Development

`make test` runs unit tests, a simulated Codex session through the HTTP handler, PDF checks and a JavaScript interface test. Node is needed for that last step. `python3 qa/smoke.py` exercises a loopback port. `make demo` builds the scripted example and sample PDFs under `dist/demo/` without opening a personal course.
