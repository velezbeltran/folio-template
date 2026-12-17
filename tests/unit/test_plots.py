import os
import tempfile
import unittest
from unittest.mock import patch

import folio
from folio import rendering
from folio.tools import plots


def chart(**changes):
    original = dict(title="Two scales", x_range=[-1,1], y_range=[-.2,1.2],
                    series=[dict(label="$f$",expression="max(0,1-4*abs(x))")])
    return {**original, **changes}


class Figures(unittest.TestCase):
    def test_expressions(self):
        self.assertEqual(plots.expression("max(0, 1-4*abs(x))")(.125), .5)
        self.assertAlmostEqual(plots.expression("sin(pi*x)^2 + sqrt(4)")(.5), 3)
        for bad in ("x.imag", "open('file')", "f(x=3)", "[x]", "x; y", "1+"*50+"1", "2j"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plots.expression(bad)

    def test_invalid_bounds_and_data(self):
        for spec in (chart(x_range=[1,1]), chart(x_range=[0,1,2]), chart(y_range=[0,True]),
                     chart(x_range=[0,float("inf")]), chart(series=[]),
                     chart(series=[dict(label="dot", mode="dots", points=[[1]])]),
                     chart(series=[dict(label="a", expression="x", points=[[0,1]])]),
                     chart(series=[dict(label="b", expression="sqrt(-5)")])):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                plots.figure(spec)

    def test_arrows_and_markers_escape_html(self):
        out=plots.figure(chart(title='"><script>alert(1)</script>',series=[
            dict(label="<iframe>", mode="dots",points=[[0,0]]),
            dict(label="velocity",mode="arrow",points=[[0,0],[.5,.5]])]))
        self.assertIn('<circle',out)
        self.assertIn('class="tip"',out)
        self.assertNotIn('<script',out)
        self.assertNotIn('<iframe',out)

    def test_pole_breaks_path(self):
        for expr in ("1/x","1/(x-.001)"):
            svg=plots.figure(chart(series=[dict(expression=expr,label="pole")]))
            curve=svg.split('class="series s0">')[1].split("</g>")[0]
            self.assertEqual(curve.count("M"),2)

    def test_tool_and_transcript_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,FOLIO_COURSES=tmp):
            folio.new_course("trial",source="least-squares")
            s=folio.Session(folio.Course("trial"),interval=0)
            def reply(payload):
                marker=s.tools.call("plot",chart())["marker"]
                return "Before.\n\n"+marker+"\n\nAfter."
            with patch.object(s.tutor,"ask",side_effect=reply):
                s.converse("Draw it.")
            html=s.chat[-1][1]
            self.assertNotIn("[[plot:",html)
            self.assertLess(html.index("Before."),html.index("<figure"))
            self.assertLess(html.index("</figure>"),html.index("After."))
            later=folio.Session(folio.Course("trial"),interval=0)
            row=later.run(dict(version=later.generation,action="transcript",id=s.memory.session))["rows"][0]
            self.assertEqual(row["tutor"],html)
            self.assertEqual(later.c.snapshot()["mastery"]["points"],0)
            with patch.object(s.tutor,"ask",return_value="No figure."):
                s.converse("Continue.")
            self.assertNotIn("<figure",s.chat[-1][1])

    def test_unplaced_chart_and_bad_archive(self):
        result=plots.insert("<p>Hello</p>",[chart(),{}])
        self.assertEqual(result.count("<figure"),1)
        self.assertIn("Plot unavailable",result)

    def test_original_tex_available_for_katex(self):
        tex=r"\|\tilde f-f\|_1\leq 10^{-6}."
        self.assertIn(tex,rendering.render("$$"+tex+"$$"))
        css, js = rendering.math_assets()
        self.assertNotIn('url(fonts/',css)
        self.assertIn("data:font/woff2",css)
        self.assertNotIn("</script",js.lower())
