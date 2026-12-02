"""Lightweight Canvas-based UI animations for SecondBuild desktop windows."""

from __future__ import annotations

import math
import tkinter as tk

from ui_style import ACCENT, ACCENT_ALT, BG, DANGER, EDGE, HERO, INSET, MUTED, SUCCESS, TEXT, WARN


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def _blend(first: str, second: str, amount: float) -> str:
    t = max(0.0, min(1.0, amount))
    r1, g1, b1 = _hex_to_rgb(first)
    r2, g2, b2 = _hex_to_rgb(second)
    return f"#{int(r1 + (r2 - r1) * t):02x}{int(g1 + (g2 - g1) * t):02x}{int(b1 + (b2 - b1) * t):02x}"


class _AnimatedCanvas(tk.Canvas):
    """Base Canvas widget that cleanly cancels scheduled animation frames on destroy."""

    def __init__(self, master, *, interval_ms: int = 40, **kwargs):
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("borderwidth", 0)
        super().__init__(master, **kwargs)
        self._interval_ms = interval_ms
        self._job: str | None = None
        self._alive = True
        self._phase = 0.0
        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event):
        if event.widget is self:
            self._alive = False
            self.stop_animation()

    def start_animation(self):
        if self._alive and self._job is None:
            self._schedule()

    def stop_animation(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _schedule(self):
        if not self._alive:
            return
        try:
            self._job = self.after(self._interval_ms, self._tick)
        except tk.TclError:
            self._job = None

    def _tick(self):
        self._job = None
        if not self._alive:
            return
        try:
            if not self.winfo_exists():
                self._alive = False
                return
            self.step()
        except tk.TclError:
            self._alive = False
            return
        self._schedule()

    def step(self):
        raise NotImplementedError


class GradientRule(_AnimatedCanvas):
    """Subtle 2px animated cyan-to-violet accent rail under headers."""

    def __init__(self, master, *, height: int = 2, background: str = BG):
        super().__init__(master, height=height, background=background, interval_ms=45)
        self._segments = 24
        self.bind("<Configure>", lambda _e: self._draw(), add="+")
        self.start_animation()

    def step(self):
        self._phase = (self._phase + 0.035) % 1.0
        self._draw()

    def _draw(self):
        width = max(self.winfo_width(), 240)
        height = max(self.winfo_height(), 2)
        self.delete("all")
        step_w = width / self._segments
        for i in range(self._segments):
            pos = i / self._segments
            wave = 0.5 + 0.5 * math.sin((pos - self._phase) * 2.0 * math.pi)
            color = _blend(EDGE, _blend(ACCENT, ACCENT_ALT, pos), 0.25 + 0.75 * wave)
            x0 = int(i * step_w)
            x1 = int((i + 1) * step_w) + 1
            self.create_rectangle(x0, 0, x1, height, fill=color, outline="")


class StatusPulse(_AnimatedCanvas):
    """Breathing status indicator dot for ready / busy / success / error states."""

    STATE_COLORS = {
        "ready": SUCCESS,
        "busy": ACCENT,
        "success": SUCCESS,
        "warn": WARN,
        "error": DANGER,
    }

    def __init__(self, master, *, size: int = 14, background: str = BG):
        super().__init__(master, width=size, height=size, background=background, interval_ms=45)
        self._size = size
        self._bg = background
        self._state = "ready"
        self._draw()
        self.start_animation()

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str):
        self._state = state if state in self.STATE_COLORS else "ready"
        self._draw()

    def step(self):
        speed = 0.16 if self._state == "busy" else 0.06
        self._phase = (self._phase + speed) % (2.0 * math.pi)
        self._draw()

    def _draw(self):
        self.delete("all")
        color = self.STATE_COLORS.get(self._state, SUCCESS)
        center = self._size / 2.0
        pulse = 0.5 + 0.5 * math.sin(self._phase)
        halo_r = 3.2 + pulse * (center - 3.6)
        halo_color = _blend(self._bg, color, 0.22 + 0.35 * (1.0 - pulse))
        self.create_oval(center - halo_r, center - halo_r,
                         center + halo_r, center + halo_r,
                         fill=halo_color, outline="")
        core_r = 2.8 if self._state != "busy" else 2.5 + 0.7 * pulse
        self.create_oval(center - core_r, center - core_r,
                         center + core_r, center + core_r,
                         fill=color, outline="")


class ShimmerBar(_AnimatedCanvas):
    """Smooth neon gradient progress bar used during active operations."""

    def __init__(self, master, *, width: int = 148, height: int = 6, background: str = BG):
        super().__init__(master, width=width, height=height, background=background, interval_ms=32)
        self._running = False
        self._bar_h = height
        self.bind("<Configure>", lambda _e: self._draw(), add="+")
        self._draw()

    @property
    def running(self) -> bool:
        return self._running

    def start(self, _interval: int = 32):
        self._running = True
        self.start_animation()
        self._draw()

    def stop(self):
        self._running = False
        self.stop_animation()
        self._draw()

    def step(self):
        self._phase = (self._phase + 0.04) % 1.0
        self._draw()

    def _draw(self):
        width = max(self.winfo_width(), int(self.cget("width")))
        height = max(self.winfo_height(), self._bar_h)
        self.delete("all")
        self.create_rectangle(0, 0, width, height, fill=EDGE, outline="")
        if not self._running:
            return
        band = max(36, int(width * 0.42))
        travel = width + band
        start_x = int(self._phase * travel) - band
        slices = 12
        slice_w = band / slices
        for i in range(slices):
            t = i / max(1, slices - 1)
            intensity = math.sin(t * math.pi)
            glow = _blend(ACCENT, ACCENT_ALT, t)
            color = _blend(EDGE, glow, intensity)
            x0 = max(0, int(start_x + i * slice_w))
            x1 = min(width, int(start_x + (i + 1) * slice_w) + 1)
            if x1 > x0:
                self.create_rectangle(x0, 0, x1, height, fill=color, outline="")


