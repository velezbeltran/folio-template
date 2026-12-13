import datetime as dt
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import folio as f
import mastery
import textbook as book

DAY = dt.date(2026, 10, 1)


def reply(task="Example", **changes):
    result = dict(skill="normal", focus="normal", outcome="independent", task=task,
                  reply="Would you like an example?", evidence="Justified by orthogonality.",
                  insight="Explain orthogonality.", resume="Try varying a coordinate.",
                  level=4, recall=False, edge=False, teach=False, review=False, phase="practice")
    return {**result, **changes}


def event(task, day=0, **kwargs):
    return dict(reply(task, **kwargs), date=(DAY + dt.timedelta(days=day)).isoformat())


class Compatibility(unittest.TestCase):
    def test_auto_model(self):
        from codex_session import select_model
        default = dict(model="gpt-6.2-sol", isDefault=True,
                       supportedReasoningEfforts=[{"reasoningEffort": "high"}])
        astra = dict(default, model="gpt-6.3-astra", isDefault=False)
        self.assertEqual(select_model([default], "high"), default["model"])
        self.assertEqual(select_model([default, astra], "high"), astra["model"])
        self.assertEqual(select_model([default, dict(astra, hidden=True)], "high"), default["model"])
        with self.assertRaises(ValueError):
            select_model([default], "xhigh")

    def test_promote_old_headings_once(self):
        old = "\\section{One}\\label{one}\n\\subsection{Two}\\label{two}\n"
        text = book.chapter_source(old)
        self.assertEqual(text, "\\chapter{One}\\label{one}\n\\section{Two}\\label{two}\n")
        self.assertEqual(book.chapter_source(text), text)
        self.assertEqual(book.index({"one": text}), {"one": "One"})


class Scores(unittest.TestCase):
    def result(self, *events):
        return mastery.progress("normal", events, DAY)

    def test_requires_distinct_tasks_and_recall(self):
        first = event("Fit a line", recall=True)
        self.assertEqual(self.result(first, event(" fit A LINE? "))["level"], 0)
        self.assertEqual(self.result(event("A"), event("B"))["level"], 0)
        self.assertEqual(self.result(first, event("B", outcome="assisted"))["level"], 3)
        self.assertEqual(self.result(first, event("B"))["level"], 4)
        self.assertEqual(self.result(first, event("B", level=5, teach=True))["level"], 4)
        self.assertEqual(self.result(first, event("B", teach=True, edge=True))["level"], 5)

    def test_spaced_review_and_repair(self):
        cases = [event("A", recall=True), event("B")]
        for i, gap in [(0, 1), (1, 7), (8, 30), (38, 90)]:
            if i:
                cases.append(event(str(i), i))
            self.assertEqual(self.result(*cases)["due"], (DAY + dt.timedelta(days=i+gap)).isoformat())
        score = self.result(*cases, event("C", 128, outcome="missed"))
        self.assertEqual((score["level"], score["best"], score["demonstrations"]), (3, 4, 0))

    def test_mixed_assessment(self):
        skills = {"normal": dict(needs=[]), "fit": dict(needs=["normal"])}
        events = [event(t, skill=k, recall=True) for k in skills for t in "AB"]
        def stage():
            return mastery.overview(skills, events, DAY, 4)["mastery"]["stage"]
        self.assertEqual(stage(), "final")
        events.extend(event("Fresh", skill=k, phase="final") for k in skills)
        self.assertEqual(stage(), "integration")
        events.append(event("Mixed", phase="integration"))
        self.assertEqual(stage(), "complete")
        events.append(event("Repair", review=True, outcome="missed"))
        self.assertEqual(stage(), "practice")


class CourseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(f.ROOT / "templates", self.root / "templates")
        p = patch.object(f, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        self.folder = f.new_course("calc", source="least-squares")
        self.c = f.Course("calc")

    def test_new_course(self):
        f.new_course("math", title="Theory & practice")
        self.assertEqual(f.Course("math").snapshot()["pick"], "explain")
        with self.assertRaises(ValueError):
            f.new_course("math")
        with self.assertRaises(ValueError):
            f.new_course("../course")
        self.c.meta["skills"][0]["needs"] = ["kernel"]
        with self.assertRaisesRegex(ValueError, "Cyclic"):
            f.validate(self.c.meta, self.c.titles)

    def test_opening_redirect_restart(self):
        s = f.Session(self.c, interval=0)
        def run(action, **options):
            return s.run(dict(action=action, version=s.generation, **options))
        with patch.object(s.tutor, "ask", side_effect=[
                reply(outcome="discussion"), reply(focus="kernel", recall=True),
                reply(outcome="discussion", focus="fitted"), reply(outcome="discussion")]) as ask:
            run("start")
            run("start")
            self.assertEqual((len(self.c.events), ask.call_count), (0, 1))
            data = run("turn", text="My solution. Can we talk about coefficients?")
            self.assertEqual(data["focus"], "kernel")
            self.assertFalse(data["state"]["stats"]["kernel"]["checks"])
            self.assertEqual(len(data["state"]["stats"]["normal"]["checks"]), 1)
            run("focus", skill="fitted")
            run("reset")
            run("start")
            self.assertEqual(len(s.chat), 1)
            self.assertEqual(len(f.Course("calc").events), 2)
            self.assertNotIn("reply", self.c.events[0])
            self.assertEqual(ask.call_args.args[0]["last_handoff"], self.c.events[-1]["resume"])
        with self.assertRaises(ValueError):
            s.run(dict(action="turn", version="stale"))

    def test_cannot_grade_speech_or_skip_to_final(self):
        self.c.record(reply(phase="final"))
        self.assertEqual(self.c.events[-1]["phase"], "practice")
        self.c.skills["normal"]["modality"] = "speech"
        self.c.record(reply("Second", recall=True))
        self.assertEqual(self.c.events[-1]["outcome"], "discussion")
        self.assertEqual(self.c.snapshot()["mastery"]["points"], 0)

    def test_editor_interval_and_undo_after_restart(self):
        s = f.Session(self.c)
        old = self.c.sources["projection"]
        revised = old + "\nA clarifying example.\n"
        with patch("editor.draft", return_value=dict(latex=revised, summary="Added example.")) as edit, \
                patch("textbook.compile_pdf", return_value=b"%PDF"):
            for i in range(4):
                self.c.record(reply(str(i), recall=True))
                s.editor.schedule("normal")
                if i < 3:
                    edit.assert_not_called()
            s.editor.worker.join(5)
            self.assertEqual(self.c.sources["projection"], revised)
            edit.assert_called_once()
            again = f.Session(f.Course("calc"))
            again.editor.decide("undo", again.editor.status()["revision"])
            self.assertEqual(again.c.sources["projection"], old)
            self.assertEqual(again.c.snapshot()["mastery"]["points"], 4)
            self.assertEqual(len(again.c.events), 4)

    def test_editor_conflict_and_compile_failure(self):
        s = f.Session(self.c)
        old = self.c.sources["projection"]
        with patch("editor.draft", return_value=dict(latex=old+"More.", summary="Change.")):
            with patch("textbook.compile_pdf", side_effect=ValueError("bad equation")):
                s.editor.schedule("normal", manual=True)
                s.editor.worker.join(5)
                self.assertIn("bad equation", s.editor.message)
                self.assertIsNone(s.editor.pending)
            with patch("textbook.compile_pdf", return_value=b"%PDF"):
                s.editor.schedule("normal", manual=True)
                s.editor.worker.join(5)
                path = self.c.paths["projection"]
                path.write_text(old+"External.")
                with self.assertRaisesRegex(ValueError, "changed on disk"):
                    s.editor.decide("accept", s.editor.status()["revision"])
                self.assertEqual(path.read_text(), old+"External.")

    def test_diagnostic_is_context_only(self):
        prior = dict(focus="kernel", resume="Discuss two predictors.",
                     scores={"normal": dict(level=4, evidence="Previously solved.")})
        (self.folder/"prior.json").write_text(f.encode(prior))
        course = f.Course("calc")
        self.assertEqual(course.snapshot()["pick"], "kernel")
        self.assertEqual(course.snapshot()["mastery"]["points"], 0)
        self.assertEqual(course.brief("kernel")["prior"], prior)
        course.record(reply(focus="fitted", outcome="discussion"))
        again = f.Session(f.Course("calc"))
        self.assertEqual(again.focus, "fitted")
        self.assertEqual(again.c.snapshot()["resume"], "Try varying a coordinate.")

    def test_legacy_import(self):
        path = self.root / "legacy"
        (path / "book").mkdir(parents=True)
        (path / "conventions.md").write_text("# Symbols\n\nUse $x$.\n")
        md = path / "book" / "01-one.md"
        md.write_text("# First {#one}\n\nAn example.\n")
        before = md.read_bytes()
        book.load(path, migrate=True)
        self.assertTrue(md.with_suffix(".tex").exists())
        self.assertEqual(md.read_bytes(), before)
        self.assertIn("one", book.load(path)[2])

    def test_reject_bad_sources_and_public_export(self):
        for text in (r"\input{secret}", r"\write18{cmd}", r"\begin{document}", "^^61"):
            with self.assertRaises(ValueError):
                book.validate_tex(text)
        with self.assertRaises(ValueError):
            book.index(dict(one=r"\chapter{One}\label{one}\ref{missing}"))
        with self.assertRaises(ValueError):
            book.export(self.folder, book.ROOT / "docs" / "book.pdf")
        self.assertNotIn("<script>", f.render("<script>alert(1)</script> $x^2$"))


if __name__ == "__main__":
    unittest.main()
