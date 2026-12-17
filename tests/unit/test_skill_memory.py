"""End-to-end tests for broad skills, note editing and the previous course format."""
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import folio
from folio.agents import tutor
from folio.memory import skills as skill_memory
from tests.fixtures.study import change, reply, turn


class Skills(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, FOLIO_COURSES=directory.name)
        env.start()
        self.addCleanup(env.stop)
        self.root = folio.new_course("sample",source="least-squares")
        (self.root / "skill-map.json").write_text(json.dumps({"Geometry": ["normal","fitted"]}))
        (self.root / "memory/shared/prior.json").write_text(json.dumps(dict(focus="fitted", resume="Try rank one.",
            scores=dict(normal=dict(level=5,evidence="Independently computed a derivative."),
                        fitted=dict(level=2,evidence="Followed a projection proof.")))))
        self.folder = self.root / "memory/tutor/skills"
        self.folder.mkdir()
        (self.folder / "initial.json").write_text(json.dumps({
            "normal":dict(level=3,evidence="Explained two examples with hints.")}))
        (self.folder / "normal.md").write_text("A reminder about $x^2$.")
        (self.folder / "predict.md").write_text("An unrelated topic about extrapolation.")
        self.s = folio.Session(folio.Course("sample"),interval=0)

    def send(self, *calls):
        with patch.object(self.s.tutor,"ask",side_effect=turn(self.s,"Let's look at that.",*calls)):
            self.s.converse("My argument.")

    def edit(self, key, text, rev=None):
        self.s.run(dict(action="skill-note",skill=key,notes=text,version=self.s.generation,
                        revision=rev or self.s.c.snapshot()["stats"][key]["revision"]))

    def test_only_active_page_is_supplied_and_others_retrievable(self):
        self.s.tutor.thread = "one"
        opening = tutor.context(self.s,True,False,"")
        self.assertEqual(opening["focus"],"normal")
        self.assertEqual(len(opening["areas"]),3)
        self.assertNotIn("extrapolation",json.dumps(opening))
        self.assertIn("reminder",opening["current_skill"]["notes"])
        self.assertEqual(opening["current_skill"]["judgment"]["level"],3)
        self.assertNotIn("supported",str(opening))
        self.assertIn("extrapolation",self.s.tools.call("inspect_learning", {"skill":"predict"})["notes"])
        self.assertEqual(tutor.context(self.s,False,False,"Go on."),{"learner":"Go on."})
        self.assertIn("<msup>",self.s.view()["state"]["stats"]["normal"]["notes_html"])

    def test_notes_and_assessment_are_independent(self):
        self.send(("update_skill",dict(skill="normal",notes="Found the right angle.")))
        c = folio.Course("sample")
        self.assertEqual(c.snapshot()["mastery"]["points"],3)
        self.assertEqual(c.events[0]["revised_notes"],["normal"])
        self.assertFalse(c.events[0]["ratings"])
        self.send(("update_skill",dict(skill="normal",points=4,evidence="Proved existence in an unfamiliar example.")))
        c = folio.Course("sample")
        page = c.snapshot()["stats"]["normal"]
        self.assertEqual(page["level"],4)
        self.assertEqual(page["notes"],"Found the right angle.")
        self.assertEqual(page["judgment"]["ref"],c.events[-1]["ref"])
        self.assertEqual(len(page["diagnostic"]),2)
        self.assertEqual(c.snapshot()["mastery"]["points"],4)
        self.assertFalse(c.events[0]["changes"])

    def test_old_ids_restore_work_and_never_set_a_group_level(self):
        old = dict(reply(skill="fitted"),next_focus="fitted",date="2026-01-01",ratings={"normal":5,"fitted":1})
        log = self.root / "memory/shared/history.jsonl"
        log.write_text(json.dumps(old))
        c = folio.Course("sample")
        self.assertEqual(c.snapshot()["pick"],"normal")
        self.assertEqual(c.snapshot()["mastery"]["points"],3)
        self.assertEqual(c.snapshot()["stats"]["normal"]["checks"][0]["source_id"],"fitted")
        self.assertEqual(log.read_text(),json.dumps(old))
        c.record(reply(outcome="discussion",goal_updates=[
            change("revise",label="Use geometry",chapter="projection"),change("score",points=5)]))
        c = folio.Course("sample")
        self.assertEqual(c.snapshot()["mastery"]["points"],5)
        self.assertEqual(c.aliases["fitted"],"normal")
        self.assertEqual(c.skills["normal"]["label"],"Use geometry")
        with self.assertRaises(ValueError):
            c.record(reply(goal_updates=[change("add","fitted",label="Clash",chapter="practice")]))

    def test_page_corrections_preserve_scores_and_survive_restart(self):
        old = self.s.c.snapshot()["stats"]["normal"]["revision"]
        self.edit("normal","I found the proof. <script>alert(1)</script>")
        self.assertNotIn("<script>",self.s.view()["state"]["stats"]["normal"]["notes_html"])
        self.assertFalse(self.s.c.events)
        with self.assertRaisesRegex(ValueError,"changed"):
            self.edit("normal","Stale note.",old)
        again = folio.Session(folio.Course("sample"))
        self.assertIn("I found",tutor.context(again,True,False,"")["current_skill"]["notes"])
        self.assertEqual(again.c.snapshot()["mastery"]["points"],3)

    def test_failed_turn_cannot_overwrite_a_note(self):
        def fail(payload):
            self.s.tools.call("update_skill",dict(skill="normal",notes="New",points=4,evidence="An argument."))
            raise ValueError("Interrupted")
        with patch.object(self.s.tutor,"ask",side_effect=fail), self.assertRaises(ValueError):
            self.s.converse("Attempt")
        self.assertIn("reminder",self.s.c.notebook.note("normal"))
        self.assertEqual(self.s.c.snapshot()["mastery"]["points"],3)
        self.assertFalse(self.s.c.events)

    def test_stale_note_aborts_the_whole_batch(self):
        def conflict(payload):
            self.s.tools.call("update_skill",dict(skill="normal",notes="New",points=4,evidence="An argument."))
            self.s.tools.call("update_skill",dict(skill="kernel",notes="New kernel"))
            (self.folder / "normal.md").write_text("More recent learner correction")
            return "Reply"
        with patch.object(self.s.tutor,"ask",side_effect=conflict), self.assertRaisesRegex(ValueError,"changed"):
            self.s.converse("Attempt")
        self.assertEqual(self.s.c.notebook.note("normal"),"More recent learner correction")
        self.assertFalse((self.folder / "kernel.md").exists())
        self.assertFalse(self.s.c.events)

    def test_reflection_cannot_supersede_a_skill_correction(self):
        release = threading.Event()
        def reflect(*args):
            release.wait(4)
            return dict(learner="Outdated",plan="Outdated")
        with patch("folio.agents.reflection.consolidate",side_effect=reflect):
            self.s.memory.reflect("auto","high")
            self.edit("normal","Correction")
            release.set()
            self.s.memory.worker.join(5)
        self.assertFalse(self.s.memory.status()["learner"])
        self.assertEqual(self.s.c.notebook.note("normal"),"Correction")

    def test_tool_requires_read_before_replacing_another_page(self):
        tool = self.s.tools
        tool.start("study","normal")
        with self.assertRaisesRegex(ValueError,"inspect_learning"):
            tool.call("update_skill",dict(skill="predict",notes="New thought."))
        tool.call("inspect_learning",dict(skill="predict"))
        tool.call("update_skill",dict(skill="predict",notes="New thought."))
        self.assertEqual(tool.pages["predict"][0],"New thought.")
        self.assertEqual(len(tool.pages),1)
        self.assertEqual(self.s.c.notebook.note("predict"),"An unrelated topic about extrapolation.")

    def test_rollback_on_log_error(self):
        pages = {"normal": ("Updated",skill_memory.revision(self.s.c.notebook.note("normal")))}
        self.s.c.log = self.root # an invalid append target
        with self.assertRaises(OSError):
            self.s.c.record(reply(),pages=pages)
        self.assertIn("reminder",self.s.c.notebook.note("normal"))

    def test_note_boundaries(self):
        with self.assertRaises(ValueError):
            self.edit("normal","x"*3001)
        with self.assertRaises(ValueError):
            self.s.c.notebook.note("../predict")
        (self.folder / "kernel.md").symlink_to(self.folder / "normal.md")
        self.assertRaises(ValueError,self.s.c.notebook.note,"kernel")
