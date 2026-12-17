"""Folio, a single-learner local tutor and textbook editor."""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

from .agents.codex import EFFORT, MODEL
from .agents.tutor import context
from .config import ASSETS, DEFAULT_REVIEW_SESSIONS
from .course import Course, course_path, new_course
from .rendering import page, render
from .server import serve
from .session import Session
from .textbook import compilation as book


def demo():
    # The offline walkthrough must never load a learner's working copy or history.
    c = Course("least-squares", template=True)
    c.load_history(ASSETS / "examples" / "least-squares.jsonl")
    day = dt.date(2026, 11, 1)
    initial = c.snapshot(day)
    hello = render("Last time, one fitted vector seemed to imply one set of coefficients. "
                   "We could test that idea with two predictors that point in the same direction. "
                   "Would you like to try an example, or talk through the intuition first?")
    choices = {}
    for key, text, reply in [
        ("example", "Let's try an example.", r"Take $x\ne0$ and $X=[x,2x]$. If the fitted vector is $2x$, which pairs of coefficients produce it?"),
        ("intuition", "I'd like to start with the geometry.", r"Imagine walking along the same line in steps of length one or two. A destination fixes how far you travel. Does it tell you how many steps of each length you took?")]:
        choices[key] = [["You", render(text)], ["Tutor", render(reply)]]
    return dict(mode="demo", state=initial, focus="kernel", messages=[["Tutor", hello]],
                choices=choices, book=dict(interval=DEFAULT_REVIEW_SESSIONS, busy=False, revision="sample", message=""))


def main():
    parser = argparse.ArgumentParser(prog="folio", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Build the offline walkthrough under dist/demo/")
    new = commands.add_parser("new", help="Create a personal course with an empty history")
    new.add_argument("course")
    new.add_argument("--from", dest="source", help="Copy a subject from templates/")
    new.add_argument("--title")
    new.add_argument("--goal")
    for action, help_text in [
        ("study", "Start the local Codex tutor"),
        ("book", "Compile the LaTeX textbook to PDF"),
        ("check", "Check the course, prerequisites, links and equations"),
        ("brief", "Print the context for the next lesson"),
    ]:
        cmd = commands.add_parser(action, help=help_text)
        cmd.add_argument("course", nargs="?", default="least-squares")
        if action == "book":
            cmd.add_argument("--output", type=Path, help="Destination PDF")
        if action == "study":
            cmd.add_argument("--open", action="store_true", help="Open the local study page in the browser")
            cmd.add_argument("--model", default=MODEL)
            cmd.add_argument("--effort", default=EFFORT, choices=["low", "medium", "high", "xhigh"])
            cadence = cmd.add_mutually_exclusive_group()
            cadence.add_argument("--edit-every", type=int, help="Initial exchange interval, 0 for manual only")
            cadence.add_argument("--review-sessions", type=int, help="Initial session interval, default 10")
            review = cmd.add_mutually_exclusive_group()
            review.add_argument("--review-book", action="store_true", help="Invite an editorial review on launch")
            review.add_argument("--resume-review", action="store_true",
                                help="Open the initial saved recommendation if present, without starting a review")
        else:
            cmd.add_argument("--template", action="store_true", help="Use the published template")
    args = parser.parse_args()
    try:
        if args.command == "new":
            print(new_course(args.course, source=args.source, title=args.title, goal=args.goal))
            print(f"Start with folio study {args.course}")
            return
        if args.command in ("demo", "study") and not shutil.which("pandoc"):
            parser.error("Install Pandoc 3 to render Folio courses.")
        if args.command == "demo":
            path = Path.cwd() / "dist" / "demo" / "index.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            book.export(course_path("least-squares", template=True), path.parent / "least-squares.pdf")
            path.write_text(page(demo()), encoding="utf-8")
            print(path)
            return
        local = course_path(args.course)
        if args.command == "study":
            if not shutil.which(os.environ.get("FOLIO_CODEX") or "codex"):
                parser.error("Install and sign into Codex CLI before starting a live session.")
            if not local.exists() and course_path(args.course, template=True).is_dir():
                print("Created a personal copy in", new_course(args.course, source=args.course))
            serve(Course(args.course, migrate=True), model=args.model,
                  effort=args.effort, interval=args.edit_every, sessions=args.review_sessions,
                  review_book=args.review_book, resume_review=args.resume_review, open_browser=args.open)
            return
        template = args.template or not local.exists()
        course = Course(args.course, template=template)
        state = course.snapshot()
        if args.command == "brief":
            session = Session(course)
            print(json.dumps(context(session, True, False, ""), ensure_ascii=False, indent=2))
        elif args.command == "book":
            target = Path.cwd() / "dist" / (args.course + ".pdf") if template else course.root / "book.pdf"
            print(book.export(course.root, args.output or target))
        else:
            book.compile_pdf(course.root.name, course.meta, course.notation, course.sources)
            print("Checked", course.root, "·", len(course.titles), "chapters and", len(course.events), "records.")
            print("Suggested focus:", course.skills[state["pick"]]["label"])
            print(state["why"], state["resume"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
