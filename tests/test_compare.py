import json
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import compare
import project_memory as memory


def _make_image(
    path: Path,
    size: tuple[int, int] = (100, 100),
    color: tuple[int, int, int] = (30, 40, 60),
    rects: list[tuple[tuple[int, int, int, int], tuple[int, int, int]]] | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    if rects:
        draw = ImageDraw.Draw(img)
        for box, fill in rects:
            draw.rectangle(box, fill=fill)
    fmt = "JPEG" if path.suffix.lower() in {".jpg", ".jpeg"} else "PNG"
    img.save(path, fmt)
    return path


class CompareImagesTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)

    def tearDown(self):
        self._temp.cleanup()

    def test_identical_images_score_zero(self):
        ref = _make_image(self.root / "ref.png", (100, 100), (20, 30, 40))
        cand = _make_image(self.root / "cand.png", (100, 100), (20, 30, 40))
        out = self.root / "out"

        result = compare.compare_images(ref, cand, out)

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["changed_pixels"], 0)
        self.assertEqual(result["total_pixels"], 10000)
        self.assertTrue(Path(result["diff_png"]).is_file())
        self.assertTrue(Path(result["side_by_side_png"]).is_file())

    def test_different_images_produce_positive_score_and_outputs(self):
        ref = _make_image(self.root / "ref.png", (100, 100), (20, 30, 40))
        # Draw a 20x20 block below the status bar (y from 20 to 39) -> 400 pixels = 4.0%
        cand = _make_image(
            self.root / "cand.png",
            (100, 100),
            (20, 30, 40),
            rects=[((10, 20, 29, 39), (220, 220, 220))],
        )
        out = self.root / "out"

        result = compare.compare_images(ref, cand, out)

        self.assertGreater(result["score"], 0.0)
        self.assertEqual(result["changed_pixels"], 400)
        self.assertEqual(result["score"], 4.0)
        diff_path = Path(result["diff_png"])
        sbs_path = Path(result["side_by_side_png"])
        self.assertEqual(diff_path.name, "diff.png")
        self.assertEqual(sbs_path.name, "side-by-side.png")
        self.assertTrue(diff_path.is_file())
        self.assertTrue(sbs_path.is_file())

        with Image.open(diff_path) as diff_img:
            self.assertEqual(diff_img.size, (100, 100))
            self.assertEqual(diff_img.getpixel((15, 25)), (255, 0, 0))
        with Image.open(sbs_path) as sbs_img:
            self.assertGreater(sbs_img.width, 200)
            self.assertGreater(sbs_img.height, 100)

    def test_resizes_candidate_to_reference_size(self):
        ref = _make_image(self.root / "ref.png", (80, 100), (50, 60, 70))
        cand = _make_image(self.root / "cand.png", (160, 200), (50, 60, 70))

        result = compare.compare_images(ref, cand, self.root / "out")

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["total_pixels"], 8000)

    def test_status_bar_only_difference_ignored_when_cropped(self):
        ref = _make_image(self.root / "ref.png", (100, 100), (20, 30, 40))
        # Top 4% of 100px is rows 0..3.
        cand = _make_image(
            self.root / "cand.png",
            (100, 100),
            (20, 30, 40),
            rects=[((0, 0, 99, 3), (250, 250, 250))],
        )

        cropped = compare.compare_images(ref, cand, self.root / "cropped", crop_status_bar=True)
        uncropped = compare.compare_images(ref, cand, self.root / "uncropped", crop_status_bar=False)

        self.assertEqual(cropped["score"], 0.0)
        self.assertEqual(cropped["changed_pixels"], 0)
        self.assertGreater(uncropped["score"], 0.0)
        self.assertEqual(uncropped["changed_pixels"], 400)


class BaselineAndCompareBuildTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.workspace = memory.new_project(self.root, "StarrNote")

    def tearDown(self):
        self._temp.cleanup()

    def test_approve_baseline_uses_latest_build_and_logs_decision(self):
        build1 = self.workspace / "builds" / "build-1" / "evidence"
        build2 = self.workspace / "builds" / "build-2" / "evidence" / "tablet-landscape"
        _make_image(build1 / "notes-editor.png", (100, 100), (10, 10, 10))
        latest_shot = _make_image(build2 / "notes-editor.png", (100, 100), (40, 80, 120))

        result = compare.approve_baseline(self.workspace, "Notes Editor")

        baseline_path = self.workspace / memory.PROJECT / "baselines" / "notes-editor.png"
        self.assertEqual(result["screen"], "Notes Editor")
        self.assertEqual(Path(result["baseline"]), baseline_path.resolve())
        self.assertTrue(baseline_path.is_file())
        self.assertEqual(baseline_path.read_bytes(), latest_shot.read_bytes())

        decisions = [
            json.loads(line)
            for line in (self.workspace / memory.PROJECT / memory.DECISIONS).read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(decisions[-1]["action"], "baseline")
        self.assertEqual(decisions[-1]["record"]["slug"], "notes-editor")

    def test_compare_build_flags_baseline_regressions(self):
        # Add a target reference for Home
        target_ref = _make_image(self.root / "home_target.png", (100, 100), (25, 35, 45))
        memory.add_reference(self.workspace, target_ref, screen="Home", role="target")

        # Build 1 produces clean screenshots and approves baselines for Home and Notes
        b1 = self.workspace / "builds" / "build-1"
        _make_image(b1 / "evidence" / "home.png", (100, 100), (25, 35, 45))
        _make_image(b1 / "evidence" / "notes.png", (100, 100), (60, 70, 80))
        compare.approve_baseline(self.workspace, "Home", build_dir=b1)
        compare.approve_baseline(self.workspace, "Notes", build_dir=b1)

        # Build 2 keeps Home matching baseline, but introduces a large regression on Notes (25% diff)
        b2 = self.workspace / "builds" / "build-2"
        _make_image(b2 / "evidence" / "home.png", (100, 100), (25, 35, 45))
        _make_image(
            b2 / "evidence" / "notes.png",
            (100, 100),
            (60, 70, 80),
            rects=[((0, 20, 49, 69), (240, 20, 20))],
        )

        result = compare.compare_build(self.workspace)

        compare_md = Path(result["compare_md"])
        compare_json = Path(result["compare_json"])
        self.assertTrue(compare_md.is_file())
        self.assertTrue(compare_json.is_file())
        self.assertEqual(len(result["pairs"]), 3)  # target home + baseline home + baseline notes
        self.assertEqual(len(result["regressions"]), 1)
        self.assertEqual(result["regressions"][0]["slug"], "notes")
        self.assertGreater(result["regressions"][0]["score"], 2.0)

        payload = json.loads(compare_json.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["regressions"]), 1)
        md_text = compare_md.read_text(encoding="utf-8")
        self.assertIn("REGRESSION", md_text)
        self.assertIn("notes", md_text)

    def test_numeric_build_dir_beats_newer_mtime_in_build_0001(self):
        target_ref = _make_image(self.root / "home_target.png", (100, 100), (25, 35, 45))
        memory.add_reference(self.workspace, target_ref, screen="Home", role="target")

        b1 = self.workspace / "builds" / "build-0001"
        b2 = self.workspace / "builds" / "build-0002"
        _make_image(b1 / "evidence" / "home.png", (100, 100), (200, 10, 10))
        _make_image(b2 / "evidence" / "home.png", (100, 100), (25, 35, 45))

        # Make build-0001 strictly newer by mtime than build-0002.
        os.utime(b2, (1_700_000_000, 1_700_000_000))
        os.utime(b1, (1_800_000_000, 1_800_000_000))

        result = compare.compare_build(self.workspace)
        payload = json.loads(Path(result["compare_json"]).read_text(encoding="utf-8"))
        self.assertEqual(Path(payload["build_dir"]), b2.resolve())
        self.assertEqual(len(result["pairs"]), 1)
        self.assertEqual(result["pairs"][0]["score"], 0.0)

        baseline = compare.approve_baseline(self.workspace, "Home")
        self.assertTrue(Path(baseline["baseline"]).is_file())

    def test_compare_build_matches_jpg_evidence(self):
        target_ref = _make_image(self.root / "home_target.png", (100, 100), (25, 35, 45))
        memory.add_reference(self.workspace, target_ref, screen="Home", role="target")

        b1 = self.workspace / "builds" / "build-0001"
        jpg_ev = _make_image(b1 / "evidence" / "home.jpg", (100, 100), (25, 35, 45))

        result = compare.compare_build(self.workspace)
        self.assertEqual(len(result["pairs"]), 1)
        self.assertEqual(Path(result["pairs"][0]["candidate"]), jpg_ev.resolve())
        self.assertLess(result["pairs"][0]["score"], 2.0)


class WriteParityTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.workspace = memory.new_project(self.root, "StarrNote")

    def tearDown(self):
        self._temp.cleanup()

    def test_write_parity_computes_done_partial_missing_and_wont_do(self):
        memory.upsert_screen(self.workspace, "Home")
        memory.upsert_screen(self.workspace, "Notes")
        memory.upsert_screen(self.workspace, "Settings")
        memory.upsert_screen(self.workspace, "Legacy Sync")

        req_home = memory.add_requirement(self.workspace, "Home", "app opens", "loaded", "shows notebooks")
        req_notes_ok = memory.add_requirement(self.workspace, "Notes", "note open", "draw", "ink appears")
        req_notes_todo = memory.add_requirement(self.workspace, "Notes", "note open", "export", "writes pdf")
        req_settings = memory.add_requirement(self.workspace, "Settings", "open", "toggle", "saved")
        req_legacy = memory.add_requirement(self.workspace, "Legacy Sync", "sync", "tap", "synced")

        req_path = self.workspace / memory.PROJECT / memory.REQUIREMENTS
        reqs = memory.read_list(req_path)
        for req in reqs:
            if req["id"] in {req_home["id"], req_notes_ok["id"]}:
                req["status"] = "passed"
            elif req["id"] == req_notes_todo["id"]:
                req["status"] = "failed"
            elif req["id"] == req_settings["id"]:
                req["status"] = "not-run"
            elif req["id"] == req_legacy["id"]:
                req["status"] = "won't do"
        memory.write_list(req_path, reqs)

        discovery_path = self.workspace / memory.PROJECT / "discovery.json"
        discovery_path.write_text(
            json.dumps({
                "name": "StarrNote",
                "features": ["PDF Annotation"],
                "gradle": {"activities": ["MainActivity", "NotesActivity"]},
                "gaps": ["Missing PDF Annotation test scenario"],
            }),
            encoding="utf-8",
        )

        parity_path = compare.write_parity(self.workspace)

        self.assertEqual(parity_path, (self.workspace / memory.PROJECT / "parity.md").resolve())
        self.assertTrue(parity_path.is_file())
        content = parity_path.read_text(encoding="utf-8")
        self.assertIn("| Home | screen | done |", content)
        self.assertIn("| Notes | screen | partial |", content)
        self.assertIn("| Settings | screen | missing |", content)
        self.assertIn("| Legacy Sync | screen | won't do |", content)
        self.assertIn("| PDF Annotation | discovery | missing |", content)
        self.assertIn("MainActivity", content)
        self.assertIn("Missing PDF Annotation test scenario", content)


if __name__ == "__main__":
    unittest.main()
