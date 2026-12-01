import json
import os
import tempfile
import unittest
from pathlib import Path

import project_memory as memory
from workbench import WorkbenchError, Workspace, build


class Base(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.workspace = memory.new_project(self.root, "StarrNote")

    def tearDown(self):
        self._temporary.cleanup()

    def decisions(self):
        path = self.workspace / memory.PROJECT / memory.DECISIONS
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class ProjectWorkspace(Base):
    def test_new_project_layout(self):
        folder = self.workspace / memory.PROJECT
        for name in (memory.PREFERENCES, memory.REQUIREMENTS, memory.SCREENS):
            self.assertEqual(memory.read_list(folder / name), [])
        self.assertEqual(memory.read_list(folder / memory.REFERENCES / memory.REFERENCE_INDEX), [])
        self.assertTrue((folder / memory.DECISIONS).is_file())
        info = json.loads((self.workspace / "workspace.json").read_text(encoding="utf-8"))
        self.assertEqual(info["kind"], "project")
        self.assertEqual(info["name"], "StarrNote")
        self.assertFalse(info["rebuildable"])
        self.assertTrue(self.workspace.name.startswith("starrnote-project-"))

    def test_new_project_links_source_in_place(self):
        source = self.root / "StarNote"
        source.mkdir()
        workspace = memory.new_project(self.root, "StarrNote", source)
        info = json.loads((workspace / "workspace.json").read_text(encoding="utf-8"))
        self.assertEqual(info["source"], str(source.resolve()))

    def test_new_project_rejects_missing_source(self):
        with self.assertRaises(FileNotFoundError):
            memory.new_project(self.root, "X", self.root / "missing")

    def test_init_is_idempotent_and_keeps_data(self):
        memory.add_preference(self.workspace, "Launch offline")
        memory.init_project(self.workspace)
        self.assertEqual(len(memory.list_preferences(self.workspace)), 1)

    def test_init_requires_existing_folder(self):
        with self.assertRaises(ValueError):
            memory.init_project(self.root / "nope")

    def test_project_dir_requires_memory(self):
        with self.assertRaises(ValueError):
            memory.project_dir(self.root)

    def test_workspace_load_accepts_project_and_build_refuses(self):
        workspace = Workspace.load(self.workspace)
        self.assertEqual(workspace.kind, "project")
        with self.assertRaises(WorkbenchError) as raised:
            build(workspace, lambda text: None)
        self.assertIn("project workspace", str(raised.exception))


class Preferences(Base):
    def test_add_preference_normalizes_and_logs(self):
        record = memory.add_preference(self.workspace, "  Pen settings   follow me into every note ")
        self.assertEqual(record["rule"], "Pen settings follow me into every note")
        self.assertEqual(record["scope"], "global")
        self.assertEqual(record["id"], "pen-settings-follow-me-into-every-note")
        self.assertEqual(self.decisions()[-1]["action"], "preference")

    def test_duplicate_rule_text_gets_unique_id(self):
        first = memory.add_preference(self.workspace, "Launch offline")
        second = memory.add_preference(self.workspace, "Launch offline", "device:tablet")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["id"], "launch-offline-2")

    def test_rejects_bad_scope_and_empty_rule(self):
        with self.assertRaises(ValueError):
            memory.add_preference(self.workspace, "Rule", "everywhere")
        with self.assertRaises(ValueError):
            memory.add_preference(self.workspace, "Rule", "device:watch")
        with self.assertRaises(ValueError):
            memory.add_preference(self.workspace, "   ")

    def test_list_filters_by_scope(self):
        memory.add_preference(self.workspace, "Launch offline")
        memory.add_preference(self.workspace, "Weekly planners start Saturday", "screen:Planner")
        memory.add_preference(self.workspace, "Snap pages vertically", "screen:Notes")
        memory.add_preference(self.workspace, "Right-side tool rail", "device:tablet")
        notes = [item["rule"] for item in memory.list_preferences(self.workspace, screen="notes")]
        self.assertEqual(notes, ["Launch offline", "Snap pages vertically", "Right-side tool rail"])
        phone = [item["rule"] for item in memory.list_preferences(self.workspace, device="phone")]
        self.assertNotIn("Right-side tool rail", phone)
        self.assertEqual(len(memory.list_preferences(self.workspace)), 4)


