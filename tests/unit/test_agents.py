"""Course isolation and agent delivery with fictional learners."""
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import folio
from folio.agents import editor, tutor
from folio.agents import instructions as agent_guides
from folio.textbook import editions
from folio.tools import editor as book_tools


class AgentCourses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, FOLIO_COURSES=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.root = folio.new_course("one", source="least-squares")
        self.c = folio.Course("one")

    def test_preferences_follow_roles_on_new_threads_and_updates(self):
        doc = ("Original.\n## ALL_AGENTS\nShared.\n## TUTOR_AGENT\nHints.\n"
               "## EDITOR_AGENT\nExamples.\n## REFLECTION_AGENT\nEvidence.")
        self.c.save_instructions(doc)
        c = folio.Course("one")
        s = folio.Session(c)
        s.tutor.thread = "ongoing"
        self.assertEqual(tutor.context(s, True, False, "")["project_instructions"].splitlines(),
                         ["Original.", "Shared.", "Hints."])
        self.assertEqual(c.preferences("REFLECTION_AGENT").splitlines(),
                         ["Original.", "Shared.", "Evidence."])
        job = dict(mode="discuss", key="*", request="Why?", suggestion="", manual=True)
        def editorial():
            return s.editor.context(job, [], [], s.focus, [])["project_instructions"].splitlines()
        self.assertEqual(editorial(), ["Shared.", "Examples."])
        c.save_instructions(doc.replace("Examples.", "Figures."))
        self.assertEqual(editorial(), ["Shared.", "Figures."])
        self.assertEqual(tutor.context(s, False, False, "Hi"), {"learner":"Hi"})
        c.save_instructions("")
        self.assertEqual(editorial(), [])
        self.assertEqual(tutor.context(s, False, False, "Hi")["project_instructions"], "")
        self.assertFalse(c.events)

    def test_planning_and_invalid_role(self):
        folio.new_course("new")
        c = folio.Course("new")
        c.save_instructions("## EDITOR_AGENT\nCut.\n## TUTOR_AGENT\nDraw.")
        s = folio.Session(c)
        self.assertIn("TUTOR_AGENT", s.tutor.instructions)
        with patch.object(s.tutor, "ask", return_value="Sure.") as ask:
            s.plan("Begin.")
        self.assertEqual(ask.call_args.args[0]["project_instructions"], "Draw.")
        for role in ("DEVELOPMENT_AGENT", "EDITRO_AGENT"):
            with self.assertRaisesRegex(ValueError, "Unknown project"):
                c.save_instructions("## " + role + "\nDo this.")
        self.assertEqual(c.read_instructions(), c.project_instructions)
        text = "## EDITOR_AGENT\n```md\n## TUTOR_AGENT\n```\nKeep this."
        self.assertEqual(agent_guides.preferences(text, "TUTOR_AGENT"), "")

    def test_existing_courses_share_the_updated_guides_only(self):
        two = folio.new_course("two", source="spanish")
        self.c.save_instructions("First.")
        (two/"memory/tutor/PLAN.md").write_text("Second.")
        guides = self.root.parent / "guides"
        shutil.copytree(agent_guides.GUIDES, guides)
        with patch.object(agent_guides, "GUIDES", guides):
            for name in ("tutor/tutor.md", "editor/book_guide.md"):
                with (guides/name).open("a") as f:
                    f.write("\nUpdated guide.")
            for slug in ("one", "two"):
                s = folio.Session(folio.Course(slug))
                self.assertIn("Updated guide.", s.tutor.instructions)
                self.assertIn("Updated guide.", editor.instructions())
                self.assertEqual(s.memory.status()["plan"], "Second." if slug=="two" else "")
                self.assertEqual(s.c.project_instructions, "First." if slug=="one" else "")

    def test_shared_reference_allowlist(self):
        library = self.root.parent/"references"
        library.mkdir()
        (library/"sample.pdf").write_bytes(b"%PDF")
        (library/"link.pdf").symlink_to(self.c.config)
        folio.new_course("two")
        with patch("folio.config.references", return_value=library):
            for c in (self.c, folio.Course("two")):
                w = book_tools.Workshop(c, c.sources, {}, None, True, None)
                self.assertEqual(w.reference_names(), ["sample.pdf"])
                for invalid in ("link.pdf", "../sample.pdf"):
                    with self.assertRaises(ValueError):
                        w.reference(invalid, 1)
                with patch("shutil.which", return_value=True), patch("subprocess.run") as run:
                    run.return_value.stdout = b"Example. " * 20
                    self.assertIn("Example.", w.call("read_reference", dict(name="sample.pdf", page=1))["text"])
                    self.assertIn(str(library/"sample.pdf"), run.call_args.args[0])

    def test_legacy_layout_and_missing_or_newer_storage(self):
        meta = json.loads(self.c.config.read_text())
        meta["schema_version"] = 999
        self.c.config.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            folio.Course("one")
        self.c.config.write_text(json.dumps(self.c.meta))
        self.c.log.rename(self.root/"history.jsonl")
        with self.assertRaisesRegex(ValueError, "history"):
            folio.Course("one")
        meta.pop("schema_version")
        self.c.config.write_text(json.dumps(meta))
        shutil.rmtree(self.root/"memory")
        (self.root/"PLAN.md").write_text("Earlier plan.")
        s = folio.Session(folio.Course("one"))
        self.assertEqual(s.memory.status()["plan"], "Earlier plan.")
        self.assertEqual(s.c.log, self.root/"history.jsonl")
        self.assertFalse((self.root/"memory").exists())

    def test_redirected_memory_cannot_write_outside_course(self):
        s = folio.Session(self.c)
        out = self.root.parent/"other"
        (self.root/"memory").rename(out)
        (self.root/"memory").symlink_to(out, target_is_directory=True)
        for read in (s.memory.status, lambda: folio.Course("one"),
                     lambda: editions.target(self.root, "memory/editor/BOOK_PLAN.md")):
            with self.assertRaises(ValueError):
                read()
