"""Small, declarative 2D figures. Never execute tutor-provided code or markup."""
import ast
import html
import math
import operator

from folio.agents.codex import schema, validate_args

PAIR = dict(type="array", items={"type": "number"}, minItems=2, maxItems=2)
SERIES = schema(dict(label="string", expression="string",
                     points=dict(type="array", items=PAIR, maxItems=250),
                     mode=["line", "dots", "arrow"]))
SERIES["required"] = ["label"]
FIELDS = dict(title="string", x_range=PAIR, y_range=PAIR,
              series=dict(type="array", items=SERIES, minItems=1, maxItems=6))

FUNCTIONS = {name:getattr(math, name) for name in
             "sin cos tan asin acos atan exp log log10 sqrt sinh cosh tanh".split()}
FUNCTIONS.update(abs=abs, min=min, max=max)
OPERATORS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
             ast.Div:operator.truediv, ast.Pow:math.pow}


def expression(text):
    """Build a scalar function from a bounded tree of real arithmetic."""
    if not 0 < len(text) <= 200:
        raise ValueError("Use a short expression in x.")
    try:
        tree = ast.parse(text.strip().replace("^", "**"), mode="eval").body
    except (SyntaxError, ValueError) as exc:
        raise ValueError("Use an expression such as exp(-x^2) with explicit multiplication.") from exc
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError("Simplify the expression.")

    def build(n):
        if isinstance(n, ast.Constant) and type(n.value) in (float, int):
            value = float(n.value)
            if math.isfinite(value):
                return lambda x: value
        if isinstance(n, ast.Name):
            if n.id == "x":
                return lambda x: x
            if n.id in ("pi", "e"):
                return lambda x: math.pi if n.id == "pi" else math.e
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            f = build(n.operand)
            return f if isinstance(n.op, ast.UAdd) else lambda x: -f(x)
        if isinstance(n, ast.BinOp) and type(n.op) in OPERATORS:
            f, g, op = build(n.left), build(n.right), OPERATORS[type(n.op)]
            return lambda x: op(f(x), g(x))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            fn = FUNCTIONS.get(n.func.id)
            if fn in (min, max) and len(n.args) == 2:
                f, g = map(build, n.args)
                return lambda x: fn(f(x), g(x))
            if fn and fn not in (min, max) and len(n.args) == 1:
                f = build(n.args[0])
                return lambda x: fn(f(x))
        raise ValueError("Use x, pi, e, arithmetic and supported real functions only.")
    return build(tree)


def ticks(lo, hi):
    target = (hi-lo)/5
    unit = 10**math.floor(math.log10(target))
    step = next(f*unit for f in (1, 2, 2.5, 5, 10) if f*unit >= target)
    for i in range(math.ceil(lo/step-1e-10), math.floor(hi/step+1e-10)+1):
        yield i*step


def figure(spec):
    validate_args(schema(FIELDS), spec)
    lines = spec["series"]
    title = spec["title"].strip()
    if not 0 < len(title) <= 150:
        raise ValueError("Supply a descriptive plot title of up to 150 characters.")
    (a, b), (c, d) = spec["x_range"], spec["y_range"]
    for lo, hi in ((a,b), (c,d)):
        if not 1e-10 <= hi-lo <= 1e12 or max(abs(lo), abs(hi)) > (hi-lo)*1e5:
            raise ValueError("Use increasing, distinct axis bounds. Rescale extreme ranges.")
    width, height = 530, 264
    def X(x):
        return (x-a)/(b-a)*width
    def Y(y):
        return (d-y)/(d-c)*height

    title = html.escape(title)
    out = ['<figure class="plot"><figcaption class="plot-label">'+title+'</figcaption>',
           '<svg viewBox="0 0 630 318" role="img" aria-label="'+title+'">',
           '<g transform="translate(72 18)">']
    for vertical, lo, hi, scale in ((True,a,b,X), (False,c,d,Y)):
        for tick in ticks(lo,hi):
            pos = scale(tick)
            path = f'M{pos:.2f} 0v{height}' if vertical else f'M0 {pos:.2f}h{width}'
            x,y,align = (pos,height+23,"middle") if vertical else (-10,pos+4,"end")
            kind = "grid" if tick else "axis"
            label = f"{tick:.6g}".replace("-", "−")
            out.append(f'<path class="{kind}" d="{path}"/><text x="{x:.2f}" y="{y:.2f}" text-anchor="{align}">{label}</text>')
    out.append(f'<svg width="{width}" height="{height}" overflow="hidden">')
    legend = []
    for index, item in enumerate(lines):
        label = item["label"].strip()
        mode = item.get("mode","line")
        if not 0 < len(label) <= 95 or ("expression" in item) == ("points" in item):
            raise ValueError("Each series needs a short label and either expression or points.")
        if "expression" in item:
            if mode != "line":
                raise ValueError("Use explicit coordinate pairs for arrows or dots.")
            fn = expression(item["expression"])
            points = []
            for i in range(601):
                x = a + (b-a)*i/600
                try:
                    y = fn(x)
                    points.append((x,y) if math.isfinite(y) else None)
                except (ValueError, ArithmeticError):
                    points.append(None)
        else:
            points = item["points"]
            if (mode == "arrow" and len(points) != 2) or len(points) < (1 if mode == "dots" else 2):
                raise ValueError("Use two points per arrow, at least two per line, and at least one per dot series.")
        out.append(f'<g class="series s{index}">')
        legend.append(f'<span class="s{index}"><i></i><span class="plot-label">{html.escape(label)}</span></span>')
        previous = None
        path = []
        for pair in points:
            if pair is None:
                previous = None
                continue
            x,y = X(pair[0]),Y(pair[1])
            if not (abs(x)<1e8 and abs(y)<1e8):
                previous = None
                continue
            if mode == "dots":
                out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4"/>')
                continue
            # Break across poles, while allowing a steep continuous line to cross the view.
            if previous and "expression" in item and min(y,previous[1]) < 0 and max(y,previous[1]) > height:
                try:
                    mid = Y(fn((pair[0]+previous[2])/2))
                    if not min(previous[1],y) <= mid <= max(previous[1],y):
                        previous = None
                except (ValueError, ArithmeticError):
                    previous = None
            if previous and mode == "arrow":
                angle = math.degrees(math.atan2(y-previous[1], x-previous[0]))
                out.append(f'<path class="tip" transform="translate({x:.2f} {y:.2f}) rotate({angle:.2f})" d="M0 0L-12 -5L-12 5Z"/>')
            path.append(("L" if previous else "M")+f"{x:.2f} {y:.2f}")
            previous = (x,y,pair[0])
        if mode != "dots":
            if not any(p.startswith("L") for p in path):
                raise ValueError("No valid curve in this domain. Check the expression and bounds.")
            out.append('<path d="'+"".join(path)+'"/>')
        out.append('</g>')
    out.extend(['</svg></g></svg><div class="plot-key">', *legend, '</div></figure>'])
    return "".join(out)


def insert(rendered, specs):
    for number, spec in enumerate(specs, 1):
        try:
            chart = figure(spec)
        except (ValueError, TypeError, KeyError, ArithmeticError):
            chart = '<p>Plot unavailable.</p>'
        marker = f'<p>[[plot:{number}]]</p>'
        rendered = rendered.replace(marker, chart, 1) if marker in rendered else rendered + chart
    return rendered
