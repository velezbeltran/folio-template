"""Build a book with Python 3, Pandoc and pdfLaTeX. Run from the Folio root:
python3 print/build.py least-squares [output.pdf]
"""
import argparse
import json
import os
import sys
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def latex(text):
    return subprocess.run(
        ["pandoc", "-f", "markdown-raw_tex-raw_html", "-t", "latex"],
        input=text, capture_output=True, check=True, encoding="utf-8",
    ).stdout.strip()


def find_latex():
    """Prefer the first complete TeX installation when PATH contains several."""
    for directory in dict.fromkeys(os.get_exec_path()):
        engine = shutil.which("pdflatex", path=directory)
        if not engine:
            continue
        lookup = shutil.which("kpsewhich", path=directory)
        if lookup and subprocess.run([lookup, "ec-lmr12.tfm"], capture_output=True).returncode:
            continue
        return str(Path(engine).absolute())
    sys.exit("Install pdfLaTeX with Latin Modern fonts, or use python3 folio.py book instead.")


def build(course, dest):
    engine = find_latex()
    env = dict(os.environ, PATH=str(Path(engine).parent) + os.pathsep + os.environ.get("PATH", ""))
    metadata = json.loads((course / "course.json").read_text(encoding="utf-8"))
    chapters = sorted((course / "book").glob("*.md"))
    if not chapters:
        raise SystemExit("No Markdown chapters in " + str(course / "book"))
    conventions = (course / "conventions.md").read_text(encoding="utf-8")
    conventions = re.sub(r"^# .*\n", "", conventions, count=1)
    body = "\n\n".join(p.read_text(encoding="utf-8") for p in chapters)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        shutil.copyfile(HERE / "book.tex", folder / "book.tex")
        cover = HERE / "covers" / (course.name + ".tex")
        if cover.is_file():
            shutil.copyfile(cover, folder / "cover.tex")
        (folder / "content.tex").write_text(
            "\\newcommand{\\booktitle}{" + latex(metadata["title"]) + "}\n"
            "\\newcommand{\\bookgoal}{" + latex(metadata["goal"]) + "}\n"
            "\\newcommand{\\conventions}{" + latex(conventions) + "}\n",
            encoding="utf-8",
        )
        (folder / "chapters.tex").write_text(latex(body), encoding="utf-8")
        for _ in range(3):
            proc = subprocess.run(
                [engine, "-no-shell-escape", "-halt-on-error",
                 "-interaction=nonstopmode", "book.tex"],
                cwd=folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace",
            )
            if proc.returncode:
                raise SystemExit(proc.stdout[-2400:])
        if "undefined references" in proc.stdout:
            raise SystemExit("Check chapter links.\n" + proc.stdout[-2000:])
        for line in proc.stdout.splitlines():
            if line.startswith("Overfull"):
                print(line)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / "book.pdf", dest)
    print(dest.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("course", help="Name of a local course or template")
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--template", action="store_true", help="Use only the public template")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]*", args.course):
        parser.error("Use a lowercase course name with hyphens.")
    root = HERE.parent
    source = root / "courses" / args.course
    if args.template or not source.exists():
        source = root / "templates" / args.course
    target = args.output or root / "dist" / (args.course + ".pdf")
    if not (source / "course.json").is_file():
        parser.error(f"Unknown course: {args.course}")
    if not args.template and target.resolve().is_relative_to(root / "docs"):
        parser.error("Only public templates may be exported to docs/. Use --template.")
    build(source, target)
