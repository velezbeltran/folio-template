"""The editor can inspect a course and work on a private copy of a manuscript."""
import re
import shutil
import subprocess

from folio import config
from folio._util import require
from folio.agents.codex import validate_args
from folio.textbook import compilation as book
from folio.textbook.editions import NOTES
from folio.tools.tutor import tool

TOOLS = [
    tool("read_chapter", "Read the full current draft chapter by ID. Optionally read just one labeled section.",
         chapter="string", section="string", optional=("section",)),
    tool("search_book", "Find a literal phrase or LaTeX fragment in all draft chapters.", query="string"),
    tool("search_exchanges", "Find saved exchanges by phrase or specify ref to read a full exchange with plot data.",
         query="string", ref="string", optional=("query", "ref")),
    tool("read_reference", "Read up to two pages of a listed local reference PDF. Pages start at 1.",
         name="string", page="integer"),
    tool("edit_passage", "Replace one exact, unique substring of a chapter. Use an empty replacement to cut a passage.",
         chapter="string", old="string", replacement="string"),
    tool("move_section", "Move an entire labeled section, including subsections, before another section in a "
         "destination chapter or to its end. Supply the section label and the destination chapter ID.",
         section="string", destination="string", before="string", optional=("before",)),
    tool("write_chapter", "Replace a chapter after reading it in full, or add a new chapter with an unused ID. "
         "For a new chapter, optionally place it after an existing ID. Supply complete LaTeX.",
         chapter="string", latex="string", after="string", optional=("after",)),
    tool("order_chapters", "Supply the complete new order of existing chapter IDs. Only a manual draft may "
         "omit a chapter after merging its essential content. Keep every chapter used by a skill.",
         order=dict(type="array", items=dict(type="string"), minItems=1)),
    tool("save_editorial_note", "Revise one private planning page. Supply its entire new Markdown. "
         "Keep durable decisions, open connections and deferred ideas concise. Never copy transcripts.",
         name=list(NOTES), markdown="string"),
    tool("check_book", "Validate cross-references, compile the staged book and optionally inspect a typeset page. "
         "Returns layout errors for repair. Nothing is published.", page="integer", optional=("page",)),
]


def outline(text):
    return [dict(id=key, title=title, level=level) for level,title,key in book.HEADING.findall(text)]


def section_span(text, label):
    sections = list(book.HEADING.finditer(text))
    for i, row in enumerate(sections):
        if row[3] == label:
            rank = {"chapter":0,"section":1,"subsection":2,"subsubsection":3}
            end = next((s.start() for s in sections[i+1:] if rank[s[1]] <= rank[row[1]]),len(text))
            return row.start(), end, row[1]
    raise ValueError("Read the chapter index and choose a listed section.")