class References(Base):
    def make_file(self, name="shot.png", data=b"\x89PNG fake"):
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_add_reference_copies_and_indexes(self):
        source = self.make_file()
        record = memory.add_reference(self.workspace, source, "Notes", "target",
                                      device="tablet", orientation="landscape",
                                      note="Tool rail on the right")
        self.assertEqual(record["id"], "notes-target")
        self.assertEqual(record["file"], "references/notes-target.png")
        copied = self.workspace / memory.PROJECT / record["file"]
        self.assertEqual(copied.read_bytes(), source.read_bytes())
        self.assertEqual(len(record["sha256"]), 64)
        self.assertEqual(memory.list_references(self.workspace, screen="notes")[0]["id"],
                         "notes-target")
        self.assertEqual(self.decisions()[-1]["action"], "reference")

    def test_second_reference_same_screen_role_gets_new_id(self):
        memory.add_reference(self.workspace, self.make_file(), "Notes", "target")
        second = memory.add_reference(self.workspace, self.make_file("b.jpg"), "Notes", "target")
        self.assertEqual(second["id"], "notes-target-2")
        self.assertEqual(second["file"], "references/notes-target-2.jpg")

    def test_rejects_bad_inputs(self):
        source = self.make_file()
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, self.make_file("a.exe"), "Notes", "target")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "Notes", "goal")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "Notes", "target", device="watch")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "Notes", "target", orientation="flat")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "  ", "target")
        with self.assertRaises(FileNotFoundError):
            memory.add_reference(self.workspace, self.root / "missing.png", "Notes", "target")


class Requirements(Base):
    def test_add_requirement(self):
        record = memory.add_requirement(
            self.workspace, "Notes", "Notes > Continuous vertical, 2+ pages",
            "drag up half a page and release", "both pages remain visible",
            devices=("emulator", "physical", "emulator"), scenario="scenarios/notes-halfway.json")
        self.assertEqual(record["id"], "notes-both-pages-remain-visible")
        self.assertEqual(record["devices"], ["emulator", "physical"])
        self.assertEqual(record["status"], "not-run")
        self.assertEqual(memory.list_requirements(self.workspace, screen="NOTES")[0]["id"],
                         record["id"])
        self.assertEqual(memory.list_requirements(self.workspace, screen="Books"), [])

    def test_requirement_needs_all_parts_and_valid_devices(self):
        with self.assertRaises(ValueError) as raised:
            memory.add_requirement(self.workspace, "Notes", "", "drag", "")
        self.assertIn("given", str(raised.exception))
        self.assertIn("then", str(raised.exception))
        with self.assertRaises(ValueError):
            memory.add_requirement(self.workspace, "Notes", "a", "b", "c", devices=("tablet",))

    def test_whitespace_scenario_becomes_none(self):
        record = memory.add_requirement(self.workspace, "Notes", "a", "b", "c", scenario="   \t ")
        self.assertIsNone(record["scenario"])
        self.assertIsNone(memory.list_requirements(self.workspace)[0]["scenario"])
        self.assertIn(record["id"], memory.project_status(self.workspace)["requirements_without_scenario"])

        trimmed = memory.add_requirement(
            self.workspace, "Notes", "a", "b", "d", scenario="  scenarios/notes.json  "
        )
        self.assertEqual(trimmed["scenario"], "scenarios/notes.json")


