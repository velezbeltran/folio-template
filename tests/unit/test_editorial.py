"""Contracts for editorial discussion, consent, recovery and reading progress."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import folio


def recommend(context, writer, desk):
    desk.call("save_editorial_note",dict(name="BOOK_PLAN.md",markdown="Geometry precedes coefficients."))
    desk.call("propose_revision",dict(summary="Explain orthogonality before deriving the equations.",
                                      chapters=["projection"]))
    return "A geometric proof will make the next chapter shorter."


def amend(desk, chapter="projection", sentence="This is the closest point."):
    anchor = r"\label{" + chapter + "}"
    desk.call("edit_passage",dict(chapter=chapter, old=anchor, replacement=anchor+"\n"+sentence))


def implement(context, writer, desk):
    amend(desk)
    return "I clarified the closest point."


class BookConversation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for override in (patch.dict(os.environ,FOLIO_COURSES=tmp.name),
                         patch("folio.textbook.compilation.compile_pdf",return_value=b"%PDF-clean"),
                         patch("folio.textbook.compilation.review_pdf",side_effect=lambda *a:(b"%PDF-yellow",[4]) if a[-1] else (a[4],[]))):
            override.start()
            self.addCleanup(override.stop)
        folio.new_course("sample",source="least-squares")
        self.root = Path(tmp.name)/"sample"
        self.pdf = self.root/"book.pdf"
        self.pdf.write_bytes(b"%PDF-original")
        self.open()
        self.before = self.s.c.sources.copy()

    def open(self):
        self.s = folio.Session(folio.Course("sample"))
        self.e = self.s.editor
        self.addCleanup(self.e.close)

    def turn(self, action, fn, **kwargs):
        with patch("folio.agents.editor.draft",side_effect=fn) as model:
            self.s.run(dict(version=self.s.generation, revision=self.e.revision(),action=action,**kwargs))
            self.e.worker.join(8)
            self.assertFalse(self.e.busy)
            self.assertIsNone(self.e.failure,self.e.message)
            self.assertEqual(model.call_count,1)
            return model.call_args.args[0]

    def decide(self, action, ref=None):
        self.e.decide(action,self.e.revision(),ref)

    def test_review_cannot_write_and_conversation_survives_restart(self):
        def review(context, writer, desk):
            self.assertEqual(context["operation"],"review")
            with self.assertRaisesRegex(ValueError,"Reviews"):
                amend(desk)
            return recommend(context,writer,desk)
        self.turn("propose",review)
        writer = self.e.writer
        old = self.e.revision()
        self.turn("editor-chat",lambda *_:"It helps explain uniqueness.",text="Why?")
        self.assertIs(writer,self.e.writer)
        self.assertEqual(self.e.cursor,0)
        self.assertEqual(self.s.c.events,[])
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-original")
        self.assertEqual(self.s.c.sources,self.before)
        self.assertEqual(len(self.e.messages),3)
        self.open()
        self.assertIn("Geometry",self.e.memo["BOOK_PLAN.md"])
        self.assertEqual(self.e.messages[-2]["text"],"Why?")
        self.assertIsNotNone(self.e.offer)
        with self.assertRaisesRegex(ValueError,"book changed"):
            self.e.schedule(self.s.focus,manual=True,mode="implement",revision=old)
        self.turn("apply-plan",implement)
        self.assertFalse(self.e.pending or self.e.offer)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-yellow")
        with self.assertRaises(ValueError):
            self.e.schedule(self.s.focus,manual=True,mode="implement",revision=self.e.revision())
        self.decide("approve-book")
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-clean")
        self.decide("undo")
        self.assertEqual(self.s.c.sources,self.before)

    def test_broader_scope_stops_for_review_then_can_be_revised(self):
        self.turn("propose",recommend)
        def wider(context, writer, desk):
            amend(desk)
            amend(desk,"coefficients","Consider dependent columns.")
            return "The next proof also needed revision."
        self.turn("apply-plan",wider)
        self.assertEqual(self.s.c.sources,self.before)
        self.assertIn("additional chapters",self.e.message)
        first=self.e.pending["ref"]
        self.open()
        with patch("folio.textbook.compilation.compile_pdf",side_effect=AssertionError("Unexpected recompilation")):
            self.turn("editor-chat",lambda *_:"The proof needs the same example.",text="Why both?")
        self.assertEqual(self.e.pending["ref"],first)
        def refine(context, writer, desk):
            self.assertIn("next proof",context["active_draft"])
            desk.call("edit_passage",dict(chapter="coefficients",old="Consider dependent columns.",
                                          replacement="Take two identical columns."))
            return "I made the example concrete."
        self.turn("editor-chat",refine,text="Give a specific example.")
        self.assertNotEqual(first,self.e.pending["ref"])
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-original")
        self.decide("accept")
        self.assertIn("identical columns",self.s.c.sources["coefficients"])
        self.assertEqual(set(self.e.baseline),{"projection","coefficients"})

    def test_deferred_proposal_and_draft_reopen_and_stale_work_is_blocked(self):
        self.turn("propose",recommend)
        self.decide("defer")
        self.open()
        self.decide("reopen",self.e.shelf[0]["id"])
        self.turn("preview-plan",implement)
        self.decide("defer")
        self.open()
        item = self.e.shelf[0]["id"]
        self.decide("reopen",item)
        self.assertTrue(self.e.pending)
        self.decide("defer")
        self.turn("propose",recommend)
        self.turn("apply-plan",implement)
        with self.assertRaisesRegex(ValueError,"book changed"):
            self.decide("reopen",self.e.shelf[0]["id"])

    def test_failed_implementation_never_publishes_on_retry(self):
        self.turn("propose",recommend)
        def fail(context, writer, desk):
            amend(desk)
            raise ValueError("Lost connection")
        with patch("folio.agents.editor.draft",side_effect=fail):
            self.e.schedule(self.s.focus,manual=True,mode="implement",revision=self.e.revision())
            self.e.worker.join(8)
        self.assertTrue(self.e.failure)
        self.open()
        context = self.turn("retry-book",lambda *_:"The draft is ready.")
        self.assertTrue(context["resuming_staged_work"])
        self.assertEqual(context["operation"],"preview")
        self.assertIsNotNone(self.e.pending)
        self.assertEqual(self.s.c.sources,self.before)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-original")

    def test_new_sittings_not_exchange_count(self):
        self.assertEqual((self.e.unit,self.e.interval),("sessions",10))
        events = self.s.c.events
        for i in range(9):
            events.extend(dict(study_time=i*500+offset,transcript=str(i),skill=self.s.focus)
                          for offset in [1,2,3])
        events.extend([dict(review_goals=True),dict(redirect=True)])
        self.e.schedule(self.s.focus)
        self.assertIsNone(self.e.worker)
        events.append(dict(study_time=8000,transcript="8",skill=self.s.focus))
        with patch("folio.agents.editor.draft",side_effect=recommend) as model:
            self.e.schedule(self.s.focus)
            self.e.worker.join(8)
            self.assertIsNone(self.e.failure,self.e.message)
            context=model.call_args.args[0]
            self.assertTrue(context["automatic"])
            self.assertEqual(context["total_exchanges"],28)
            self.assertEqual(self.e.progress(),0)
        events.append(dict(study_time=8010, transcript="8"))
        self.assertEqual(self.e.progress(),0)
        events.append(dict(study_time=8020, transcript="9"))
        self.assertEqual(self.e.progress(),1)
        self.decide("dismiss")
        self.e.configure(self.e.revision(),"exchanges",0)
        self.open()
        self.assertEqual(self.e.interval,0)

    def test_transcript_setting_applies_to_new_editor_chat(self):
        self.turn("editor-chat",lambda *_:"Saved reply.",text="Saved question.")
        with patch.object(self.s.memory,"state",return_value=dict(save=False)):
            self.turn("editor-chat",lambda *_:"Temporary answer.",text="Temporary question.")
        self.assertIn("Temporary answer.",str(self.e.messages))
        self.turn("editor-chat",lambda *_:"Later reply.",text="Later message.")
        saved=json.loads(self.e.journal.read_bytes())
        self.assertNotIn("Temporary",str(saved))
        self.open()
        self.assertEqual(len(self.e.messages),4)
        self.assertEqual(self.e.messages[0]["text"],"Saved question.")