class HeroMotionCanvas(_AnimatedCanvas):
    """Animated blueprint pipeline illustration for the SecondBuild Home hero card."""

    NODES = (
        ("INPUT", "APK · Link · URL", ACCENT),
        ("FULL VIEW", "Screens · Rules", ACCENT_ALT),
        ("BUILD", "Test & Verify", SUCCESS),
    )

    def __init__(self, master, *, width: int = 330, height: int = 250, background: str = HERO):
        super().__init__(master, width=width, height=height, background=background, interval_ms=36)
        self._bg = background
        self._hover = False
        self._busy = False
        self._draw()
        self.start_animation()

    def set_hover(self, active: bool):
        self._hover = bool(active)
        self._draw()

    def set_busy(self, busy: bool):
        self._busy = bool(busy)
        self._draw()

    def step(self):
        speed = 0.055 if (self._hover or self._busy) else 0.025
        self._phase = (self._phase + speed) % (2.0 * math.pi)
        self._draw()

    def _draw(self):
        w = max(self.winfo_width(), int(self.cget("width")))
        h = max(self.winfo_height(), int(self.cget("height")))
        self.delete("all")

        # Subtle blueprint grid dots
        grid_color = _blend(self._bg, EDGE, 0.55 if self._hover else 0.32)
        for gx in range(18, w - 10, 26):
            for gy in range(18, h - 10, 26):
                self.create_oval(gx - 1, gy - 1, gx + 1, gy + 1, fill=grid_color, outline="")

        # Orbiting background prism ring
        cx, cy = w * 0.52, h * 0.50
        ring_r = min(w, h) * 0.37
        ring_color = _blend(EDGE, ACCENT if self._hover else ACCENT_ALT, 0.45 if self._hover else 0.25)
        self.create_oval(cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r,
                         outline=ring_color, width=1, dash=(4, 6))

        # Orbiting sparks
        for idx, base_color in enumerate((ACCENT, ACCENT_ALT, SUCCESS)):
            angle = self._phase + idx * (2.0 * math.pi / 3.0)
            ox = cx + math.cos(angle) * ring_r
            oy = cy + math.sin(angle) * ring_r
            glow = _blend(self._bg, base_color, 0.45)
            self.create_oval(ox - 5, oy - 5, ox + 5, oy + 5, fill=glow, outline="")
            self.create_oval(ox - 2.5, oy - 2.5, ox + 2.5, oy + 2.5, fill=base_color, outline="")

        # 3-stage vertical pipeline cards with flowing packets
        card_w = min(210, w - 54)
        card_h = 46
        x0 = (w - card_w) / 2.0
        ys = (26.0, (h - card_h) / 2.0, h - card_h - 26.0)
        mid_x = x0 + card_w / 2.0

        # Connecting rails + traveling packets
        for idx in range(2):
            y_start = ys[idx] + card_h
            y_end = ys[idx + 1]
            self.create_line(mid_x, y_start, mid_x, y_end, fill=EDGE, width=2)
            t = ((self._phase / (2.0 * math.pi)) + idx * 0.45) % 1.0
            py = y_start + (y_end - y_start) * t
            pkt_color = ACCENT if idx == 0 else SUCCESS
            self.create_oval(mid_x - 5, py - 5, mid_x + 5, py + 5,
                             fill=_blend(self._bg, pkt_color, 0.45), outline="")
            self.create_oval(mid_x - 2.5, py - 2.5, mid_x + 2.5, py + 2.5,
                             fill=pkt_color, outline="")

        # Stage cards
        for idx, ((title, subtitle, accent), y0) in enumerate(zip(self.NODES, ys)):
            pulse = 0.5 + 0.5 * math.sin(self._phase - idx * 1.1)
            border = _blend(EDGE, accent, 0.65 if self._hover else (0.28 + 0.42 * pulse))
            fill = _blend(INSET, accent, 0.08 if self._hover else 0.04 * pulse)
            self.create_rectangle(x0, y0, x0 + card_w, y0 + card_h, fill=fill, outline=border, width=1.5)
            # Left accent bar
            self.create_rectangle(x0, y0, x0 + 4, y0 + card_h, fill=accent, outline="")
            # Indicator dot
            dot_x = x0 + card_w - 16
            dot_y = y0 + card_h / 2.0
            dot_c = _blend(EDGE, accent, 0.45 + 0.55 * pulse)
            self.create_oval(dot_x - 3.5, dot_y - 3.5, dot_x + 3.5, dot_y + 3.5, fill=dot_c, outline="")
            # Labels
            self.create_text(x0 + 16, y0 + 15, text=title, anchor="w",
                             fill=accent, font=("Segoe UI Semibold", 8))
            self.create_text(x0 + 16, y0 + 32, text=subtitle, anchor="w",
                             fill=TEXT, font=("Segoe UI", 9))
