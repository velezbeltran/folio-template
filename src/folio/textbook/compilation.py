"""Native LaTeX manuscripts, legacy import and validated local PDF builds."""
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from folio.config import ASSETS

ID = r"[a-z][a-z0-9-]*"
HEADING = re.compile(r"^\\(chapter|section|subsection|subsubsection)\{([^{}\n]+)\}\s*\\label\{("+ID+r")\}", re.M)
LABEL = re.compile(r"\\label\{("+ID+r")\}")
COMMANDS = set("""put line circle vector qbezier makebox
chapter section subsection subsubsection label ref eqref hyperref pageref
textbf textit emph textsf texttt textsc textnormal textrm footnote ldots dots cdots vdots ddots
item tightlist par smallskip medskip noindent text quote qedhere tag nonumber notag
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi
pi varpi rho varrho sigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi
Sigma Upsilon Phi Psi Omega ell hbar imath jmath partial nabla infty emptyset varnothing
mathbb mathcal mathfrak mathrm mathbf mathsf mathit mathtt operatorname boldsymbol pmb
left right big Big bigg Bigg bigl bigr Bigl Bigr langle rangle lvert rvert lVert rVert
lceil rceil lfloor rfloor vert Vert mid nmid overline underline hat widehat tilde widetilde
bar vec dot ddot check acute grave breve overbrace underbrace sqrt frac dfrac tfrac binom
sum prod int iint iiint oint limits nolimits substack displaystyle textstyle overset underset
log ln exp sin cos tan arcsin arccos arctan sinh cosh tanh lim liminf limsup max min inf sup
arg det dim ker gcd Pr hom deg mod pmod bmod perp top bot forall exists nexists neg not
land lor wedge vee subset subseteq supset supseteq subsetneq in notin ni cap cup bigcup bigcap
setminus times otimes oplus circ cdot div pm mp ast bullet star sim simeq equiv approx asymp
cong propto neq ne leq le geq ge ll gg prec succ to mapsto rightarrow leftarrow longrightarrow
Rightarrow Leftarrow leftrightarrow Leftrightarrow Longleftrightarrow Longrightarrow implies
iff downarrow uparrow quad qquad enspace mathrel mathbin boxed cancel angle triangle parallel
textbackslash textasciitilde textasciicircum textendash textemdash""".split())
ENVIRONMENTS = set("""picture center theorem lemma proposition corollary definition example exercise proof remark
itemize enumerate description quote equation equation* align align* aligned gather gather* cases
matrix pmatrix bmatrix vmatrix Vmatrix smallmatrix split""".split())


def validate_tex(text):
    """Reject unrestricted TeX before compiling any suggested revision."""
    if "^^" in text or "\x00" in text or re.search(r"(?<!\\)%", text):
        raise ValueError("Use plain LaTeX fragments without comments or escape sequences.")
    for token in re.finditer(r"\\([a-zA-Z]+|.)", text, re.S):
        cmd = token[1]
        if cmd in ("begin", "end"):
            name = re.match(r"\{([a-zA-Z*]+)\}", text[token.end():])
            if name and name[1] in ENVIRONMENTS:
                continue
        elif cmd in COMMANDS or (len(cmd) == 1 and cmd in r"()[]{}|,;:! $%&#_\/-"):
            continue
        raise ValueError(f"Unsupported LaTeX command or environment near \\{cmd}.")


def index(sources):
    if not sources:
        raise ValueError("A book needs at least one LaTeX chapter.")
    labels, links, titles = set(), set(), {}
    for key, text in sources.items():
        validate_tex(text)
        headings = HEADING.findall(text)
        ids = LABEL.findall(text)
        if (not headings or headings[0][0] != "chapter" or headings[0][2] != key or
                sum(h[0] == "chapter" for h in headings) != 1 or
                len(re.findall(r"\\(?:chapter|(?:sub){0,2}section)\b", text)) != len(headings)):
            raise ValueError(f"Use one chapter and labeled headings in {key}.")
        if len(ids) != len(set(ids)) or labels.intersection(ids):
            raise ValueError("Repeated LaTeX label.")
        labels.update(ids)
        titles[key] = headings[0][1]
        links.update(re.findall(r"\\(?:eqref|ref|pageref)\{([^}]+)\}", text))
        links.update(re.findall(r"\\hyperref\[([^]]+)\]", text))
    if links - labels:
        raise ValueError(f"Unresolved references {sorted(links-labels)}")
    return titles


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def convert(markdown):
    latex = subprocess.run(
        ["pandoc", "--sandbox", "-f", "markdown-raw_tex-raw_html-raw_attribute",
         "-t", "latex", "--wrap=none"], input=markdown, encoding="utf-8",
        timeout=15, check=True, capture_output=True).stdout
    # Pandoc 3.1 wraps a labelled heading in a redundant hypertarget.
    # Only unwrap the exact generated form. Normal LaTeX validation still applies.
    return re.sub(r"^\\hypertarget\{(" + ID + r")\}\{%\s*"
                  r"(\\(?:sub){0,2}section\{[^{}\n]+\}\s*\\label\{\1\})\}$",
                  r"\2", latex, flags=re.M)


