"""The chat channel carries text. Only validated tool calls may affect a course."""
import os
import tempfile
import unittest
from unittest.mock import patch

import folio
from folio.agents import tutor
from tests.fixtures.study import evidence, staged, turn

NOTE = ("update_learner_model", dict(note="Needs practice bounding $x^2$."))
PLAN = ("update_plan", dict(focus="kernel", next_step="Revisit the kernel proof."))
SCORE = ("update_skill", dict(skill="normal",points=4,evidence="Two independent proofs."))


class Conversation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, FOLIO_COURSES=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        folio.new_course("sample", source="least-squares")
        self.s = folio.Session(folio.Course("sample"),interval=0)

    def run_turn(self, text, *calls):
        with patch.object(self.s.tutor,"ask",side_effect=turn(self.s,text,*calls)):
            return self.s.run(dict(action="turn", text="Here is my answer.",version=self.s.generation))

    def test_chat_accepts_any_text_without_a_schema(self):
        # Even a pasted JSON answer is ordinary conversation.
        s = self.s
        s.tutor.thread = "one"
        text = '{"goal_updates":[{"action":"score","points":5}]}'
        with patch.object(s.tutor,"_request",return_value=text) as send:
            s.converse("",opening=True)
            s.converse("Can you show me why?")
        self.assertTrue(all("outputSchema" not in call.args[1] for call in send.call_args_list))
        self.assertEqual(send.call_args.args[1]["input"],[dict(type="text",text="Can you show me why?")])
        self.assertEqual(s.memory.rows(s.memory.session)[-1]["tutor"],text)
        self.assertEqual(s.c.events[0]["outcome"],"discussion")
        self.assertEqual(s.c.snapshot()["mastery"]["points"],0)
        self.assertFalse(s.memory.status()["updates"])

    def test_failed_turn_discards_all_proposals(self):
        s = self.s
        def fail(payload):
            turn(s,"",NOTE,PLAN,evidence(),SCORE,("request_reflection",{}))(payload)
            raise ValueError("Interrupted")
        with patch.object(s.tutor,"ask",side_effect=fail):
            with self.assertRaisesRegex(ValueError,"Interrupted"):
                s.converse("My proof.")
        self.assertFalse(s.c.events or s.memory.keys() or s.memory.worker or s.chat)
        self.run_turn("Explain freely.")
        self.assertFalse(s.memory.status()["updates"])
        self.assertFalse(s.c.snapshot()["stats"]["normal"]["checks"])
        self.assertEqual(s.focus,"normal")

    def test_one_proof_two_skills_and_a_single_exchange(self):
        for n in (1,2):
            a = evidence(f"Proof {n}")
            b = evidence(f"Proof {n}",skill="fitted")
            decisions = [SCORE, ("update_skill",dict(SCORE[1],skill="fitted"))] if n==2 else []
            self.run_turn("Good argument.",a,b,*decisions)
        c = folio.Course("sample")
        stats = c.snapshot()["stats"]
        self.assertEqual(len(c.events),2)
        for key in ("normal","fitted"):
            self.assertEqual(stats[key]["level"],4)
            self.assertEqual(len(stats[key]["checks"]),2)
            self.assertEqual(stats[key]["checks"][1]["ref"],c.events[1]["ref"])
        self.assertEqual(c.snapshot()["mastery"]["points"],8)

    def test_one_decisive_proof_can_change_judgment(self):
        def respond(payload):
            preview = self.s.tools.call("update_skill", dict(skill="normal",points=5,
                evidence="Derived the projection in a new space and justified the closedness hypothesis."))
            self.assertEqual(preview["changes"][0]["after"],"5/5")
            self.assertFalse(self.s.c.events)
            return "Your argument explains why closedness matters."
        with patch.object(self.s.tutor,"ask",side_effect=respond):
            self.s.converse("My argument.")
        self.assertEqual(len(self.s.c.events),1)
        self.assertEqual(self.s.c.snapshot()["mastery"]["points"],5)
        self.assertEqual(self.s.c.snapshot()["mastery"]["goals"],1)

    def test_invalid_tool_can_be_corrected_in_the_same_turn(self):
        def respond(payload):
            call = self.s.tools.call
            with self.assertRaises(ValueError):
                call("update_goal",dict(action="revise",id="normal",chapter="unknown",reason="Missing"))
            with self.assertRaises(ValueError):
                call("update_skill",dict(evidence()[1],points=True))
            with self.assertRaises(ValueError):
                call("update_skill",dict(SCORE[1],skill="unknown"))
            self.assertFalse(self.s.tools.checks or self.s.tools.decisions)
            call("update_goal",dict(action="revise",id="normal",description="Teach from scratch.",reason="Explain the geometry."))
            return "Let's aim to teach this."
        with patch.object(self.s.tutor,"ask",side_effect=respond):
            self.s.converse("Increase the target.")
        self.assertEqual(self.s.c.skills["normal"]["description"],"Teach from scratch.")
        self.assertEqual(self.s.c.skills["normal"]["needs"],[])

    def test_no_assessment_from_review_or_redirect(self):
        def respond(payload):
            with self.assertRaises(ValueError):
                self.s.tools.call(*evidence())
            return "Let's take a detour."
        with patch.object(self.s.tutor,"ask",side_effect=respond):
            self.s.converse("Review.", review_goals=True)
            self.s.converse("Change focus.", redirect=True)
        self.assertTrue(all(e["outcome"]=="discussion" for e in self.s.c.events))

    def test_saved_return_point_and_last_unsummarized_exchange(self):
        self.run_turn("A useful strategy.",NOTE,PLAN)
        self.run_turn("Which direction remains free?")
        restarted = folio.Session(folio.Course("sample"))
        opening = tutor.context(restarted,True,False,"")
        self.assertEqual(opening["focus"],"kernel")
        self.assertEqual(opening["last_handoff"],PLAN[1]["next_step"])
        self.assertEqual(opening["latest_exchange"]["tutor"],"Which direction remains free?")
        self.assertIn("<msup>",restarted.memory_view()["updates"][0]["note_html"])
        self.assertNotIn("Which direction",restarted.c.log.read_text())
        restarted.memory.delete(self.s.memory.session)
        self.assertNotIn("latest_exchange",tutor.context(restarted,True,False,""))

    def test_correction_supersedes_prior_interpretation(self):
        self.run_turn("Try a proof.",NOTE,PLAN,evidence())
        s = self.s
        s.run(dict(action="notes",version=s.generation,memory_revision=s.memory.status()["revision"],
                   learner="I know the estimate.", plan="Try a different proof.",save=True,auto=False))
        context = tutor.context(s,True,False,"")
        self.assertFalse(context["recent_observations"] or context["last_handoff"])
        self.assertEqual(context["priorities"],"Try a different proof.")
        self.assertEqual(len(s.c.snapshot()["stats"]["normal"]["checks"]),1)

    def test_reflection_uses_course_and_excerpts_without_changing_credit(self):
        with patch("folio.agents.reflection.consolidate",return_value=dict(learner="Needed help.",plan="Revisit.")) as consolidate:
            self.run_turn("Try a fresh example.",NOTE,("request_reflection",{}))
            self.s.memory.worker.join(5)
        payload = consolidate.call_args.args[0]
        self.assertTrue(payload["skills"] and payload["excerpts"])
        self.assertEqual(self.s.memory.status()["plan"],"Revisit.")
        self.assertEqual(self.s.c.snapshot()["mastery"]["points"],0)

    def test_editor_receives_suggestion_and_returns_summary(self):
        self.s.editor.interval = 2
        hint = ("request_book_revision",dict(mode="suggest",chapter="coefficients",
                                             suggestion="Motivate the kernel."))
        with patch("folio.agents.editor.draft",side_effect=staged(latex="",summary="Already covered.")) as draft:
            self.run_turn("Have a look at this identity.",NOTE,hint)
            self.run_turn("Good argument.",evidence())
            self.s.editor.worker.join(5)
        payload = draft.call_args.args[0]
        self.assertEqual(payload["key"],"coefficients")
        self.assertEqual(payload["suggestion"],hint[1]["suggestion"])
        self.assertTrue(payload["teaching_notes"]["updates"])
        self.assertEqual(self.s.editor.messages[-1]["text"],"Already covered.")
        self.assertIn("Review complete",tutor.context(self.s,False,False,"Why?")["book_update"])

    def test_automatic_review_counts_only_new_study_exchanges(self):
        s = self.s = folio.Session(self.s.c,interval=8)
        with patch("folio.memory.learner.Memory.reflect"), patch("folio.textbook.compilation.compile_pdf") as compile_pdf, \
                patch("folio.agents.editor.draft", side_effect=staged(latex="", summary="Already clear.")) as draft:
            with patch.object(s.tutor, "ask", return_value="Welcome."):
                s.converse("", opening=True)
                s.converse("Review skills.", review_goals=True)
                s.converse("Switch topic.", redirect=True)
            for i in range(4):
                self.run_turn(f"Explanation {i}")
            self.assertEqual(s.editor.status()["progress"], 4)
            draft.assert_not_called()
            s = self.s = folio.Session(folio.Course("sample"),interval=8)
            self.assertEqual(s.editor.status()["progress"], 4)
            s.request_edit("projection", "Check the notation.")
            s.editor.worker.join(5)
            draft.assert_called_once()
            self.assertEqual(s.editor.status()["progress"], 4)
            draft.reset_mock()
            for i in range(4, 7):
                self.run_turn(f"Explanation {i}")
            draft.assert_not_called()
            self.run_turn("Explanation 7")
            s.editor.worker.join(5)
            draft.assert_called_once()
            payload = draft.call_args.args[0]
            self.assertEqual(len(payload["batch"]), 8)
            self.assertEqual([x["tutor"] for x in payload["conversation"]],
                             [f"Explanation {i}" for i in range(4, 8)])
            self.assertEqual(s.editor.status()["progress"], 0)
            self.assertEqual(folio.Session(folio.Course("sample")).editor.status()["progress"], 0)
            s.editor.interval = 2
            self.run_turn("Fresh idea.")
            self.run_turn("Fresh proof.")
            s.editor.worker.join(5)
            self.assertEqual([x["tutor"] for x in draft.call_args.args[0]["conversation"]],
                             ["Fresh idea.", "Fresh proof."])
            compile_pdf.assert_not_called()

    def test_automatic_editor_can_prioritize_an_earlier_suggestion(self):
        s = self.s
        s.editor.interval = 2
        old = s.c.sources.copy()
        def suggest(context,writer,w):
            w.call("propose_revision",dict(chapters=["projection"],summary="Add a missing argument."))
            return "I recommend explaining the projection proof first."
        with patch("folio.agents.editor.draft",side_effect=suggest) as draft:
            for chapter in ("projection", "coefficients"):
                self.run_turn("Discussion.", ("request_book_revision",
                              dict(mode="suggest", chapter=chapter, suggestion="Explain " + chapter)))
            s.editor.worker.join(5)
        payload = draft.call_args.args[0]
        self.assertEqual([x["insight"] for x in payload["batch"]],
                         ["Explain projection", "Explain coefficients"])
        self.assertEqual(payload["key"], "*")
        self.assertEqual(s.editor.offer["chapters"],["projection"])
        self.assertEqual(s.c.sources,old)

    def test_editor_cannot_replace_a_chapter_it_did_not_receive(self):
        s = self.s
        s.editor.interval = 1
        def unread(payload,writer,workshop):
            workshop.call("write_chapter",dict(chapter="coefficients",latex="Incomplete"))
        with patch("folio.agents.editor.draft",side_effect=unread), patch("folio.textbook.compilation.compile_pdf") as build:
            s.editor.schedule("normal",manual=True)
            s.editor.worker.join(5)
        self.assertIn("complete chapter", s.editor.message)
        self.assertEqual(s.editor.cursor, 0)
        build.assert_not_called()

    def test_optional_planning_and_approval(self):
        folio.new_course("fresh")
        s = folio.Session(folio.Course("fresh"))
        with patch.object(s.tutor,"ask",side_effect=turn(s,"What do you want to do?")):
            s.plan("")
        self.assertFalse(s.proposal or s.c.events)
        self.assertTrue(s.c.meta["planning"])
        self.assertEqual([t["name"] for t in s.tutor.tools],["propose_curriculum"])
