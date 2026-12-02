import tkinter as tk
import unittest

import app
from ui_motion import GradientRule, HeroMotionCanvas, ShimmerBar, StatusPulse, _blend


class UiMotionTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def test_color_blend_clamps_bounds(self):
        self.assertEqual(_blend("#000000", "#ffffff", 0.0), "#000000")
        self.assertEqual(_blend("#000000", "#ffffff", 1.0), "#ffffff")
        self.assertEqual(_blend("#000000", "#ffffff", -0.5), "#000000")
        self.assertEqual(_blend("#000000", "#ffffff", 2.0), "#ffffff")

    def test_animation_widgets_tick_and_cleanup(self):
        rule = GradientRule(self.root, height=2)
        pulse = StatusPulse(self.root, size=14)
        bar = ShimmerBar(self.root, width=120, height=6)
        hero = HeroMotionCanvas(self.root, width=300, height=240)
        for widget in (rule, pulse, bar, hero):
            widget.pack()

        self.assertEqual(pulse.state, "ready")
        pulse.set_state("busy")
        self.assertEqual(pulse.state, "busy")
        pulse.set_state("unknown")
        self.assertEqual(pulse.state, "ready")

        self.assertFalse(bar.running)
        bar.start()
        self.assertTrue(bar.running)
        bar.step()
        bar.stop()
        self.assertFalse(bar.running)

        hero.set_hover(True)
        hero.set_busy(True)
        hero.step()
        rule.step()
        pulse.step()
        self.root.update()

        self.assertGreater(len(hero.find_all()), 10)
        self.assertGreater(len(rule.find_all()), 10)
        self.assertGreater(len(pulse.find_all()), 1)

        hero.destroy()
        self.assertIsNone(hero._job)

    def test_redesigned_app_initializes_with_motion_and_preserves_contracts(self):
        ui = app.App(self.root)
        self.root.update()
        self.assertIsInstance(ui.header_rule, GradientRule)
        self.assertIsInstance(ui.status_pulse, StatusPulse)
        self.assertIsInstance(ui.shimmer, ShimmerBar)
        self.assertIsInstance(ui.hero_motion, HeroMotionCanvas)
        self.assertIsNotNone(ui.logo)
        self.assertEqual(ui.drop_enter(None), "copy")
        self.assertTrue(ui.hero_motion._hover)
        ui.drop_leave(None)
        self.assertFalse(ui.hero_motion._hover)
        for attr in ("source", "output", "companions", "online", "drop",
                     "inspect_button", "native_button", "build_button",
                     "result_button", "report_button", "review", "console", "status"):
            self.assertTrue(hasattr(ui, attr), f"Missing required App attribute: {attr}")


if __name__ == "__main__":
    unittest.main()
