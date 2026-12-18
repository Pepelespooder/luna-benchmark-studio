"""FairKit input regressions from lewisdoesstuff, Luna Studio PR #14 (4b5442f)."""

import sys
import unittest
import zipfile
from unittest import mock

import bench_core as core


class BundledFairkitTests(unittest.TestCase):
    def load_bundled_fairkit(self):
        import importlib.util
        with zipfile.ZipFile(core.BUNDLE) as bundle:
            source = bundle.read("activity-bench-kit/universal/universal_fairkit.py").decode("utf-8")
        spec = importlib.util.spec_from_loader("bundled_universal_fairkit", loader=None)
        module = importlib.util.module_from_spec(spec)
        # The kit exits at import when psutil is missing; the input helpers don't use it.
        with mock.patch.dict(sys.modules, {"psutil": mock.MagicMock()}):
            exec(compile(source, "universal_fairkit.py", "exec"), module.__dict__)
        return module

    def test_fairkit_enter_tap_holds_key_between_press_and_release(self):
        fairkit = self.load_bundled_fairkit()
        calls = []

        class Controller:
            def press(self, key):
                calls.append(("press", key))

            def release(self, key):
                calls.append(("release", key))

        sentinel = object()
        with mock.patch.object(fairkit, "key_object", return_value=sentinel), \
                mock.patch.object(fairkit.time, "sleep", side_effect=lambda s: calls.append(("sleep", s))):
            fairkit.send_input_event("pynput", Controller(), {"key": "enter", "action": "tap"})
            fairkit.send_input_event("pynput", Controller(), {"key": "enter", "action": "tap", "hold_seconds": 0.3})
            fairkit.send_input_event("pynput", Controller(), {"key": "enter", "action": "down"})
            fairkit.send_input_event("pynput", Controller(), {"key": "enter", "action": "up"})
        self.assertEqual(calls, [
            ("press", sentinel), ("sleep", 0.15), ("release", sentinel),
            ("press", sentinel), ("sleep", 0.3), ("release", sentinel),
            ("press", sentinel),
            ("release", sentinel),
        ])

    def test_fairkit_ydotool_tap_passes_hold_as_key_delay(self):
        fairkit = self.load_bundled_fairkit()
        with mock.patch.object(fairkit.subprocess, "run") as run:
            fairkit.send_input_event("ydotool", None, {"key": "enter", "action": "tap"})
            fairkit.send_input_event("ydotool", None, {"key": "enter", "action": "tap", "hold_seconds": 0.1})
            fairkit.send_input_event("ydotool", None, {"key": "enter", "action": "down"})
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands, [
            ["ydotool", "key", "-d", "150", "28:1", "28:0"],
            ["ydotool", "key", "-d", "100", "28:1", "28:0"],
            ["ydotool", "key", "28:1"],
        ])
