"""Safe Markdown, math assets, the browser shell and the PDF reader."""
import base64
import functools
import html
import json
import os
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

from ._util import encode, read
from .config import ASSETS
from .textbook.compilation import ID as ANCHOR

FRONTEND = ASSETS / "frontend"

class Fragment(HTMLParser):
    """Allow ordinary book markup, internal links and presentation MathML."""
    tags = set(("p h1 h2 h3 h4 h5 h6 hr strong em s del ins sup sub code pre ul ol li "
                "blockquote br a span div table thead tbody tr td th caption dl dt dd "
                "math semantics annotation mrow mi mn mo mtext mspace ms mfrac msqrt "
                "mroot mstyle merror mpadded mphantom mfenced menclose msub msup msubsup "
                "munder mover munderover mmultiscripts mprescripts none mtable mtr mtd").split())
    math_attrs = set(("display mathvariant stretchy movablelimits accent accentunder "
                      "fence separator width height depth lspace rspace form columnalign "
                      "rowalign columnspacing rowspacing linethickness encoding").split())

    def __init__(self):
        super().__init__()
        self.out = []
        self.display_math = False

    def handle_starttag(self, tag, attrs):
        if tag not in self.tags:
            return
        keep = []
        for name,value in attrs:
            value = value or ""
            if ((tag=="a" and name=="href" and re.fullmatch("#"+ANCHOR,value)) or
                (tag.startswith("h") and name=="id" and re.fullmatch(ANCHOR,value)) or
                ((tag.startswith("m") or tag=="annotation") and name in self.math_attrs) or
                (name=="class" and value in ("math inline","math display"))):
                keep.append(f' {name}="{html.escape(value)}"')
        if tag == "math" and ("display", "block") in attrs:
            self.display_math = True
            self.out.append('<span class="equation">')
        self.out.append(f"<{tag}{''.join(keep)}>")

    def handle_endtag(self, tag):
        if tag in self.tags and tag not in {"br","hr"}:
            self.out.append(f"</{tag}>")
            if tag == "math" and self.display_math:
                self.out.append("</span>")
                self.display_math = False

    def handle_data(self, text):
        self.out.append(html.escape(text,quote=False))


@functools.lru_cache(1)
def math_option():
    flags = subprocess.run(["pandoc","--help"],capture_output=True,encoding="utf-8",check=True).stdout
    return "--math-method=mathml" if "--math-method" in flags else "--mathml"


@functools.lru_cache(256)
def render(markdown):
    fmt = ("markdown+tex_math_single_backslash-raw_html-raw_tex-raw_attribute-bracketed_spans-native_divs-"
           "native_spans-link_attributes-fenced_divs-auto_identifiers-implicit_figures")
    p = subprocess.run(["pandoc", "--sandbox", "-f", fmt, "-t", "html5", math_option(),
                        "--wrap=none"], input=markdown, text=True, encoding="utf-8",
                       capture_output=True, timeout=15, check=True)
    fragment = Fragment()
    fragment.feed(p.stdout)
    fragment.close()
    return "".join(fragment.out)


@functools.lru_cache(1)
def math_font():
    """Embed the local TeX font even when the browser cannot see TeX Live."""
    for directory in dict.fromkeys(os.get_exec_path()):
        lookup = shutil.which("kpsewhich", path=directory)
        if not lookup:
            continue
        try:
            out = subprocess.run([lookup, "latinmodern-math.otf"], capture_output=True, text=True,
                                 timeout=5, check=True)
            font = Path(out.stdout.strip()).read_bytes()
            if font.startswith(b"OTTO"):
                return "url(data:font/otf;base64," + base64.b64encode(font).decode("ascii") + ")"
        except (OSError, subprocess.SubprocessError):
            continue
    return 'local("Latin Modern Math")'


@functools.lru_cache(1)
def math_assets():
    """Keep the standalone demo and study page offline, under the same CSP."""
    base = FRONTEND / "vendor" / "katex"
    def inline(match):
        font = base / "fonts" / match[1]
        return "src:url(data:font/woff2;base64," + base64.b64encode(font.read_bytes()).decode() + ') format("woff2")'
    css = re.sub(r"src:url\(fonts/([a-zA-Z0-9_-]+\.woff2)\)[^}]+", inline, read(base/"katex.min.css"))
    return css, read(base/"katex.min.js")


def page(data):
    # Escape the JSON script delimiter even in literal learner input.
    payload = encode(data).replace("<","\\u003c").replace(">","\\u003e")
    katex_css, katex_js = math_assets()
    css = katex_css + "\n" + read(FRONTEND/"style.css").replace("/*FONT*/", math_font())
    script = katex_js + ";\n" + read(FRONTEND/"math.js") + "\n" + read(FRONTEND/"app.js")
    return read(FRONTEND/"index.html").replace("/*CSS*/", css).replace("/*APP*/", script).replace("/*DATA*/", payload)


def reader_html(pdf, token, changed=()):
    # Use the actual typeset pages even when embedded PDF viewers are unavailable.
    text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf,
                          stdout=subprocess.PIPE, timeout=15, check=True).stdout.decode()
    pages = text.removesuffix("\f").split("\f")
    options, images = [], []
    for i, page_text in enumerate(pages, 1):
        text = page_text.strip()
        match = re.match(r"Chapter (\d+)\s*\n\s*([^\n]+(?:\n[^\n]+)*)", text)
        label = f"Page {i}"
        if match:
            label += " · " + " ".join(match[2].split())[:100]
        elif text.startswith(("Contents\n", "Preface\n")):
            label += " · " + text.splitlines()[0]
        if i in changed:
            label += " · Changes"
        start = i == changed[0] if changed else match and match[1] == "1"
        selected = " selected" if start else ""
        options.append(f"<option{selected}>{html.escape(label)}</option>")
        # Reserve the A4 page height before the browser starts lazy loading.
        images.append(f'<img width="1273" height="1800" loading="lazy" src="page-{i}.png" '
                      f'alt="{html.escape(label)}" aria-describedby="text-{i}">'
                      f'<span hidden id="text-{i}">{html.escape(text)}</span>')
    return (read(FRONTEND / "reader.html").replace("NONCE", token)
            .replace("/*CHANGED*/[]", json.dumps(changed))
            .replace("<!--OPTIONS-->", "".join(options)).replace("<!--PAGES-->", "".join(images)))