def chapter_source(text):
    """Promote older section-based manuscripts in memory. Preserve labels and originals."""
    first = HEADING.search(text)
    if not first or first[1] != "section":
        return text
    levels = {"section": "chapter", "subsection": "section", "subsubsection": "subsection"}
    return re.sub(r"^\\((?:sub){0,2}section)(?=\{)", lambda m: "\\" + levels[m[1]], text, flags=re.M)


def load(folder, migrate=False):
    """Import earlier Markdown projects without replacing a source or touching the log."""
    book = folder / "book"
    if book.is_symlink():
        raise ValueError("Use a regular book folder.")
    legacy = not (folder / "conventions.tex").exists()
    def get(path):
        if path.is_symlink():
            raise ValueError("Keep all book sources in the course folder.")
        return path.read_text(encoding="utf-8")
    missing = {}
    if legacy:
        notes = convert(re.sub(r"^# .*\n", "", get(folder / "conventions.md"), count=1))
    else:
        notes = get(folder / "conventions.tex")
    validate_tex(notes)
    paths, sources = {}, {}
    files = set(book.glob("*.tex"))
    if legacy:
        files.update(p.with_suffix(".tex") for p in book.glob("*.md"))
    for path in sorted(files):
        if path.exists():
            content = chapter_source(get(path))
        else:
            content = missing[path] = chapter_source(convert(get(path.with_suffix(".md"))))
        match = HEADING.search(content)
        if not match or match[3] in paths:
            raise ValueError(f"Missing or repeated chapter ID in {path.name}")
        paths[match[3]], sources[match[3]] = path, content
    index(sources)
    if legacy and migrate:
        for path, content in missing.items():
            atomic(path, content)
        atomic(folder / "conventions.tex", notes)
    return notes, paths, sources


def engine():
    for directory in dict.fromkeys(os.get_exec_path()):
        binary = shutil.which("pdflatex", path=directory)
        lookup = shutil.which("kpsewhich", path=directory)
        if not binary or (lookup and subprocess.run(
                [lookup, "ec-lmr12.tfm"], capture_output=True).returncode):
            continue
        return str(Path(binary).absolute())
    raise ValueError("Install pdfLaTeX with Latin Modern and the recommended and extra TeX packages.")


