from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import bg_clicker as m


def _make_chain_target() -> m.TargetInfo:
    chain = (
        m.WindowNode(hwnd=300, title="Canvas", class_name="RenderWin", client_x=10, client_y=20),
        m.WindowNode(hwnd=200, title="Mid", class_name="Panel", client_x=30, client_y=40),
        m.WindowNode(hwnd=100, title="App", class_name="MainFrame", client_x=50, client_y=60),
    )
    return m.TargetInfo(
        hwnd=300,
        title="Canvas",
        class_name="RenderWin",
        client_x=10,
        client_y=20,
        root_hwnd=100,
        root_title="App",
        root_class_name="MainFrame",
        root_client_x=50,
        root_client_y=60,
        screen_x=500,
        screen_y=400,
        pid=1234,
        chain=chain,
        chain_index=0,
    )


class TestWin32Helpers(unittest.TestCase):
    def test_make_lparam_standard_and_negative(self) -> None:
        self.assertEqual(m.make_lparam(120, 340), (340 << 16) | 120)
        packed = m.make_lparam(-5, -10)
        self.assertEqual(packed & 0xFFFF, (-5) & 0xFFFF)
        self.assertEqual((packed >> 16) & 0xFFFF, (-10) & 0xFFFF)

    def test_format_vk_name(self) -> None:
        self.assertEqual(m.format_vk_name(m.VK_F7), "F7")
        self.assertEqual(m.format_vk_name(m.VK_F8), "F8")
        self.assertEqual(m.format_vk_name(ord("A")), "A")
        self.assertEqual(m.format_vk_name(0x61), "Num1")
        self.assertEqual(m.format_vk_name(0xEE), "VK_EE")


class TestTargetInfoChain(unittest.TestCase):
    def test_multilevel_cycle_wraps_around(self) -> None:
        t0 = _make_chain_target()
        self.assertEqual(t0.level_count, 3)
        self.assertEqual(t0.active_hwnd, 300)
        self.assertEqual((t0.active_x, t0.active_y), (10, 20))
        self.assertEqual(t0.level_label, "[Tầng 1/3 ⇄]")
        self.assertFalse(t0.is_at_root)

        t1 = t0.next_level()
        self.assertEqual(t1.active_hwnd, 200)
        self.assertEqual((t1.active_x, t1.active_y), (30, 40))
        self.assertEqual(t1.level_label, "[Tầng 2/3 ⇄]")
        self.assertFalse(t1.is_at_root)

        t2 = t1.next_level()
        self.assertEqual(t2.active_hwnd, 100)
        self.assertEqual((t2.active_x, t2.active_y), (50, 60))
        self.assertEqual(t2.level_label, "[Root 3/3 ⇄]")
        self.assertTrue(t2.is_at_root)

        t3 = t2.next_level()
        self.assertEqual(t3.active_hwnd, 300)
        self.assertEqual(t3.level_label, "[Tầng 1/3 ⇄]")

    def test_two_level_labels(self) -> None:
        chain = (
            m.WindowNode(hwnd=20, title="Child", class_name="C", client_x=1, client_y=2),
            m.WindowNode(hwnd=10, title="Root", class_name="R", client_x=3, client_y=4),
        )
        t = m.TargetInfo(
            hwnd=20,
            title="Child",
            class_name="C",
            client_x=1,
            client_y=2,
            root_hwnd=10,
            root_title="Root",
            root_class_name="R",
            root_client_x=3,
            root_client_y=4,
            screen_x=10,
            screen_y=20,
            pid=99,
            chain=chain,
            chain_index=0,
        )
        self.assertEqual(t.level_label, "[Child ⇄]")
        self.assertEqual(t.next_level().level_label, "[Root ⇄]")


class TestConfigPersistence(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "config.json"
            original = m.AppConfig(
                interval_ms=250,
                jitter_enabled=True,
                jitter_ms=30,
                hold_ms=45,
                click_button="right",
                send_mousemove=False,
                simulate_active=True,
                auto_pick_on_start=False,
                topmost=False,
                pick_vk=0x78,  # F9
                toggle_vk=0x79,  # F10
                window_x=120,
                window_y=240,
            )
            m.save_config(original, path)
            loaded = m.load_config(path)
            self.assertEqual(loaded, original)

    def test_clamps_and_sanitizes_invalid_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                """{
                    "interval_ms": 1,
                    "jitter_ms": -50,
                    "hold_ms": 9999,
                    "click_button": "invalid",
                    "pick_vk": 118,
                    "toggle_vk": 118,
                    "window_x": "bad"
                }""",
                encoding="utf-8",
            )
            loaded = m.load_config(path)
            self.assertEqual(loaded.interval_ms, m.MIN_INTERVAL_MS)
            self.assertEqual(loaded.jitter_ms, 0)
            self.assertEqual(loaded.hold_ms, m.MAX_HOLD_MS)
            self.assertEqual(loaded.click_button, "left")
            self.assertEqual((loaded.pick_vk, loaded.toggle_vk), (m.VK_F7, m.VK_F8))
            self.assertIsNone(loaded.window_x)

    def test_malformed_json_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(m.load_config(path), m.AppConfig())