class Screens(Base):
    def test_upsert_merges_without_duplicates(self):
        memory.upsert_screen(self.workspace, "Notes", controls=["Pen: opens pen settings"],
                             questions=["Should the rail hide while writing?"])
        screen = memory.upsert_screen(self.workspace, "notes",
                                      controls=["Pen: opens pen settings", "Eraser: erases"])
        self.assertEqual(screen["name"], "Notes")
        self.assertEqual(screen["controls"], ["Pen: opens pen settings", "Eraser: erases"])
        self.assertEqual(len(memory.list_screens(self.workspace)), 1)

    def test_answer_question_moves_it(self):
        memory.upsert_screen(self.workspace, "Notes", questions=["Hide rail while writing?"])
        screen = memory.answer_question(self.workspace, "notes", "Hide rail while writing?",
                                        "Yes, keep only undo and pen")
        self.assertEqual(screen["questions"], [])
        self.assertEqual(screen["answered"][0]["answer"], "Yes, keep only undo and pen")
        self.assertEqual(self.decisions()[-1]["action"], "answer")

    def test_answer_unknown_question_raises(self):
        memory.upsert_screen(self.workspace, "Notes")
        with self.assertRaises(ValueError):
            memory.answer_question(self.workspace, "Notes", "Nope?", "x")
        with self.assertRaises(ValueError):
            memory.answer_question(self.workspace, "Books", "Nope?", "x")


class Status(Base):
    def test_status_summarizes_gaps(self):
        shot = self.root / "t.png"
        shot.write_bytes(b"x")
        memory.upsert_screen(self.workspace, "Notes", questions=["Hide rail?"])
        memory.upsert_screen(self.workspace, "Library")
        memory.add_reference(self.workspace, shot, "Notes", "target")
        memory.add_preference(self.workspace, "Launch offline")
        memory.add_requirement(self.workspace, "Notes", "a", "b", "c")
        (self.workspace / "builds" / "build-0001").mkdir(parents=True)
        status = memory.project_status(self.workspace)
        self.assertEqual(status["kind"], "project")
        self.assertEqual(status["name"], "StarrNote")
        self.assertEqual(status["counts"], {"preferences": 1, "requirements": 1,
                                            "references": 1, "screens": 2})
        self.assertEqual(status["screens_without_target_reference"], ["Library"])
        self.assertEqual(status["requirements_without_scenario"], ["notes-c"])
        self.assertEqual(status["requirements_by_status"], {"not-run": 1})
        self.assertEqual(status["open_questions"], [{"screen": "Notes", "question": "Hide rail?"}])
        self.assertEqual(status["last_decision"]["action"], "requirement")
        self.assertTrue(status["last_build"].endswith("build-0001"))

    def test_status_on_empty_project(self):
        status = memory.project_status(self.workspace)
        self.assertIsNone(status["last_decision"])
        self.assertIsNone(status["last_build"])

    def test_status_ignores_blank_decision_lines_and_orders_builds_numerically(self):
        memory.add_preference(self.workspace, "Launch offline")
        decisions_path = self.workspace / memory.PROJECT / memory.DECISIONS
        decisions_path.write_text(decisions_path.read_text(encoding="utf-8") + "\n   \n\t\n", encoding="utf-8")
        b1 = self.workspace / "builds" / "build-0001"
        b2 = self.workspace / "builds" / "build-0002"
        b10 = self.workspace / "builds" / "build-0010"
        legacy = self.workspace / "builds" / "build-deadbeef"
        for path in (b1, b2, b10, legacy):
            path.mkdir(parents=True)
        os.utime(legacy, (2_100_000_000, 2_100_000_000))
        os.utime(b1, (2_000_000_000, 2_000_000_000))
        os.utime(b2, (1_500_000_000, 1_500_000_000))
        os.utime(b10, (1_000_000_000, 1_000_000_000))
        status = memory.project_status(self.workspace)
        self.assertEqual(status["last_decision"]["action"], "preference")
        self.assertTrue(status["last_build"].endswith("build-0010"))

        decisions_path.write_text("  \n\n", encoding="utf-8")
        self.assertIsNone(memory.project_status(self.workspace)["last_decision"])


if __name__ == "__main__":
    unittest.main()
