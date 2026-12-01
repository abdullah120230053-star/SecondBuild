import json
import tempfile
import unittest
from pathlib import Path

import interview
import project_memory as memory


class Base(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.source = self.root / "StarNote"
        self.source.mkdir()
        self.workspace = memory.new_project(self.root, "StarrNote", self.source)

    def tearDown(self):
        self._temporary.cleanup()

    def decisions(self):
        path = self.workspace / memory.PROJECT / memory.DECISIONS
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    def interview_data(self):
        path = self.workspace / memory.PROJECT / interview.INTERVIEW
        return json.loads(path.read_text(encoding="utf-8"))


class FixedTopicsAndAnswers(Base):
    def test_empty_project_yields_all_ten_fixed_topics(self):
        qs = interview.questions(self.workspace)
        expected = ("purpose", "screens", "look", "feel", "rules",
                    "device", "behavior", "branding", "risk", "done")
        self.assertEqual([q["topic"] for q in qs], list(expected))
        self.assertEqual([q["id"] for q in qs], list(expected))
        for item in qs:
            self.assertTrue(item["question"])
            self.assertIsInstance(item["options"], list)
            self.assertGreaterEqual(len(item["options"]), 2)
            self.assertIn(item["saves_as"], {"decision", "pref", "screen"})
        self.assertEqual(interview.next_question(self.workspace), qs[0])

    def test_recording_answers_persists_logs_and_removes_topics(self):
        record = interview.record_answer(
            self.workspace, "purpose", "Match StarrNote tablet note-taking core first"
        )
        self.assertEqual(record["id"], "purpose")
        self.assertEqual(record["topic"], "purpose")
        self.assertEqual(record["answer"], "Match StarrNote tablet note-taking core first")
        self.assertIn("question", record)
        self.assertIn("time", record)

        saved = self.interview_data()
        self.assertEqual(saved["purpose"], record)

        last_decision = self.decisions()[-1]
        self.assertEqual(last_decision["action"], "interview")
        self.assertEqual(last_decision["record"]["id"], "purpose")

        remaining_ids = [q["id"] for q in interview.questions(self.workspace)]
        self.assertNotIn("purpose", remaining_ids)
        self.assertEqual(interview.next_question(self.workspace)["id"], "screens")

    def test_rules_topic_adds_global_preference_unless_none_or_skip(self):
        interview.record_answer(self.workspace, "rules", "Keep pen settings synced across notes")
        prefs = memory.list_preferences(self.workspace)
        self.assertEqual(len(prefs), 1)
        self.assertEqual(prefs[0]["scope"], "global")
        self.assertEqual(prefs[0]["rule"], "Keep pen settings synced across notes")

        other = memory.new_project(self.root, "SkipRules")
        interview.record_answer(other, "rules", "none")
        self.assertEqual(memory.list_preferences(other), [])

        another = memory.new_project(self.root, "SkipRules2")
        interview.record_answer(another, "rules", "Skip")
        self.assertEqual(memory.list_preferences(another), [])


class DynamicGapQuestions(Base):
    def test_dynamic_gaps_and_screen_question_resolution_by_index(self):
        shot = self.root / "library.png"
        shot.write_bytes(b"png")
        memory.upsert_screen(
            self.workspace,
            "Notes",
            controls=["Pen: opens pen settings"],
            questions=["Hide rail while writing?", "Snap pages vertically?"],
        )
        memory.upsert_screen(self.workspace, "Library")
        memory.add_reference(self.workspace, shot, "Library", "target")
        req = memory.add_requirement(
            self.workspace, "Notes", "2+ pages", "drag half a page", "both pages stay visible"
        )

        qs = interview.questions(self.workspace)
        ids = [q["id"] for q in qs]
        self.assertIn("screen_question:Notes:0", ids)
        self.assertIn("screen_question:Notes:1", ids)
        self.assertIn("missing_ref:Notes", ids)
        self.assertNotIn("missing_ref:Library", ids)
        self.assertIn(f"missing_scenario:{req['id']}", ids)

        interview.record_answer(self.workspace, "screen_question:Notes:0", "Yes, keep only pen and undo")
        screens = {s["name"]: s for s in memory.list_screens(self.workspace)}
        self.assertEqual(screens["Notes"]["questions"], ["Snap pages vertically?"])
        self.assertEqual(screens["Notes"]["answered"][0]["question"], "Hide rail while writing?")
        self.assertEqual(screens["Notes"]["answered"][0]["answer"], "Yes, keep only pen and undo")

        next_ids = [q["id"] for q in interview.questions(self.workspace)]
        self.assertNotIn("screen_question:Notes:0", next_ids)
        self.assertIn("screen_question:Notes:1", next_ids)

        interview.record_answer(self.workspace, "screen_question:Notes:1", "No, free scroll")
        screens = {s["name"]: s for s in memory.list_screens(self.workspace)}
        self.assertEqual(screens["Notes"]["questions"], [])
        self.assertEqual(len(screens["Notes"]["answered"]), 2)

        interview.record_answer(self.workspace, "missing_ref:Notes", "Will attach tablet shot")
        interview.record_answer(self.workspace, f"missing_scenario:{req['id']}", "Run emulator swipe test")
        for topic in interview.TOPICS:
            interview.record_answer(self.workspace, topic, f"Answer for {topic}")

        self.assertEqual(interview.questions(self.workspace), [])
        self.assertIsNone(interview.next_question(self.workspace))

    def test_screen_question_resolution_by_question_text(self):
        memory.upsert_screen(self.workspace, "Notes", questions=["Hide rail while writing?"])
        interview.record_answer(
            self.workspace,
            "screen_question:Notes:Hide rail while writing?",
            "Keep minimal toolbar",
        )
        screens = {s["name"]: s for s in memory.list_screens(self.workspace)}
        self.assertEqual(screens["Notes"]["questions"], [])
        self.assertEqual(screens["Notes"]["answered"][0]["answer"], "Keep minimal toolbar")
        remaining = [q["id"] for q in interview.questions(self.workspace)]
        self.assertFalse(any(qid.startswith("screen_question:") for qid in remaining))


class FullViewAndApproval(Base):
    def test_write_full_view_and_approval_lifecycle(self):
        self.assertFalse(interview.is_approved(self.workspace))

        memory.upsert_screen(
            self.workspace,
            "Notes",
            controls=["Pen: opens pen settings", "Undo: reverts stroke"],
            questions=["Should zoom lock per page?"],
        )
        memory.answer_question(self.workspace, "Notes", "Should zoom lock per page?", "No, remember last zoom")
        memory.upsert_screen(self.workspace, "Notes", questions=["Auto-hide top bar?"])
        memory.add_preference(self.workspace, "Right-side tool rail", scope="device:tablet")
        memory.add_requirement(
            self.workspace,
            "Notes",
            "Notes > 2+ pages",
            "drag halfway and release",
            "both pages remain visible",
            devices=("emulator", "physical"),
        )
        interview.record_answer(self.workspace, "device", "Pixel Tablet landscape and phone portrait")
        interview.record_answer(self.workspace, "risk", "Low-latency stylus stroke rendering")
        interview.record_answer(self.workspace, "done", "All requirements pass on tablet emulator")

        md_path = interview.write_full_view(self.workspace)
        self.assertEqual(md_path, self.workspace / memory.PROJECT / interview.FULL_VIEW)
        self.assertTrue(md_path.is_file())
        pending_text = md_path.read_text(encoding="utf-8")

        self.assertIn("StarrNote", pending_text)
        self.assertIn(str(self.source.resolve()), pending_text)
        self.assertIn("## Screen Map", pending_text)
        self.assertIn("Pen: opens pen settings", pending_text)
        self.assertIn("Should zoom lock per page? — No, remember last zoom", pending_text)
        self.assertIn("Auto-hide top bar?", pending_text)
        self.assertIn("## Scoped Preferences", pending_text)
        self.assertIn("[device:tablet]", pending_text)
        self.assertIn("Right-side tool rail", pending_text)
        self.assertIn("## Testable Requirements", pending_text)
        self.assertIn("both pages remain visible", pending_text)
        self.assertIn("## Interview Decisions", pending_text)
        self.assertIn("Pixel Tablet landscape and phone portrait", pending_text)
        self.assertIn("Low-latency stylus stroke rendering", pending_text)
        self.assertIn("All requirements pass on tablet emulator", pending_text)
        self.assertIn("PENDING APPROVAL", pending_text)
        self.assertNotIn("Status:** APPROVED", pending_text)

        approval = interview.approve_full_view(self.workspace, note="Ready for riskiest prototype")
        self.assertTrue(approval["approved"])
        self.assertEqual(approval["note"], "Ready for riskiest prototype")
        self.assertIn("time", approval)
        self.assertTrue(interview.is_approved(self.workspace))

        approved_file = self.workspace / memory.PROJECT / interview.FULL_VIEW_APPROVED
        self.assertTrue(approved_file.is_file())
        self.assertEqual(json.loads(approved_file.read_text(encoding="utf-8"))["approved"], True)

        last_decision = self.decisions()[-1]
        self.assertEqual(last_decision["action"], "fullview_approved")
        self.assertEqual(last_decision["record"]["note"], "Ready for riskiest prototype")

        approved_text = md_path.read_text(encoding="utf-8")
        self.assertIn("APPROVED", approved_text)
        self.assertNotIn("PENDING APPROVAL", approved_text)
        self.assertIn("Ready for riskiest prototype", approved_text)

    def test_is_approved_requires_boolean_true(self):
        approved_file = self.workspace / memory.PROJECT / interview.FULL_VIEW_APPROVED
        approved_file.write_text('{"approved": "yes"}', encoding="utf-8")
        self.assertFalse(interview.is_approved(self.workspace))
        approved_file.write_text('{"approved": false}', encoding="utf-8")
        self.assertFalse(interview.is_approved(self.workspace))


if __name__ == "__main__":
    unittest.main()