class TestPostBackgroundClick(unittest.TestCase):
    def _record_messages(self, click_button: str = "left", simulate_active: bool = False):
        posted: list[tuple[int, int, int, int]] = []

        def fake_post(hwnd, msg, wparam, lparam):
            posted.append((hwnd, msg, wparam, lparam))
            return 1

        with (
            patch.object(m.user32, "PostMessageW", side_effect=fake_post),
            patch.object(m, "is_window_valid", return_value=True),
            patch.object(m, "_wait_or_sleep", return_value=False),
        ):
            ok, reason = m.post_background_click(
                300,
                15,
                25,
                send_mousemove=True,
                simulate_active=simulate_active,
                root_hwnd=100,
                hold_ms=20,
                click_button=click_button,
            )
        return ok, reason, posted

    def test_left_click_sequence(self) -> None:
        ok, reason, posted = self._record_messages("left")
        self.assertTrue(ok)
        self.assertIsNone(reason)
        msgs = [item[1] for item in posted]
        self.assertEqual(
            msgs,
            [m.WM_MOUSEMOVE, m.WM_SETCURSOR, m.WM_SETCURSOR, m.WM_LBUTTONDOWN, m.WM_LBUTTONUP],
        )

    def test_right_click_sequence(self) -> None:
        ok, reason, posted = self._record_messages("right")
        self.assertTrue(ok)
        self.assertIsNone(reason)
        msgs = [item[1] for item in posted]
        self.assertEqual(
            msgs,
            [m.WM_MOUSEMOVE, m.WM_SETCURSOR, m.WM_SETCURSOR, m.WM_RBUTTONDOWN, m.WM_RBUTTONUP],
        )

    def test_double_click_sequence(self) -> None:
        ok, reason, posted = self._record_messages("double")
        self.assertTrue(ok)
        self.assertIsNone(reason)
        msgs = [item[1] for item in posted]
        self.assertIn(m.WM_LBUTTONDOWN, msgs)
        self.assertIn(m.WM_LBUTTONDBLCLK, msgs)
        self.assertEqual(msgs.count(m.WM_LBUTTONUP), 2)

    def test_simulate_active_posts_activate_and_setfocus(self) -> None:
        ok, reason, posted = self._record_messages("left", simulate_active=True)
        self.assertTrue(ok)
        self.assertIsNone(reason)
        msgs = [item[1] for item in posted]
        self.assertIn(m.WM_ACTIVATE, msgs)
        self.assertIn(m.WM_MOUSEACTIVATE, msgs)
        self.assertIn(m.WM_SETFOCUS, msgs)

    def test_releases_button_even_when_stopped_during_hold(self) -> None:
        posted: list[int] = []
        stop_event = threading.Event()

        def fake_post(_hwnd, msg, _wp, _lp):
            posted.append(msg)
            if msg == m.WM_LBUTTONDOWN:
                stop_event.set()
            return 1

        with (
            patch.object(m.user32, "PostMessageW", side_effect=fake_post),
            patch.object(m, "is_window_valid", return_value=True),
        ):
            ok, reason = m.post_background_click(
                300,
                10,
                10,
                stop_event=stop_event,
                send_mousemove=False,
                hold_ms=50,
            )
        self.assertTrue(ok)
        self.assertIsNone(reason)
        self.assertEqual(posted, [m.WM_LBUTTONDOWN, m.WM_LBUTTONUP])


class TestBackgroundClickEngine(unittest.TestCase):
    def test_forwards_hold_and_button_and_counts_clicks(self) -> None:
        engine = m.BackgroundClickEngine()
        target = _make_chain_target()
        calls: list[tuple[int, str]] = []
        done = threading.Event()
        reasons: list[str] = []

        def fake_click(*_args, **kwargs):
            calls.append((kwargs["hold_ms"], kwargs["click_button"]))
            if len(calls) >= 2:
                engine.stop()
            return True, None

        def on_stopped(reason: str) -> None:
            reasons.append(reason)
            done.set()

        with (
            patch.object(m, "is_window_valid", return_value=True),
            patch.object(m, "post_background_click", side_effect=fake_click),
        ):
            started = engine.start(
                target=target,
                interval_ms=20,
                jitter_enabled=False,
                jitter_ms=0,
                send_mousemove=True,
                simulate_active=False,
                on_stopped=on_stopped,
                hold_ms=33,
                click_button="right",
            )
            self.assertTrue(started)
            self.assertTrue(done.wait(timeout=2.0))

        self.assertEqual(calls, [(33, "right"), (33, "right")])
        self.assertEqual(engine.click_count, 2)
        self.assertEqual(reasons, ["manual"])
        engine.reset_click_count()
        self.assertEqual(engine.click_count, 0)

    def test_stops_with_access_denied_and_closed_reasons(self) -> None:
        target = _make_chain_target()
        for err_reason in ("access_denied", "closed"):
            engine = m.BackgroundClickEngine()
            done = threading.Event()
            got: list[str] = []

            def on_stopped(reason: str, store=got, ev=done) -> None:
                store.append(reason)
                ev.set()

            with (
                patch.object(m, "is_window_valid", return_value=True),
                patch.object(m, "post_background_click", return_value=(False, err_reason)),
            ):
                self.assertTrue(
                    engine.start(
                        target=target,
                        interval_ms=25,
                        jitter_enabled=False,
                        jitter_ms=0,
                        send_mousemove=True,
                        simulate_active=False,
                        on_stopped=on_stopped,
                    )
                )
                self.assertTrue(done.wait(timeout=2.0))

            self.assertEqual(got, [err_reason])
            self.assertFalse(engine.is_running)


if __name__ == "__main__":
    unittest.main()
