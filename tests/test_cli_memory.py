import json
import tempfile
import unittest
from pathlib import Path

from tests.test_cli import run_cli


def ok(*args):
    result = run_cli(*args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class MemoryCli(unittest.TestCase):
    def test_full_memory_round_trip(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "StarNote"
            source.mkdir()
            workspace = ok("project", "new", "--name", "StarrNote", "--output", root,
                           "--source", source)["workspace"]
            ok("pref", "add", workspace, "Launch offline")
            ok("pref", "add", workspace, "Weekly planners start Saturday",
               "--scope", "screen:Planner")
            planner = ok("pref", "list", workspace, "--screen", "Planner")["preferences"]
            self.assertEqual(len(planner), 2)
            shot = root / "notes.png"
            shot.write_bytes(b"png")
            reference = ok("ref", "add", workspace, shot, "--screen", "Notes", "--role", "target",
                           "--device", "tablet", "--orientation", "landscape")
            self.assertEqual(reference["file"], "references/notes-target.png")
            ok("req", "add", workspace, "--screen", "Notes", "--given", "Continuous vertical",
               "--when", "drag half a page and release", "--then", "both pages stay visible",
               "--device", "emulator", "--device", "physical")
            ok("screen", "add", workspace, "Notes", "--control", "Pen: opens pen settings",
               "--question", "Hide rail while writing?")
            ok("screen", "answer", workspace, "Notes", "Hide rail while writing?", "Yes")
            status = ok("project", "status", workspace)
            self.assertEqual(status["counts"], {"preferences": 2, "requirements": 1,
                                                "references": 1, "screens": 1})
            self.assertEqual(status["open_questions"], [])
            self.assertEqual(status["source"], str(source.resolve()))

    def test_errors_exit_1_with_message(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = ok("project", "new", "--name", "X", "--output", temporary)["workspace"]
            result = run_cli("pref", "add", workspace, "Rule", "--scope", "everywhere")
            self.assertEqual(result.returncode, 1)
            self.assertIn("SecondBuild: Scope must be", result.stderr)
            missing = run_cli("pref", "list", temporary)
            self.assertEqual(missing.returncode, 1)
            self.assertIn("Run project init first", missing.stderr)


if __name__ == "__main__":
    unittest.main()
