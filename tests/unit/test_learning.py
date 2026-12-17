"""Integration tests for private study memory with no student files or model calls."""
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import folio
from folio.agents import tutor
from tests.fixtures.study import change, evidence, reply, turn


class Learning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, FOLIO_COURSES=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.folder = folio.new_course("case",source="least-squares")
        self.s = folio.Session(folio.Course("case"),interval=0)
        self.m = self.s.memory
        self.c = self.s.c

    def do(self, action, **params):
        return self.s.run(dict(action=action,version=self.s.generation,**params))

    def test_retries_keep_the_work_without_automatically_scoring(self):
        self.c.record(reply("Find residual", problem="residual", outcome="assisted",level=3))
        self.c.record(reply("Calculate residual", problem="residual",recall=True))
        self.c.record(reply("Fit another vector", problem="projection"))
        stat = self.c.snapshot()["stats"]["normal"]
        self.assertEqual((len(stat["checks"]),stat["level"]),(3,0))

    def test_score_needs_an_explanation_not_a_quota(self):
        self.s.tools.start("study", "normal")
        for args in (dict(points=4),dict(points=2,evidence=" "),dict(points=6,evidence="Too high")):
            with self.assertRaises(ValueError):
                self.s.tools.call("update_skill",dict(skill="normal",**args))
        self.assertFalse(self.s.tools.decisions)
        self.assertFalse(self.c.events)

    def test_review_preserves_positive_evidence(self):
        self.c.record(reply("A",recall=True))
        self.c.record(reply("B",goal_updates=[change("score",points=4)]))
        self.c.record(reply("C",outcome="missed",level=0,review=True))
        stat = self.c.snapshot()["stats"]["normal"]
        self.assertEqual((stat["level"],len(stat["checks"])),(4,3))
        self.c.record(reply("Repair",goal_updates=[change("score",points=3)]))
        self.assertEqual(self.c.snapshot()["stats"]["normal"]["level"],3)

    def test_memory_updates_are_private_and_refresh_on_compaction(self):
        self.s.tutor.thread = "mock"
        initial=tutor.context(self.s,True,False,"")
        self.assertNotIn("skills",initial)
        self.assertNotIn("chapter_text",initial)
        self.assertLess(len(json.dumps(tutor.context(self.s,False,False,"More."))),250)
        self.do("notes",learner="I know $x^2$.",plan="Review.",auto=False,save=True,
                memory_revision=self.m.status()["revision"])
        self.assertIn("<msup>", self.s.memory_view()["learner_html"])
        self.assertIn("learner_notes",tutor.context(self.s,False,False,"Why?"))
        self.s.tutor.compacted=True
        self.assertIn("project_instructions",tutor.context(self.s,False,False,"Again."))
        self.assertFalse(self.c.events)
        self.assertFalse(self.m.status()["auto"])
        with patch("folio.agents.reflection.consolidate") as ask:
            self.m.reflect("auto","high","tutor")
            ask.assert_not_called()

    def test_search_delete_opt_out(self):
        self.m.store("Hello $x^2$","A <script>alert(1)</script>","study","normal")
        hit = self.do("history",query="HELLO")["matches"][0]
        item = self.do("transcript",id=hit["id"])["rows"][0]
        self.assertNotIn("<script>",item["tutor"])
        self.assertIn("<msup>",item["learner"])
        self.assertEqual(self.s.tools.call("search_history",dict(query="",ref=hit["ref"]))["learner"],"Hello $x^2$")
        self.assertRaises(ValueError,self.do,"forget",id=hit["id"])
        self.do("forget",id=hit["id"],confirm=True)
        self.assertEqual(self.m.search(),[])
        self.do("notes",learner="",plan="",auto=False,save=False,memory_revision=self.m.status()["revision"])
        self.m.store("Hello","No storage","study")
        self.assertEqual(self.m.keys(),[])
        self.assertRaises(ValueError,self.do,"transcript",id="../history")

    def test_stale_reflection_never_overwrites_correction(self):
        done=threading.Event()
        def review(*args):
            done.wait(5)
            return dict(learner="Outdated",plan="Old")
        with patch("folio.agents.reflection.consolidate",side_effect=review):
            self.do("reflect")
            self.do("notes",learner="Correction",plan="New",auto=False,save=True,
                    memory_revision=self.m.status()["revision"])
            done.set()
            self.m.worker.join(5)
        self.assertEqual(self.m.status()["learner"],"Correction")
        self.assertFalse(self.c.events)

    def test_staged_tools_and_plain_answer(self):
        respond = turn(self.s, "Fine.",
                       ("update_learner_model",dict(note="Used the projection.")),
                       ("update_plan",dict(next_step="Next case")),
                       evidence("Fit"))
        with patch.object(self.s.tutor,"ask",side_effect=respond):
            self.do("turn",text="By orthogonality.")
        self.assertEqual(self.m.status()["updates"][0]["priority"],"Next case")
        ref = self.c.events[-1]["ref"]
        self.m.store("Unrelated","Another answer","study","normal")
        self.assertEqual(self.do("history",ref=ref)["matches"][0]["ref"],ref)
        self.assertEqual(self.do("history",ref="missing")["matches"],[])
        self.assertIn("source", self.s.tools.call("consult_book",dict(chapter="projection")))
        self.assertEqual(self.s.tools.call("inspect_learning",dict(skill="normal"))["observations"][0]["evidence"],"Fit by orthogonality.")
        self.s.tools.start("opening","normal")
        self.assertRaises(ValueError,self.s.tools.call,"request_book_edit",dict(chapter="projection",mode="draft",suggestion="Add clarity."))

    def test_reflection_retrieves_exchange_without_credit(self):
        with patch.object(self.s.tutor,"ask",return_value="Consider a projection."):
            self.do("turn",text="Explain this.")
        previous = self.c.log.read_bytes()
        with patch("folio.agents.reflection.consolidate",return_value=dict(learner="Discussed.",plan="Test later.")) as review:
            self.do("reflect")
            self.m.worker.join(5)
            self.assertEqual(review.call_args.args[0]["excerpts"][0]["learner"],"Explain this.")
        self.assertEqual(self.c.log.read_bytes(),previous)
        self.assertEqual(self.m.status()["plan"],"Test later.")
