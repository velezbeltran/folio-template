# Folio

Study one question at a time, revise a textbook as you learn, and resume from evidence of your last attempt. Folio runs locally. Its course files are Markdown and JSON.

[Try the interactive example](https://velezbeltran.github.io/folio-template/) · [Read the math book](docs/least-squares.pdf) · [Read the Spanish book](docs/spanish.pdf)

The example follows a fictional learner through a least-squares problem. Try **Give a full solution** or **Ask for a hint**, review the proposed chapter change, then return six weeks later. **Progress** shows what each choice records. The walkthrough uses scripted replies and resets when you reload. You can also open [docs/index.html](docs/index.html) from a downloaded copy with no installation.

## Start a local session

Use **Use this template** on GitHub to make your own repository, or clone this project to edit it.

```sh
git clone https://github.com/velezbeltran/folio-template.git
cd folio-template
python3 folio.py study
```

You need [Python 3.10 or newer](https://www.python.org/downloads/), [Pandoc 3](https://pandoc.org/installing.html) and a signed-in [Codex CLI](https://developers.openai.com/codex/cli/). Run `codex login` if needed. Folio uses the Python standard library.

Open the private address printed by the command in one browser tab. Choose **Ask the first question**. Write inline math as `$X^\\top X$` and display math between `$$` delimiters. Use **Progress** to change skills. Choose **Propose a chapter edit** to compare both versions and inspect the Markdown diff. Only **Accept edit** writes the chapter. Stop the server with Ctrl+C before editing course files elsewhere.

On first use, `study` copies the [least-squares template](templates/least-squares) to `courses/least-squares/` with an empty history. Later sessions reuse that copy. Run `python3 folio.py study spanish` for the second example.

## Make a subject

```sh
python3 folio.py new probability --title "Probability" --goal "Derive Bayes' rule and use it on new examples."
python3 folio.py check probability
python3 folio.py study probability
```

This creates a small outline, two starter skills, a first chapter and an empty log. Edit the goal and skills before you study. To start from an existing subject instead, run `python3 folio.py new regression --from least-squares`. Existing courses are never replaced.

You can also open the project in Codex and ask it to expand the first module using [AGENTS.md](AGENTS.md). For a later session, try “Resume probability. I have twenty minutes. Explain where we left off and ask one question.”

| File inside a course | What to edit |
| --- | --- |
| `course.json` | Goal, module outline, skills and prerequisites |
| `conventions.md` | Symbols, terminology and language conventions |
| `book/*.md` | Chapters in filename order. Give each heading a stable ID such as `# Projection {#projection}`. Link with `[see the proof](#projection)`. |
| `history.jsonl` | Dated assessments, evidence and a short note for the next session |

## Save and resume

Folio keeps real courses under `courses/` and private exports under `dist/`. Git ignores both. **Back up your course folder separately** if you want to move to another computer. Copy the entire folder, including the log, into the new installation. GitHub receives no automatic updates from the app.

Each turn uses a fresh `codex exec` process and sends selected material to the configured model service. This includes the active chapter, conventions, goal, selected skill, prerequisites, recent evidence and recent turns. Codex account usage and configuration apply. Keep the session URL private. Use one writer at a time. The browser chat and pending edits are temporary. **Start fresh** clears the conversation and preserves recorded evidence.

Discussion carries no grade. Independent answers on separate dates advance the review interval through 1, 7, 30 and 90 days. Help or a miss resets the interval. Time alone makes a review due. Check the model's judgments against the actual work. Review the history if a grade looks wrong, and verify the reasoning in each proposed book change.

## Export a book

```sh
python3 folio.py book probability
python3 print/build.py probability
```

The first command creates `dist/probability.html` with MathML and a **Print / Save PDF** button. The optional second command creates `dist/probability.pdf` with pdfLaTeX, Latin Modern and the recommended and extra TeX Live packages. Build trusted sources only. Both editions omit the study log. Check your prose before sharing.

## Edit the public template

| Change | Source |
| --- | --- |
| Default subject and chapters | [course.json](templates/least-squares/course.json), [conventions.md](templates/least-squares/conventions.md), [book](templates/least-squares/book) |
| Tutor, review schedule and scripted questions | [folio.py](folio.py) |
| Browser layout and typography | [ui.html](ui.html), [style.css](style.css) |
| Fictional evidence and previous chapter | [tour](tour) |
| PDF layout | [print/book.tex](print/book.tex) |

The scripted exercise uses the `kernel` skill and the `coefficients` chapter. Keep those IDs or change the exercise in `demo()` along with the subject. Changes to templates apply to new copies. A personal course keeps your revisions.

```sh
make test
make demo
```

The tests use Python, Pandoc and Node.js. They simulate Codex and exercise the HTTP handler through paired local sockets. Run `python3 qa/smoke.py` for an additional test on a loopback port. The demo build also needs pdfLaTeX. To refresh just the walkthrough, run `python3 folio.py demo`.

Review the source and generated files in `docs/` before committing. GitHub Pages serves that folder from `main`. A copy in another account can enable the same Pages setting and update the project links in this README and `ui.html`. The public example always reads the templates and fictional records, even if you have a personal course with the same name.

The one-question approach draws inspiration from the [Jane Street Socratic Tutor](https://github.com/janestreet/agent_skills/blob/master/socratic-tutor/SKILL.md).