def figures(plots):
    """Send the shape and labels up front. The original coordinates remain retrievable."""
    out = []
    for plot in plots or ():
        item = dict(plot, series=[])
        for line in plot.get("series",[]):
            points = line.get("points",[])
            if len(points) > 10:
                line = dict(line, points=[points[i*(len(points)-1)//8] for i in range(9)],
                            sampled_from=len(points))
            item["series"].append(line)
        out.append(item)
    return out


def validate(sources, skills, original, manual):
    used = {s["chapter"] for s in skills.values()}
    used.update(row["chapter"] for s in skills.values() for row in s.get("sources",[]) if row.get("chapter"))
    missing = (used & set(original)) - sources.keys()
    require(not missing, f"Restore the chapters used by skills: {sorted(missing)}.")
    if not manual:
        require(original.keys() <= sources.keys(), "Removing a chapter requires a manual draft.")
    return book.index(sources)


class Workshop:
    def __init__(self, course, sources, memo, memory, manual, checkpoint):
        self.course, self.memory = course, memory
        self.meta, self.skills = course.meta.copy(), course.skills.copy()
        self.original = sources.copy()
        self.sources, self.memo = sources.copy(), memo.copy()
        self.manual = manual
        self.checkpoint = checkpoint
        self.read = set()
        self.pdf = self.compiled = None
        self.actions = []
        self.references = config.references()

    def reference_names(self):
        if self.references.is_symlink() or not self.references.is_dir():
            return []
        return sorted(p.name for p in self.references.glob("*.pdf") if not p.is_symlink() and p.is_file())

    def reference(self, name, page):
        require(name in self.reference_names() and page > 0, "Use a listed PDF and positive page number.")
        require(shutil.which("pdftotext"), "Install Poppler to read local reference PDFs.")
        try:
            result = subprocess.run(["pdftotext","-f",str(page),"-l",str(page+1),"-layout",
                                     str(self.references/name),"-"],check=True,capture_output=True,timeout=15)
        except subprocess.SubprocessError:
            raise ValueError("Could not read these pages. Check the page number.") from None
        text = result.stdout.decode(errors="replace").strip()
        if len(text) < 100 and shutil.which("pdftoppm") and shutil.which("tesseract"):
            # Scanned textbooks have no text layer. Pipe a single page through local OCR.
            try:
                image = subprocess.run(["pdftoppm","-singlefile","-scale-to","1800","-f",str(page),
                                       "-l",str(page),str(self.references/name)],
                                       check=True, capture_output=True,timeout=20).stdout
                extracted = subprocess.run(["tesseract","stdin","stdout","-l","eng"],input=image,
                                           check=True,capture_output=True,timeout=25).stdout.decode(errors="replace")
                return dict(page=page, text=extracted[:6000], warning="Scanned page. OCR may misread formulas.")
            except subprocess.SubprocessError:
                raise ValueError("Could not read this scanned page.") from None
        return dict(text=text[:9500] or "No text layer. Install pdftoppm and Tesseract for scanned pages.")

    def compile(self):
        validate(self.sources, self.skills, self.original, self.manual)
        if self.compiled != list(self.sources.items()):
            c = self.course
            self.pdf = book.compile_pdf(c.root.name, self.meta, c.notation, self.sources)
            self.compiled = list(self.sources.items())
        return self.pdf

    def call(self, name, args):
        spec = next((t for t in TOOLS if t["name"] == name), None)
        require(spec, "Use a listed book tool.")
        validate_args(spec["inputSchema"], args)
        self.actions.append(name)
        key = args.get("chapter")
        if key is not None:
            require(re.fullmatch(book.ID,key) and len(key) <= 100, "Use a short lowercase chapter ID.")
            if name != "write_chapter":
                require(key in self.sources, "Choose an existing chapter ID.")
        if name == "read_chapter":
            text = self.sources[key]
            if args.get("section"):
                a,b,_ = section_span(text, args["section"])
                text = text[a:b]
            else:
                self.read.add(key)
            return dict(chapter=key, latex=text)
        if name == "search_book":
            query = args["query"].strip().casefold()
            require(query, "Supply a search phrase.")
            matches = []
            for k,text in self.sources.items():
                for i,line in enumerate(text.splitlines(),1):
                    pos = line.casefold().find(query)
                    if pos >= 0:
                        matches.append(dict(chapter=k,line=i,text=line[max(0,pos-140):pos+400]))
            return dict(matches=matches[:30], total=len(matches))
        if name == "search_exchanges":
            require(self.memory, "History is unavailable.")
            ref = args.get("ref","")
            hits = self.memory.search(args.get("query",""),12,ref)
            if ref and hits:
                row = next(r for r in self.memory.rows(hits[0]["id"]) if r["ref"] == ref)
                return {k:row[k] for k in ("ref","learner","tutor","plots","kind") if k in row}
            return dict(matches=hits)
        if name == "read_reference":
            return self.reference(**args)
        if name == "check_book":
            pdf = self.compile()
            reply = dict(compiled=True, chapters=list(self.sources))
            if shutil.which("pdftotext"):
                try:
                    text = subprocess.run(["pdftotext","-layout","-","-"],input=pdf,
                                          capture_output=True, check=True, timeout=20).stdout.decode()
                except subprocess.SubprocessError:
                    return dict(compiled=True, warning="Unable to extract the typeset text.")
                pages = text.removesuffix("\f").split("\f")
                reply["pages"] = len(pages)
                if "page" in args:
                    require(0 < args["page"] <= len(pages), "Page outside this PDF.")
                    reply["text"] = pages[args["page"]-1]
            return reply
        if name == "save_editorial_note":
            value = args["markdown"].strip()
            require(len(value) <= 8000, "Condense this planning page to 8,000 characters.")
            self.memo[args["name"]] = value + "\n" if value else ""
        elif name == "edit_passage":
            old = args["old"]
            require(old.strip() and self.sources[key].count(old) == 1,
                    "Select one exact, unique passage. Read the staged chapter for its current text.")
            self.sources[key] = self.sources[key].replace(old, args["replacement"],1)
        elif name == "write_chapter":
            require(key not in self.sources or key in self.read,
                    "Read the complete chapter before replacing it. For a small change use edit_passage.")
            text = args["latex"].strip()+"\n"
            require(text.strip(), "Provide complete chapter text.")
            if key not in self.sources and args.get("after"):
                order = list(self.sources)
                require(args["after"] in order, "Choose a valid preceding chapter.")
                order.insert(order.index(args["after"])+1,key)
                self.sources = {k:text if k==key else self.sources[k] for k in order}
            else:
                self.sources[key] = text
            self.read.add(key)
        elif name == "move_section":
            src = [k for k,v in self.sources.items() if args["section"] in book.LABEL.findall(v)]
            dest = args["destination"]
            require(len(src)==1 and dest in self.sources, "Choose a unique section and a destination chapter.")
            copy = self.sources.copy()
            origin = src[0]
            a,b,level = section_span(copy[origin],args["section"])
            require(level == "section", "Choose a section label.")
            fragment = copy[origin][a:b]
            copy[origin] = copy[origin][:a]+copy[origin][b:]
            pos = len(copy[dest])
            if args.get("before"):
                pos,_,level = section_span(copy[dest],args["before"])
                require(level == "section", "Choose a section in the destination.")
            copy[dest] = copy[dest][:pos].rstrip()+"\n\n"+fragment.rstrip()+"\n\n"+copy[dest][pos:]
            self.sources = copy
        elif name == "order_chapters":
            keys = args["order"]
            require(len(set(keys))==len(keys) and set(keys)<=self.sources.keys(), "Check chapter IDs.")
            omitted = self.sources.keys()-set(keys)
            require(not omitted or (self.manual and omitted <= self.read),
                    "Read any chapter you plan to merge in full first. Merges require manual review.")
            self.sources = {k:self.sources[k] for k in keys}
        self.checkpoint(self)
        return dict(staged=True, order=list(self.sources))
