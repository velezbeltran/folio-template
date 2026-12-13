import datetime as dt
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import folio as f


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name in ("templates", "tour"):
            shutil.copytree(f.ROOT / name, root / name)
        for name in ("ui.html", "style.css"):
            shutil.copyfile(f.ROOT / name, root / name)
        replacement = patch.object(f, "ROOT", root)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.tmp = root
        for name in ("least-squares", "spanish"):
            dest = f.new_course(name, source=name)
            shutil.copyfile(root / "tour" / f"{name}.jsonl", dest / "history.jsonl")
        self.c = f.Course("least-squares")

    def test_new_course(self):
        dest = f.new_course("maps", title="Maps", goal="Read contours.")
        self.assertEqual(f.read(dest / "history.jsonl"), "")
        c = f.Course("maps")
        self.assertEqual(c.snapshot()["pick"], "explain")
        self.assertEqual(c.meta["goal"], "Read contours.")
        with self.assertRaises(ValueError):
            f.new_course("maps")
        with self.assertRaises(ValueError):
            f.new_course("../overwrite")
        with self.assertRaises(ValueError):
            f.new_course("empty", source="no-such-subject")
        self.assertFalse((self.tmp / "courses" / "empty").exists())

    def test_public_demo_ignores_all_local_courses(self):
        original = f.page(f.demo())
        self.c.log.write_text("PRIVATE RECORD", encoding="utf-8")
        self.c.paths["coefficients"].write_text("PRIVATE CHAPTER", encoding="utf-8")
        fixture = self.tmp / "templates" / "least-squares"
        (fixture / "history.jsonl").write_text("PRIVATE LOG", encoding="utf-8")
        self.assertEqual(f.page(f.demo()), original)
        copy = f.new_course("my-math", source="least-squares")
        self.assertEqual(f.read(copy / "history.jsonl"), "")
        self.assertEqual(f.Course("my-math").events, [])
        with self.assertRaises(ValueError):
            f.Course("least-squares", template=True).record("normal", {})

    def test_reading_edition_is_private_by_default(self):
        secret = "THIS_STRING_IS_PRIVATE"
        c = self.c
        c.record("normal", dict(outcome="discussion", task="", evidence="", insight=secret, resume=secret))
        with patch("sys.argv", ["folio.py", "book", "least-squares"]):
            f.main()
        book = f.read(self.tmp / "dist" / "least-squares.html")
        self.assertNotIn(secret, book)
        self.assertNotIn(c.events[0]["evidence"], book)
        self.assertIn("The closest fitted vector", book)

    def test_reject_and_review_after_external_edit(self):
        c = self.c
        session = f.Session(c)
        def run(action):
            return session.run(dict(version=session.generation, action=action, skill="kernel"))
        original = c.sources["coefficients"]
        edit = dict(markdown=original+"\nAn example.\n", summary="Add an example.")
        history = f.read(c.log)
        with patch.object(f, "codex", return_value=edit):
            run("propose")
            run("discard")
            self.assertIsNone(session.pending)
            with self.assertRaises(ValueError):
                run("accept")
            run("propose")
        c.paths["projection"].write_text("Edited separately.", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "course changed"):
            run("accept")
        self.assertEqual(f.read(c.paths["coefficients"]), original)
        self.assertEqual(f.read(c.log), history)

    def test_speech_cannot_be_graded_from_text(self):
        c = f.Course("spanish")
        session = f.Session(c)
        result = dict(reply="Test", outcome="independent", task="Say a sentence",
                      evidence="Written answer", resume="Use audio.", insight="")
        data = dict(version=session.generation, action="turn", skill="speak", text="Una frase.")
        with patch.object(f, "codex", return_value=result):
            session.run(data)
        self.assertEqual(c.events[-1]["outcome"], "discussion")
        self.assertEqual(c.snapshot()["stats"]["speak"]["status"], "Unassessed")
        with self.assertRaisesRegex(ValueError, "state changed"):
            session.run(data)

    def test_cold_start(self):
        s = self.c.snapshot(dt.date(2026,12,13))
        self.assertEqual(s["pick"],"kernel")
        self.assertTrue(s["stats"]["normal"]["review"])
        self.assertEqual(s["stats"]["normal"]["status"],"Recalled later")
        self.assertEqual(s["stats"]["predict"]["status"],"Unassessed")
        spanish = f.Course("spanish").snapshot()
        self.assertEqual(spanish["stats"]["speak"]["status"],"Unassessed")
        self.assertEqual(spanish["pick"],"write")

    def test_same_day_and_recovery(self):
        checks = self.c.events[:2]
        checks[1]["date"] = checks[0]["date"]
        def get():
            return f.progress("normal",checks,dt.date(2027,1,2))
        self.assertEqual(get()["status"],"Independent")
        checks[1]["date"] = "2026-08-12"
        self.assertEqual(get()["status"],"Recalled later")
        checks.append(dict(checks[-1],date="2026-08-29",outcome="missed"))
        self.assertEqual(get()["status"],"Revisit")
        self.assertEqual(get()["best"],2)

    def test_validation(self):
        c = self.c
        with self.assertRaises(ValueError):
            c.revision("practice",c.sources["practice"]+"\n[bad](#missing)","")
        with self.assertRaises(ValueError):
            c.revision("practice",c.sources["practice"]+"\n## More {#projection}\n","")
        c.meta["skills"][0]["needs"]=["predict"]
        with self.assertRaises(ValueError):
            f.validate(c.meta,c.titles)

    def test_turn_reopen_and_revision(self):
        c = self.c
        session = f.Session(c)
        def run(action):
            return session.run(dict(version=session.generation,action=action,skill="kernel",text="Test response"))
        result = dict(reply="Try $x^2$.",outcome="assisted",task="Case 2",evidence="Used a hint.",
                      resume="Return to prediction.",insight="Clarify this example.")
        with patch.object(f,"codex",return_value=result):
            run("turn")
        fresh = f.Course("least-squares")
        self.assertEqual(fresh.events[-1]["resume"],"Return to prediction.")
        self.assertNotIn("Test response",f.read(c.log))
        key = "coefficients"
        initial = c.sources[key]
        proposed = initial+"\nOne additional sentence.\n"
        with patch.object(f,"codex",return_value=dict(markdown=proposed,summary="Add a line.")):
            run("propose")
            self.assertEqual(f.read(c.paths[key]),initial)
            run("accept")
            self.assertEqual(f.read(c.paths[key]),proposed)
            run("propose")
        c.paths[key].write_text(initial,encoding="utf-8")
        with self.assertRaises(ValueError):
            c.replace(key,proposed)
        self.assertEqual(f.read(c.paths[key]),initial)

    def test_no_raw_html_and_equations(self):
        src = '<script>danger()</script>\n\n# Title {#test onclick="bad"}\n\n[bad](javascript:alert)\n\n$x^2$'
        result = f.render(src)
        for string in ("<script","onclick","javascript:"):
            self.assertNotIn(string,result)
        self.assertIn("<msup>",result)

    def test_long_history(self):
        c = self.c
        c.events *= 2000
        self.assertLessEqual(len(c.brief("kernel")["evidence"]),8)
        self.assertEqual(c.snapshot()["pick"],"kernel")


if __name__ == "__main__":
    unittest.main()
