"""Exercise the real private history, publication journal and staged editor tools."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import folio
from folio.textbook import compilation as textbook
from folio.textbook import editions
from folio.tools import editor as book_tools
from tests.fixtures.study import reply


def move(payload,writer,w):
    w.call("move_section", dict(section="rank-deficiency", destination="practice",before="new-prediction"))
    w.call("save_editorial_note", dict(name="BOOK_PLAN.md",markdown="Compare dependent columns in practice."))
    return dict(summary="Moved the dependent columns example.")


class Editions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.dict(os.environ,FOLIO_COURSES=tmp.name),
                  patch("folio.textbook.compilation.compile_pdf",return_value=b"%PDF-new"),
                  patch("folio.textbook.compilation.review_pdf",side_effect=lambda *args:(b"%PDF-yellow",[2]) if args[-1] else (args[4],[]))):
            p.start()
            self.addCleanup(p.stop)
        folio.new_course("sample",source="least-squares")
        self.root = Path(tmp.name)/"sample"
        self.pdf = self.root/"book.pdf"
        self.pdf.write_bytes(b"%PDF-old")
        self.open()
        self.start = self.c.sources.copy()

    def open(self):
        self.c = folio.Course("sample")
        self.s = folio.Session(self.c,interval=1)
        self.e = self.s.editor

    def run_editor(self, fn, manual=True, retry=False):
        with patch("folio.agents.editor.draft",side_effect=fn) as mock:
            self.e.schedule("normal",manual=manual,chapter="*",request="Coordinate the chapters.",retry=retry)
            self.e.worker.join(10)
            self.assertFalse(self.e.busy)
        return mock

    def decide(self, action, ref=None):
        self.e.decide(action,self.e.status()["revision"],ref)

    def test_staged_move_restart_approval_and_undo(self):
        self.run_editor(move)
        self.assertEqual(self.start,self.c.sources)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-old")
        self.assertFalse((self.root/"memory/editor/BOOK_PLAN.md").exists())
        self.assertEqual(set(self.e.status()["proposal"]["keys"]),{"practice","coefficients"})
        self.open()
        self.assertEqual(self.e.pdf(True),b"%PDF-yellow")
        self.decide("accept")
        self.assertIn("dependent columns",self.e.memo["BOOK_PLAN.md"])
        self.assertIn("rank-deficiency",self.c.sources["practice"])
        self.assertNotIn("rank-deficiency",self.c.sources["coefficients"])
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-yellow")
        self.open()
        self.decide("undo")
        self.assertEqual(self.start,self.c.sources)
        self.assertFalse(self.e.memo["BOOK_PLAN.md"])

    def test_split_draft_restore_and_highlights(self):
        def add(payload,writer,w):
            w.call("write_chapter",dict(chapter="new-idea",after="projection",
                   latex=r"\chapter{An idea}\label{new-idea}"+"\n"+"A sufficiently detailed example.\n"*500))
            return dict(summary="Add a chapter.")
        self.c.record(reply())
        self.run_editor(add)
        self.decide("accept")
        self.assertEqual(list(self.c.sources)[1],"new-idea")
        self.assertIn("new-idea",self.e.baseline)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-yellow")
        self.open()
        self.assertEqual(list(self.c.sources)[1],"new-idea")
        self.decide("approve-book")
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-new")
        prior = self.e.history.versions()[-1]["id"]
        self.assertIn("new-idea",self.e.compare(prior))
        self.decide("restore",prior)
        self.assertIn("new-idea",self.c.sources)
        self.decide("accept")
        self.open()
        self.assertEqual(self.start,self.c.sources)
        self.assertEqual(len(self.c.events),1)
        self.decide("undo")
        self.assertIn("new-idea",self.c.sources)

    def test_bad_link_repaired_in_same_session(self):
        writers = []
        def repair(payload,writer,w):
            writers.append(writer)
            if len(writers)==1:
                move(payload,writer,w)
                w.call("edit_passage",dict(chapter="practice",old=r"\label{practice}",
                                           replacement=r"\label{practice}\ref{missing}"))
            else:
                self.assertIn("missing",payload["repair"])
                w.call("edit_passage",dict(chapter="practice",old=r"\ref{missing}",replacement=""))
            return dict(summary="Repaired.")
        self.run_editor(repair)
        self.assertEqual(len(writers),2)
        self.assertIs(writers[0],writers[1])
        self.assertTrue(self.e.pending)
        failed = next(r for r in self.e.history.versions() if r["summary"].startswith("Failed"))
        self.assertIn("missing",self.e.compare(failed["id"]))

    def test_failed_compile_is_retained_and_never_loops(self):
        self.c.record(reply())
        with patch("folio.textbook.compilation.compile_pdf",side_effect=ValueError("Bad equation near line 14")):
            def bad(payload,writer,w):
                if "repair" not in payload:
                    return move(payload,writer,w)
                return dict(summary="Still broken.")
            self.assertEqual(self.run_editor(bad).call_count,2)
        self.assertEqual(self.start,self.c.sources)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-old")
        self.open()
        self.assertIn("Bad equation",self.e.status()["failure"])
        self.assertEqual(self.e.cursor,0)
        self.c.record(reply())
        self.e.schedule("normal")
        self.assertIsNone(self.e.worker)
        def retry(payload,writer,w):
            self.assertIn("rank-deficiency",w.sources["practice"])
            self.assertTrue(payload["resuming_staged_work"])
            return dict(summary="Compiled.")
        self.run_editor(retry,retry=True)
        self.assertEqual(self.e.cursor,0)
        self.decide("accept")
        self.assertIn("rank-deficiency",self.c.sources["practice"])
        self.assertFalse(self.e.status()["retry"])

    def test_storage_error_after_first_file_rolls_back_everything(self):
        self.run_editor(move)
        write = textbook.atomic
        second = self.c.paths["practice"]
        def fail(path,data):
            if path==second:
                raise OSError("out of space")
            write(path,data)
        with patch("folio.textbook.compilation.atomic",side_effect=fail):
            with self.assertRaises(OSError):
                self.decide("accept")
        self.open()
        self.assertEqual(self.start,self.c.sources)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-old")
        self.assertTrue(self.e.pending)
        self.decide("accept")
        self.assertIn("rank-deficiency",self.c.sources["practice"])

    def test_process_death_mid_publication_recovers_before_loading_sources(self):
        self.run_editor(move)
        write = textbook.atomic
        def crash(path,data):
            if path == self.pdf:
                raise KeyboardInterrupt()
            write(path,data)
        with patch("folio.textbook.compilation.atomic",side_effect=crash),patch("folio.textbook.editions.rollback"):
            with self.assertRaises(KeyboardInterrupt):
                self.decide("accept")
        self.assertTrue((self.root/".folio/publish.json").exists())
        self.open()
        self.assertEqual(self.start,self.c.sources)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-old")
        self.assertTrue(self.e.pending)
        self.assertFalse((self.root/".folio/publish.json").exists())

    def test_interrupted_writer_resumes_staged_changes(self):
        job = dict(id="example",base=self.e.digest(),count=0,manual=True,request="Move material.",
                   key="*",suggestion="")
        self.e.ensure_history()
        self.e.save(job=job)
        w = book_tools.Workshop(self.c,self.start,self.e.memo,None,True,self.e.checkpoint)
        move({},None,w)
        self.open()
        self.assertTrue(self.e.status()["retry"])
        self.run_editor(lambda *args:dict(summary="Resumed."),retry=True)
        self.decide("accept")
        self.assertIn("rank-deficiency",self.c.sources["practice"])

    def test_git_deduplication_and_allowlist(self):
        h = self.e.history
        self.s.memory.store("Secret learner text","Private reply","study")
        (self.root/"references").mkdir()
        (self.root/"references/local.pdf").write_bytes(b"%PDF")
        v1 = h.save(self.start, self.e.memo,"Start")
        v2 = h.save(dict(self.start, practice=self.start["practice"]+"New.\n"),self.e.memo,"Change")
        files = h.git("ls-tree","--name-only",v2).decode().splitlines()
        self.assertEqual(set(files),{k+".tex" for k in self.start}|set(editions.NOTES)|{"order.json"})
        self.assertFalse(h.git("remote"))
        self.assertEqual(h.git("rev-parse",v1+":projection.tex"),h.git("rev-parse",v2+":projection.tex"))
        self.assertEqual(h.load(v1)[0],self.start)
        self.assertRaises(ValueError,h.load,"--help")

    def test_untrusted_tool_arguments_and_protected_chapters(self):
        w = book_tools.Workshop(self.c,self.start,self.e.memo,None,True,lambda _w:None)
        for name,args in [("save_editorial_note",dict(name="../PLAN.md",markdown="overwrite")),
                          ("write_chapter",dict(chapter="../notes",latex="unsafe")),
                          ("read_reference",dict(name="../book.pdf",page=1)),
                          ("edit_passage",dict(chapter="practice",old=" ",replacement="")),
                          ("order_chapters",dict(order=["practice"]))]:
            with self.assertRaises(ValueError):
                w.call(name,args)
        self.assertEqual(self.start,w.sources)
        with self.assertRaisesRegex(ValueError,"used by skills"):
            book_tools.validate({"practice":self.start["practice"]},self.c.skills,self.start,True)

    def test_notes_alone_do_not_rebuild_the_book_or_count_as_a_study_turn(self):
        def note(payload,writer,w):
            w.call("save_editorial_note",dict(name="BOOK_INBOX.md",markdown="Defer the application."))
            return dict(summary="Deferred.")
        self.c.record(reply())
        self.run_editor(note,manual=False)
        self.assertIn("Defer",self.e.memo["BOOK_INBOX.md"])
        self.assertEqual(self.start,self.c.sources)
        self.assertEqual(self.e.cursor,1)
        self.assertEqual(self.pdf.read_bytes(),b"%PDF-old")
        self.assertFalse(self.e.baseline)
        textbook.compile_pdf.assert_not_called()

    def test_other_session_cannot_replace_a_newer_draft(self):
        other = folio.Session(folio.Course("sample")).editor
        self.run_editor(move)
        with self.assertRaisesRegex(ValueError,"another window"):
            other.schedule("normal",manual=True)
        self.open()
        self.assertTrue(self.e.pending)

    def test_removed_label_requires_a_draft_even_when_automatic(self):
        def remove(payload,writer,w):
            w.call("edit_passage",dict(chapter="practice",old=r"\label{new-prediction}",
                                       replacement=r"\label{prediction-revised}"))
            return dict(summary="Changed a heading.")
        self.c.record(reply())
        def plan(context,writer,w):
            w.call("propose_revision",dict(chapters=["practice"],summary="Rename the heading."))
            return "Rename the heading."
        self.run_editor(plan,manual=False)
        with patch("folio.agents.editor.draft",side_effect=remove):
            self.e.schedule("normal",manual=True,mode="implement",revision=self.e.revision())
            self.e.worker.join(5)
        self.assertTrue(self.e.pending)
        self.assertEqual(self.start,self.c.sources)
        self.decide("discard")
        self.assertEqual(self.e.cursor,1)

    def test_prior_exchange_can_be_retrieved_after_restart_with_its_plot(self):
        self.s.memory.store("A geometric question","An illustration","study",ref="saved",
                            plots=[{"title":"A line","series":[{"points":[[0,0],[1,1]]}]}])
        self.c.record(reply(ref="saved",transcript=self.s.memory.session))
        self.open()
        def recall(payload,writer,w):
            self.assertEqual(payload["batch"][0]["learner"],"A geometric question")
            data=w.call("search_exchanges",dict(ref="saved"))
            self.assertEqual(data["plots"][0]["title"],"A line")
            return dict(summary="Reviewed.")
        self.run_editor(recall,manual=False)
        self.assertEqual(self.e.messages[-1]["text"],"Reviewed.")
        self.assertEqual(self.e.cursor,1)