def digest(meta, notes, sources):
    raw = json.dumps([meta["title"], meta["goal"], notes, list(sources.items())], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def literal(text):
    extra = {"\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}"}
    return "".join(extra.get(c, "\\"+c if c in "&%$#_{}" else c) for c in text)



def pdf_words(pdf):
    """Poppler's word coordinates in PDF points, excluding the running page number."""
    raw = subprocess.run(["pdftotext", "-bbox", "-raw", "-", "-"], input=pdf,
                         capture_output=True, check=True, timeout=20).stdout
    # Some TeX symbol fonts yield legacy control codes. Keep them distinct in
    # the comparison without feeding XML 1.0 forbidden characters to the parser.
    raw = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", lambda m: chr(0xe000+m[0][0]).encode(), raw)
    pages = ET.fromstring(raw).findall(".//{*}page")
    words = []
    for n, page in enumerate(pages, 1):
        height = float(page.get("height"))
        for word in page.iterfind(".//{*}word"):
            x, y, right, bottom = (float(word.get(k)) for k in ("xMin","yMin","xMax","yMax"))
            if y > height - 70 or not word.text:
                continue
            words.append((word.text, n, x, height-bottom, right, height-y))
    return words


def changed_boxes(before, after):
    """Map added or replaced words to physical pages, ignoring simple page reflow."""
    old = [row[0] for row in pdf_words(before)]
    rows = pdf_words(after)
    new = [row[0] for row in rows]
    boxes = {}
    for tag, _, _, i, j in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag not in ("insert", "replace"):
            continue
        for _, page, x, y, r, top in rows[i:j]:
            lines = boxes.setdefault(page, [])
            if lines and abs(lines[-1][1]-y) < 1.5 and -1 <= x-lines[-1][2] < 6:
                lines[-1][2] = max(r, lines[-1][2])
                lines[-1][3] = max(top, lines[-1][3])
            else:
                lines.append([x, y, r, top])
    return boxes


def highlight_layer(boxes):
    # Only numerical geometry enters the trusted template. Leave chapter sources,
    # line breaking, links, theorem numbers and the PDF text layer untouched.
    lines = [r"\AddToHook{shipout/background}{%"]
    for page, rects in boxes.items():
        lines.append(r"\ifnum\ReadonlyShipoutCounter=" + str(page) + r"\relax%")
        lines.append(r"\pdfliteral page{q 1 0.93 0.38 rg")
        for x, y, right, top in rects:
            lines.append(f"{x-1:.2f} {y-1:.2f} {right-x+2:.2f} {top-y+2:.2f} re f")
        lines.append(r"Q}\fi%")
    return "\n".join(lines) + "\n}\n"


class Comparison(dict):
    """A complete older edition, including its original order and any removed chapters."""


def review_pdf(name, meta, notes, sources, clean, baseline):
    """Return the review copy and its changed page numbers. Always keep a clean fallback."""
    if not baseline or not shutil.which("pdftotext"):
        return clean, []
    try:
        old = baseline if isinstance(baseline, Comparison) else {**sources, **baseline}
        before = compile_pdf(name, meta, notes, old)
        boxes = changed_boxes(before, clean)
        if boxes:
            return compile_pdf(name, meta, notes, sources, highlights=boxes), sorted(boxes)
    except (ValueError, OSError, subprocess.SubprocessError, ET.ParseError):
        # The approved chapters may reference a label that was subsequently moved.
        # The complete source comparison remains available in the app.
        pass
    return clean, []


def compile_pdf(name, meta, notes, sources, *, highlights=None):
    index(sources)
    validate_tex(notes)
    binary = engine()
    env = dict(os.environ, PATH=str(Path(binary).parent)+os.pathsep+os.environ.get("PATH", ""),
               openin_any="p", openout_any="p")
    with tempfile.TemporaryDirectory() as tmp:
        wd = Path(tmp)
        layout = ASSETS / "templates" / "latex"
        shutil.copyfile(layout / "book.tex", wd / "book.tex")
        body = (r"\newcommand{\booktitle}{" + literal(meta["title"]) + "}\n" +
                r"\newcommand{\bookgoal}{" + literal(meta["goal"]) + "}\n" +
                r"\newcommand{\conventions}{" + notes + "}\n")
        if highlights:
            body += highlight_layer(highlights)
        (wd / "content.tex").write_text(body, encoding="utf-8")
        (wd / "chapters.tex").write_text("\n\n".join(sources.values()), encoding="utf-8")
        for _ in range(3):
            run = subprocess.run([binary, "-no-shell-escape", "-halt-on-error",
                                  "-interaction=nonstopmode", "book.tex"], cwd=wd, env=env,
                                 timeout=35, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 encoding="utf-8", errors="replace")
            if run.returncode:
                error = next((line for line in run.stdout.splitlines() if line.startswith("! ")), "")
                line = next((line for line in run.stdout.splitlines() if re.match(r"l\.\d+",line)), "")
                raise ValueError("LaTeX could not compile the book. " + error[:180] + " " + line[:180])
        errors = [s for s in run.stdout.splitlines() if re.search(
            r"undefined references|multiply defined|Overfull \\[hv]box|Missing character:", s)]
        if errors:
            raise ValueError("LaTeX layout or reference error. " + " ".join(errors)[:400])
        return (wd / "book.pdf").read_bytes()


def export(folder, target):
    if target.resolve().is_relative_to((ASSETS / "docs").resolve()) or target.suffix.lower() != ".pdf":
        raise ValueError("Choose a local PDF path outside docs/.")
    notes, _, sources = load(folder)
    meta = json.loads((folder / "course.json").read_text(encoding="utf-8"))
    atomic(target, compile_pdf(folder.name, meta, notes, sources))
    return target
