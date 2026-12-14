"""Integration tests for private study memory with no student files or model calls."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import folio
from test_folio import reply, change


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

    def test_retry_counts_once_and_improves(self):
        self.c.record(reply("Find residual", problem="residual", outcome="assisted",level=3))
        self.c.record(reply("Calculate residual", problem="residual",recall=True))
        self.c.record(reply("Fit another vector", problem="projection"))
        stat = self.c.snapshot()["stats"]["normal"]
        self.assertEqual((stat["demonstrations"],stat["supported"]),(2,4))

    def test_paraphrase_and_early_score_preserve_work(self):
        for title in ("Fit through origin", "Fit with no intercept"):
            with patch.object(self.s.tutor,"ask",return_value=reply(title,problem="line",
                              recall=True,goal_updates=[change("score",points=4)])):
                data = self.do("turn",text="Here is my proof.")
            self.assertIn("deferred",data["messages"][-1][-1])
        stat = folio.Course("case").snapshot()["stats"]["normal"]
        self.assertEqual((len(stat["checks"]),stat["demonstrations"],stat["level"]),(2,1,0))

    def test_review_preserves_positive_evidence(self):
        self.c.record(reply("A",recall=True))
        self.c.record(reply("B",goal_updates=[change("score",points=4)]))
        self.c.record(reply("C",outcome="missed",level=0,review=True))
        stat = self.c.snapshot()["stats"]["normal"]
        self.assertEqual((stat["level"],stat["supported"],stat["demonstrations"]),(4,0,2))
        self.assertTrue(stat["repair"])
        self.c.record(reply("C",recall=True))
        self.assertFalse(self.c.snapshot()["stats"]["normal"]["repair"])

    def test_memory_updates_are_private_and_refresh_on_compaction(self):
        self.s.tutor.thread = "mock"
        initial=folio.context(self.s,True,False,"")
        self.assertNotIn("skills",initial)
        self.assertNotIn("chapter_text",initial)
        self.assertLess(len(json.dumps(folio.context(self.s,False,False,"More."))),250)
        self.do("notes",learner="I know $x^2$.",plan="Review.",auto=False,save=True,
                memory_revision=self.m.status()["revision"])
        self.assertIn("<msup>", self.s.memory_view()["learner_html"])
        self.assertIn("learner_notes",folio.context(self.s,False,False,"Why?"))
        self.s.tutor.compacted=True
        self.assertIn("project_instructions",folio.context(self.s,False,False,"Again."))
        self.assertFalse(self.c.events)
        self.assertFalse(self.m.status()["auto"])
        with patch("learning.consolidate") as ask:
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
        with patch("learning.consolidate",side_effect=review):
            self.do("reflect")
            self.do("notes",learner="Correction",plan="New",auto=False,save=True,
                    memory_revision=self.m.status()["revision"])
            done.set()
            self.m.worker.join(5)
        self.assertEqual(self.m.status()["learner"],"Correction")
        self.assertFalse(self.c.events)

    def test_staged_tools_and_schema(self):
        def respond(*args):
            self.s.tools.call("record_learning",dict(note="Used the projection.",priority="Next case",reflect=False))
            return dict(reply="Fine",resume="Try another.",approach="",focus="normal",insight="",
                        goal_updates=[],checks=[dict(problem="test",skill="normal",task="Fit",
                        evidence="Orthogonality",outcome="independent",level=4,recall=True,
                        teach=False,edge=False,review=False,phase="practice")])
        with patch.object(self.s.tutor,"ask",side_effect=respond):
            self.do("turn",text="By orthogonality.")
        self.assertEqual(self.m.status()["updates"][0]["priority"],"Next case")
        ref = self.c.events[-1]["ref"]
        self.m.store("Unrelated","Another answer","study","normal")
        self.assertEqual(self.do("history",ref=ref)["matches"][0]["ref"],ref)
        self.assertEqual(self.do("history",ref="missing")["matches"],[])
        self.assertIn("source", self.s.tools.call("consult_book",dict(chapter="projection")))
        self.assertEqual(self.s.tools.call("inspect_learning",dict(criterion="normal"))["latest"][0]["problem"],"test")
        self.s.tools.start(False)
        self.assertRaises(ValueError,self.s.tools.call,"request_book_edit",dict(chapter="projection"))

    def test_reflection_retrieves_exchange_without_credit(self):
        with patch.object(self.s.tutor,"ask",return_value=reply(outcome="discussion")):
            self.do("turn",text="Explain this.")
        previous = self.c.log.read_bytes()
        with patch("learning.consolidate",return_value=dict(learner="Discussed.",plan="Test later.")) as review:
            self.do("reflect")
            self.m.worker.join(5)
            self.assertEqual(review.call_args.args[0]["excerpts"][0]["learner"],"Explain this.")
        self.assertEqual(self.c.log.read_bytes(),previous)
        self.assertEqual(self.m.status()["plan"],"Test later.")
