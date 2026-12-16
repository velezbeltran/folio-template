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


def change(action, key="normal", **kwargs):
    return {**dict(action=action, id=key, area="", label="", chapter="", target=0, points=0,
                   needs=[], reason="The comparison clarifies the main idea."), **kwargs}


def staged(latex="", summary="", key=None):
    def edit(payload,writer,workshop):
        if latex:
            name = key or payload.get("key") or next(iter(workshop.original))
            workshop.call("read_chapter",dict(chapter=name))
            workshop.call("write_chapter",dict(chapter=name, latex=latex))
        return dict(summary=summary)
    return edit


def turn(session, text="Would you like an example?", *actions):
    """Exercise real course tool handlers before a mock free-text final message."""
    def respond(payload):
        for name, args in actions:
            session.tutor.handler(name, args)
        return text
    return respond


def evidence(task="Find the projection", **overrides):
    return ("update_skill", dict(skill="normal", evidence=task + " by orthogonality.") | overrides)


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

    def test_legacy_logs_replay_the_original_scores(self):
        first = event("Fit a line", recall=True)
        self.assertEqual(self.result(first, event(" fit A LINE? "))["level"], 0)
        self.assertEqual(self.result(event("A"), event("B"))["level"], 0)
        self.assertEqual(self.result(first, event("B", outcome="assisted"))["level"], 3)
        self.assertEqual(self.result(first, event("B"))["level"], 4)
        self.assertEqual(self.result(first, event("B", level=5, teach=True))["level"], 4)
        self.assertEqual(self.result(first, event("B", teach=True, edge=True))["level"], 5)

    def test_explicit_judgment_survives_later_practice(self):
        cases = [event("A", ratings={"normal": 4}), event("B", outcome="missed", ratings={})]
        self.assertEqual(self.result(*cases)["level"], 4)
        self.assertEqual(len(self.result(*cases)["checks"]), 2)

    def test_no_exam_gate_or_prerequisite_lock(self):
        skills = {"normal": dict(label="Geometry",needs=[]), "fit": dict(label="Inference",needs=["normal"])}
        events = [event("Novel", skill="fit", ratings={"fit":5}, next_focus="fit")]
        state = mastery.overview(skills, events, DAY)
        self.assertEqual(state["mastery"]["goals"],1)
        self.assertEqual(state["pick"],"fit")
        self.assertNotIn("stage",state["mastery"])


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

    def test_plan_discuss_approve_then_diagnose(self):
        f.new_course("music")
        c = f.Course("music")
        s = f.Session(c)
        def run(action, **options):
            return s.run(dict(action=action, version=s.generation, **options))
        a = dict(id="rhythm",label="Interpret rhythm",description="Sight-read unfamiliar rhythms in context.")
        b = dict(id="melody",label="Read a melody",description="Perform an unfamiliar tune independently.")
        responses = iter([turn(s, "Does this cover your aim?", ("propose_curriculum", dict(skills=[a]))),
                          turn(s, "What about this?", ("propose_curriculum", dict(skills=[a,b]))),
                          turn(s, "Let's start with a rhythm.")])
        with patch.object(s.tutor, "ask", side_effect=lambda payload:next(responses)(payload)) as ask:
            self.assertEqual(len(run("start")["plan"]), 1)
            self.assertEqual(len(run("turn", text="Include melody.")["plan"]), 2)
            self.assertTrue(f.Course("music").meta["planning"])
            result = run("approve")
            self.assertFalse(result["messages"])
            self.assertEqual(result["focus"], "rhythm")
            run("start")
            self.assertTrue(ask.call_args.args[0]["new_project"])
        course = f.Course("music")
        self.assertFalse(course.events)
        self.assertNotIn("planning", course.meta)
        self.assertEqual(course.skills["melody"]["description"], b["description"])
        self.assertEqual([x["id"] for x in course.snapshot()["areas"]], ["rhythm","melody"])

    def test_invalid_map_preserves_config(self):
        f.new_course("science")
        s = f.Session(f.Course("science"))
        item = dict(id="bad id", label="Modelling", description="Select an appropriate model independently.")
        original = s.c.config.read_bytes()
        with patch.object(s.tutor, "ask", side_effect=turn(s, "Here", ("propose_curriculum", dict(skills=[item])))):
            with self.assertRaisesRegex(ValueError, "lowercase"):
                s.run(dict(action="start", version=s.generation))
        self.assertEqual(original, s.c.config.read_bytes())
        self.assertIsNone(s.proposal)

    def test_existing_course_groups_survive_update(self):
        (self.folder / "skill-map.json").write_text(f.encode({"Projection": ["normal", "fitted"]}))
        c = f.Course("calc")
        c.record(reply("A", recall=True))
        c.record(reply("B", goal_updates=[change("score", points=4)]))
        area = c.snapshot()["areas"][0]
        self.assertEqual((area["name"],area["level"],area["ready"]), ("Projection",4,False))
        c.record(reply(outcome="discussion", goal_updates=[
            change("revise", label="Geometric reasoning", chapter="projection")]))
        again = f.Course("calc")
        self.assertEqual(again.snapshot()["areas"][0]["name"], "Geometric reasoning")
        self.assertEqual(again.brief("normal")["areas"][0]["level"], 4)
        self.assertEqual(len(again.snapshot()["stats"]["normal"]["checks"]), 2)
        self.assertNotIn("fitted",again.active())
        self.assertEqual(f.Session(again).tutor.course, again.root)

    def test_latex_delimiters(self):
        rendered = f.render(r"Compare \(x^2\) and $x^2$." + "\n\n" + r"\[\int_0^1 x\,dx\]")
        self.assertEqual(rendered.count("<msup>"), 2)
        self.assertIn('display="block"', rendered)


    def test_project_preferences_survive_reload_without_affecting_history(self):
        s = f.Session(self.c, interval=0)
        original = self.c.config.read_bytes()
        def run(action, **options):
            return s.run(dict(action=action, version=s.generation, **options))
        note = "Start from geometry.\nUse $x^2$ rather than </script>."
        with patch.object(s.tutor, "ask", return_value="Tell me more.") as ask:
            run("start")
            run("instructions", text=note)
            self.assertEqual(len(s.chat), 1)
            self.assertEqual(ask.call_count, 1)
            self.assertFalse(self.c.events)
            self.assertEqual(self.c.config.read_bytes(), original)
            self.assertEqual(f.Course("calc").project_instructions, note)
            with patch.object(f, "ROOT", Path(__file__).parent):
                self.assertEqual(f.page(s.view()).count("</script>"), 1)
            f.new_course("other", source="least-squares")
            self.assertEqual(f.Course("other").project_instructions, "")
            run("turn", text="Show me why.")
            self.assertEqual(ask.call_args.args[0]["project_instructions"], note)
            run("instructions", text="")
            run("goals")
            self.assertEqual(ask.call_args.args[0]["project_instructions"], "")
            self.assertEqual(f.Course("calc").project_instructions, "")
            self.assertNotIn("Start from geometry", self.c.log.read_text())

    def test_project_preferences_available_while_planning(self):
        f.new_course("biology")
        s = f.Session(f.Course("biology"))
        s.run(dict(action="instructions", text="Use drawings.", version=s.generation))
        with patch.object(s.tutor, "ask", return_value="Which topic?") as ask:
            s.run(dict(action="start", version=s.generation))
        self.assertEqual(ask.call_args.args[0]["project_instructions"], "Use drawings.")
        self.assertFalse(s.c.events)

    def test_project_instruction_guards(self):
        for invalid in (3, "a"*6001, "\x00"):
            with self.assertRaises(ValueError):
                self.c.save_instructions(invalid)
        self.c.instructions_path.write_text("Keep my edit.")
        with self.assertRaisesRegex(ValueError, "changed on disk"):
            self.c.save_instructions("Overwrite")
        self.assertEqual(self.c.read_instructions(), "Keep my edit.")
        self.c.instructions_path.unlink()
        self.c.instructions_path.symlink_to(self.c.config)
        with self.assertRaisesRegex(ValueError, "regular"):
            self.c.save_instructions("Overwrite")
        with self.assertRaisesRegex(ValueError, "Templates"):
            f.Course("least-squares", template=True).save_instructions("Private")

    def test_tutor_sees_book_and_cross_topic_evidence(self):
        self.c.record(reply(skill="kernel", outcome="assisted", evidence="Needed a hint about rank."))
        self.c.record(reply(skill="kernel", outcome="discussion"))
        brief = self.c.brief("normal")
        self.assertEqual(brief["current_chapter"]["id"], "projection")
        self.assertIn(brief["current_chapter"]["title"], brief["chapter_text"])
        self.assertFalse(brief["skill"]["checks"])
        result = f.Session(self.c).tools.call("inspect_learning", {"skill":"kernel"})
        self.assertEqual(result["observations"][-1]["evidence"], "Needed a hint about rank.")
        tutor = f.Session(self.c).tutor.instructions
        for phrase in ("deep, lasting mastery", "### Mathematics", "project_instructions",
                       "reconstructs the key reasoning", "lasting reference", "weakest link"):
            self.assertIn(phrase, tutor)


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
        responses = iter([turn(s), turn(s, "Let's compare coefficients.", evidence(),
                           ("update_plan",dict(focus="kernel", next_step="Compare coefficients."))),
                          turn(s, "Discuss the fitted vector."), turn(s)])
        with patch.object(s.tutor, "ask", side_effect=lambda payload:next(responses)(payload)) as ask:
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
            self.assertEqual(ask.call_args.args[0]["last_handoff"], self.c.events[0]["resume"])
        with self.assertRaises(ValueError):
            s.run(dict(action="turn", version="stale"))

    def test_cannot_grade_speech_or_skip_to_final(self):
        self.c.record(reply(phase="final"))
        self.assertNotIn("phase", self.c.events[-1])
        self.c.skills["normal"]["modality"] = "speech"
        self.c.record(reply("Second", recall=True))
        self.assertEqual(self.c.events[-1]["outcome"], "discussion")
        self.assertEqual(self.c.snapshot()["mastery"]["points"], 0)

    def test_editor_interval_and_undo_after_restart(self):
        s = f.Session(self.c,interval=8)
        old = self.c.sources["projection"]
        revised = old + "\nA clarifying example.\n"
        def plan(payload,writer,w):
            w.call("propose_revision",dict(chapters=["projection"],summary="Add an example."))
            return "I recommend adding an example."
        with patch("editor.draft",side_effect=plan) as edit:
            for i in range(8):
                self.c.record(reply(str(i), recall=True, goal_updates=[change("score", points=4)] if i == 3 else []))
                s.editor.schedule("normal")
                if i < 7:
                    edit.assert_not_called()
            s.editor.worker.join(5)
            self.assertEqual(self.c.sources["projection"],old)
            edit.assert_called_once()
        with patch("editor.draft",side_effect=staged(key="projection",latex=revised,summary="Added example.")), \
                patch("textbook.compile_pdf",return_value=b"%PDF"), \
                patch("textbook.review_pdf",return_value=(b"%PDF",[1])):
            s.editor.schedule("normal",manual=True,mode="implement",revision=s.editor.revision())
            s.editor.worker.join(5)
            self.assertEqual(self.c.sources["projection"],revised)
            again = f.Session(f.Course("calc"))
            again.editor.decide("undo", again.editor.status()["revision"])
            self.assertEqual(again.c.sources["projection"], old)
            self.assertEqual(again.c.snapshot()["mastery"]["points"], 4)
            self.assertEqual(len(again.c.events), 8)

    def test_symbol_font_control_codes_do_not_break_pdf_review(self):
        raw = b'<doc><page height="840"><word xMin="5" xMax="20" yMin="50" yMax="65">\x01</word></page></doc>'
        with patch("textbook.subprocess.run") as poppler:
            poppler.return_value.stdout = raw
            words = book.pdf_words(b"example")
            self.assertEqual(words[0][1:], (1, 5, 775, 20, 790))

    def test_review_accumulates_until_approval_and_keeps_undo(self):
        s = f.Session(self.c, interval=1)
        initial = self.c.sources.copy()
        def marks(name, meta, notes, sources, clean, baseline):
            return (b"marked", [4, 6]) if baseline else (clean, [])
        with patch("textbook.compile_pdf", return_value=b"clean"), patch("textbook.review_pdf", side_effect=marks):
            for key, addition in [("projection","First"), ("projection","Second"), ("coefficients","Third")]:
                self.c.record(reply(book_topic=key))
                with patch("editor.draft", side_effect=staged(key=key,latex=self.c.sources[key]+addition+"\n",summary=addition)):
                    s.editor.schedule("normal",manual=True,chapter=key)
                    s.editor.worker.join(5)
                    s.editor.decide("accept",s.editor.revision())
                self.assertEqual(s.editor.output.read_bytes(), b"marked")
                self.assertEqual(s.editor.baseline[key], initial[key])
            again = f.Session(f.Course("calc"))
            state = again.editor.status()
            self.assertEqual(set(state["unreviewed"]), {"projection", "coefficients"})
            self.assertTrue(all(t in state["changes"] for t in ["First", "Second", "Third"]))
            self.assertEqual(again.editor.pdf(), b"marked")
            with self.assertRaises(ValueError):
                again.editor.decide("approve-book", "stale")
            before = again.c.sources.copy()
            result = again.run(dict(action="approve-book", revision=state["revision"], version=again.generation))
            self.assertFalse(result["book"]["unreviewed"] or result["book"]["pages"])
            self.assertEqual(again.c.sources, before)
            self.assertEqual(again.editor.output.read_bytes(), b"clean")
            self.assertEqual(again.editor.pdf(), b"clean")
            self.assertTrue(result["book"]["undo"])
            self.assertFalse(f.Session(f.Course("calc")).editor.baseline)

    def test_undo_and_draft_review_preserve_other_chapters(self):
        s = f.Session(self.c, interval=1)
        with patch("textbook.compile_pdf", return_value=b"clean"), patch("textbook.review_pdf", return_value=(b"review",[4])):
            for key in ("projection","coefficients"):
                self.c.record(reply(book_topic=key))
                with patch("editor.draft",side_effect=staged(key=key,latex=self.c.sources[key]+"New.\n",summary="Edit")):
                    s.editor.schedule("normal",manual=True,chapter=key)
                    s.editor.worker.join(5)
                    s.editor.decide("accept",s.editor.revision())
            s.editor.decide("undo", s.editor.status()["revision"])
            self.assertEqual(list(s.editor.baseline), ["projection"])
            for action in ("discard","accept"):
                with patch("editor.draft",side_effect=staged(latex=self.c.sources["coefficients"]+"More.\n",summary="Edit")):
                    s.editor.schedule("normal", manual=True, chapter="coefficients")
                    s.editor.worker.join(5)
                self.assertEqual(s.editor.pdf(True), b"review")
                s.editor.decide(action, s.editor.status()["revision"])
                wanted = ["projection"] if action=="discard" else ["projection","coefficients"]
                self.assertEqual(list(s.editor.baseline), wanted)

    def test_editor_conflict_and_compile_failure(self):
        s = f.Session(self.c)
        old = self.c.sources["projection"]
        with patch("editor.draft", side_effect=staged(key="projection",latex=old+"More.", summary="Change.")):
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

    def test_diagnostic_seeds_one_score_without_inventing_checks(self):
        prior = dict(focus="kernel", resume="Discuss two predictors.",
                     scores={"normal": dict(level=4, evidence="Previously solved."),
                             "kernel": dict(level=0, evidence="Still open.")})
        (self.folder/"prior.json").write_text(f.encode(prior))
        course = f.Course("calc")
        state = course.snapshot()
        self.assertEqual(state["pick"], "kernel")
        m = state["mastery"]
        self.assertEqual((m["points"], m["maximum"], m["assessed"], m["total"], m["goals"]), (4, 5, 1, 4, 0))
        normal = state["stats"]["normal"]
        self.assertFalse(normal["ready"])
        self.assertEqual(normal["checks"], [])
        brief = course.brief("kernel")
        self.assertEqual(brief["mastery"], m)
        self.assertEqual(brief["areas"][0]["level"], 4)
        self.assertNotIn("increase_limit", str(brief))
        self.assertFalse(course.events)
        course.record(reply(focus="fitted", outcome="discussion"))
        again = f.Session(f.Course("calc"))
        self.assertEqual(again.focus, "fitted")
        self.assertEqual(again.c.snapshot()["pick"], "fitted")
        self.assertEqual(again.c.snapshot()["resume"], "Try varying a coordinate.")
        again.c.record(reply(outcome="missed"))
        self.assertEqual(again.c.snapshot()["mastery"]["points"], 4)
        again.c.record(reply(outcome="discussion", goal_updates=[change("score", points=2)]))
        updated = f.Course("calc").snapshot()
        self.assertEqual(updated["updates"][-1]["changes"][0]["before"], "4/5")
        self.assertEqual(updated["prior"], prior)
        self.assertEqual(updated["mastery"]["points"], 2)
        self.assertEqual(updated["mastery"]["maximum"], 5)
        self.assertFalse(updated["stats"]["normal"]["ready"])

    def test_diagnostic_replacement_and_reset_survive_reload(self):
        prior = dict(focus="normal", resume="Check geometry.",
                     scores={"normal": dict(level=3, evidence="Solved with help."),
                             "fitted": dict(level=2, evidence="Followed proof.")})
        (self.folder/"prior.json").write_text(f.encode(prior))
        (self.folder/"skill-map.json").write_text(f.encode({"Projection": ["normal", "fitted", "kernel"]}))
        course = f.Course("calc")
        self.assertEqual(course.snapshot()["areas"][0]["level"],0)
        self.assertEqual(len(course.snapshot()["stats"]["normal"]["diagnostic"]),2)
        course.record(reply("Fresh argument",goal_updates=[change("score",points=4)]))
        state = f.Course("calc").snapshot()
        self.assertEqual(state["mastery"]["points"],4)
        self.assertEqual(state["mastery"]["maximum"],5)
        self.assertNotIn("fitted",state["stats"])
        course.record(reply(outcome="discussion",goal_updates=[change("score","normal",points=0)]))
        state = f.Course("calc").snapshot()
        self.assertEqual(state["mastery"]["assessed"],0)
        self.assertEqual(len(state["stats"]["normal"]["checks"]),1)
        self.assertEqual(len(state["stats"]["normal"]["judgments"]),2)

    def test_unassessed_and_archived_items_do_not_change_denominator(self):
        self.assertEqual(self.c.snapshot()["mastery"]["maximum"], 0)
        prior = dict(focus="normal", resume="Review.", scores={"predict": dict(level=3, evidence="Help.")})
        (self.folder/"prior.json").write_text(f.encode(prior))
        course = f.Course("calc")
        for action, expected in [("archive", (0, 0)), ("restore", (3, 5))]:
            course.record(reply(outcome="discussion", goal_updates=[change(action, "predict")]))
            m = f.Course("calc").snapshot()["mastery"]
            self.assertEqual((m["points"], m["maximum"]), expected)

    def test_only_a_tutor_decision_moves_points(self):
        self.c.record(reply("Fit one", recall=True))
        self.c.record(reply("Fit two"))
        self.assertEqual(self.c.snapshot()["stats"]["normal"]["level"], 0)
        decision = ("update_skill", dict(skill="normal", points=4, evidence="Two independent proofs."))
        s = f.Session(self.c, interval=0)
        with patch.object(s.tutor, "ask", side_effect=turn(s, "Two independent proofs.",decision)) as ask:
            data = s.run(dict(action="goals", version=s.generation))
        self.assertTrue(ask.call_args.args[0]["review_goals"])
        self.assertEqual(len(ask.call_args.args[0]["review"]["normal"]["observations"]), 2)
        self.assertEqual(data["messages"][-1][2][0]["after"], "4/5")
        self.assertEqual(data["state"]["mastery"]["points"], 4)
        self.assertEqual(len(data["state"]["stats"]["normal"]["checks"]), 2)
        self.assertEqual(self.c.events[-1]["outcome"], "discussion")
        self.c.record(reply("Another", outcome="missed", review=True))
        self.assertEqual(self.c.snapshot()["mastery"]["points"], 4)
        self.c.record(reply(outcome="discussion", goal_updates=[change("score", "normal", points=3)]))
        self.assertEqual(f.Course("calc").snapshot()["mastery"]["points"], 3)

    def test_discussion_and_opening_never_award_points(self):
        s = f.Session(self.c, interval=0)
        def opening(payload):
            with self.assertRaises(ValueError):
                s.tools.call("update_skill",dict(skill="normal",points=5,evidence="Unsupported"))
            return "Let's explore."
        with patch.object(s.tutor, "ask", side_effect=opening):
            s.run(dict(action="start", version=s.generation))
        self.assertEqual(len(self.c.events), 0)
        with self.assertRaisesRegex(ValueError, "reason"):
            self.c.record(reply(outcome="discussion", goal_updates=[change("score", points=5, reason="")]))
        self.assertEqual(self.c.snapshot()["mastery"]["points"], 0)
        with patch.object(s.tutor, "ask", return_value="The plan looks good."):
            result = s.run(dict(action="goals", version=s.generation))
        self.assertEqual(result["messages"][-1][2], [])
        self.assertEqual(result["state"]["updates"], [])

    def test_tutor_can_adapt_plan_and_keep_evidence(self):
        s = f.Session(self.c, interval=0)
        add = change("add", "contrast", label="Compare two solutions", chapter="projection", target=4)
        update = ("update_goal", {k:v for k,v in add.items() if k in ("action","id","label","chapter","reason")})
        with patch.object(s.tutor, "ask", side_effect=turn(s, "Compare solutions.",update)) as ask:
            data = s.run(dict(action="turn", text="I'm confusing two ideas.", version=s.generation))
        self.assertFalse(ask.call_args.args[0]["review_goals"])
        self.assertEqual(data["state"]["mastery"]["total"], 5)
        self.assertEqual(data["messages"][-1][2][0]["reason"], add["reason"])
        self.c.record(reply(skill="contrast", focus="contrast", goal_updates=[
            dict(add, action="revise", target=5, label="Contrast distinct solutions", needs=["normal"])]))
        self.c.record(reply(outcome="discussion", goal_updates=[change("archive", "contrast")]))
        loaded = f.Course("calc")
        self.assertNotIn("contrast", loaded.snapshot()["stats"])
        self.assertIn("contrast", [s["id"] for s in loaded.brief("normal")["archived"]])
        loaded.record(reply(outcome="discussion", goal_updates=[change("restore", "contrast")]))
        state = f.Course("calc").snapshot()
        self.assertEqual(loaded.skills["contrast"]["label"],"Contrast distinct solutions")
        self.assertEqual(len(state["stats"]["contrast"]["checks"]), 1)
        self.assertEqual(len(state["updates"]), 4)

    def test_invalid_batch_and_external_edits(self):
        config = self.c.config.read_bytes()
        add = change("add", "contrast", label="Compare two fits", chapter="projection", target=4)
        for bad in [dict(add, id="loop", needs=["loop"]), dict(add, id="bad", chapter="invalid"),
                    change("archive", "unknown"), change("score", points=6)]:
            with self.assertRaises(ValueError):
                self.c.record(reply(goal_updates=[add, bad]))
            self.assertEqual(self.c.config.read_bytes(), config)
            self.assertEqual(self.c.events, [])
        self.c.config.write_text(f.encode({**self.c.meta, "goal": "My new goal"}))
        with self.assertRaisesRegex(ValueError, "changed on disk"):
            self.c.record(reply(goal_updates=[add]))
        self.assertIn("My new goal", self.c.config.read_text())

    def test_main_goal_updates_pdf(self):
        s = f.Session(self.c, interval=0)
        goal = change("course", "", label="Distinguish unique fits from unique coefficients.")
        update = ("update_goal",dict(action="course",label=goal["label"],reason=goal["reason"]))
        with patch.object(s.tutor, "ask", side_effect=turn(s, "New objective.",update)), \
                patch("textbook.compile_pdf", return_value=b"%PDFnew"):
            result = s.run(dict(action="turn", text="Change my objective.", version=s.generation))
        self.assertEqual(result["state"]["meta"]["goal"], goal["label"])
        self.assertEqual(f.Course("calc").meta["goal"], goal["label"])
        self.assertEqual(s.editor.pdf(), b"%PDFnew")
        self.assertEqual((self.folder/"book.pdf").read_bytes(), b"%PDFnew")


    def test_editor_reads_recent_exchange_without_persisting_chat(self):
        s = f.Session(self.c, interval=2)
        responses = iter([turn(s, "Compare the two directions.", ("request_book_revision",
                          dict(chapter="projection",mode="suggest",suggestion="Clarify direction."))),
                          turn(s, "How would you choose the scale?")])
        with patch.object(s.tutor, "ask", side_effect=lambda payload: next(responses)(payload)), \
                patch("editor.draft", side_effect=staged(latex="", summary="Already clear.")) as edit:
            for question in ("What is a direction?", "Why compare the scales?"):
                s.run(dict(action="turn", text=question, version=s.generation))
            s.editor.worker.join(5)
            payload = edit.call_args.args[0]
            self.assertEqual(payload["conversation"][0]["learner"], "What is a direction?")
            self.assertEqual(payload["conversation"][1]["tutor"], "How would you choose the scale?")
            self.assertIn("coefficients", payload["outline"])
            self.assertNotIn("What is a direction?", self.c.log.read_text())
            s.run(dict(action="reset", version=s.generation))
            self.assertEqual(s.conversation, [])
            self.assertEqual(len(payload["conversation"]), 2)

    def test_edit_from_chat_has_no_assessment_or_automatic_apply(self):
        session = f.Session(self.c, interval=0)
        old = self.c.sources["coefficients"]
        proposed = dict(latex=old + "\nAn example.\n", summary="Added a transition.")
        for action in ("edit", "turn"):
            request = ("request_book_revision", dict(chapter="coefficients", mode="draft",
                                                      suggestion="Clarify this transition."))
            with patch.object(session.tutor, "ask", side_effect=turn(session, "Let's revise it.",request)), \
                    patch("editor.draft", side_effect=staged(**proposed)) as draft, \
                    patch("textbook.compile_pdf", return_value=b"%PDF"):
                session.run(dict(action=action, text="Improve the transition.", chapter="coefficients",
                                 version=session.generation))
                session.editor.worker.join(5)
                payload = draft.call_args.args[0]
                self.assertEqual(payload["edit_request"], "Improve the transition.")
                self.assertEqual(payload["key"], "coefficients")
                self.assertEqual(self.c.sources["coefficients"], old)
                self.assertFalse(self.c.events)
                self.assertEqual(session.editor.status()["proposal"]["key"], "coefficients")
                session.editor.decide("discard", session.editor.status()["revision"])
        with self.assertRaises(ValueError):
            session.run(dict(action="edit", text="A change", chapter="unknown", version=session.generation))

    def test_session_model_selection_keeps_thread_and_validates_options(self):
        from codex_session import model_options
        session = f.Session(self.c)
        session.tutor.models = model_options([dict(model="example", serviceTiers=[
            dict(id="priority", name="Fast")], supportedReasoningEfforts=[dict(reasoningEffort="high")])])
        session.tutor.thread = "current"
        for speed in ("priority", "default"):
            result = session.run(dict(action="configure", model="example", effort="high",
                                      speed=speed, version=session.generation))
            self.assertEqual(result["speed"], speed)
            self.assertEqual(session.tutor.thread, "current")
            with patch.object(session.tutor, "_request", return_value={"reply": "Hello"}) as ask:
                session.tutor.ask({}, {"reply": "string"})
                self.assertEqual(ask.call_args.args[1]["serviceTierForTurn"], speed)
        with self.assertRaises(ValueError):
            session.tutor.configure("example", "high", "unsupported")
        self.assertFalse(self.c.events)

    def test_display_math_has_scroll_container(self):
        output = f.render(r"Inline \(h\) and \[D F(f)[h]\]")
        self.assertEqual(output.count('class="equation"'), 1)
        self.assertIn('</math></span>', output)
        self.assertIn('<math display="inline">', output)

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
