"""State-repair tests: a corrupt projects.json must not brick startup.

Covers bench_core's quarantining state loader (corrupt/non-dict saves are
copied to a timestamped .bak and a fresh state starts instead), the
normalize_state repair pass (missing project keys filled, active index
clamped, user keys preserved), and the benchdesk load path end to end.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_core as core
from benchdesk import Studio


def backups(data):
    return sorted(Path(data).glob("projects.json.bak*"))


def full_project(**overrides):
    project = {key: copy.deepcopy(value) for key, value in core.PROJECT_DEFAULTS.items()}
    project.update({"name": "My kit", "root": "/kits/my-kit", "mode": "activity"})
    project.update(overrides)
    return project


class StateRepairTests(unittest.TestCase):
    def test_corrupt_json_quarantined_and_fresh_state_starts(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "projects.json"
            path.write_bytes(b"{not valid json")
            with mock.patch.object(core, "DATA", data):
                state = core.initial_state()
            self.assertIsInstance(state, dict)
            self.assertEqual(len(state["projects"]), 1)
            self.assertEqual(state["active"], 0)
            for key in ("name", "root", "mode"):
                self.assertIn(key, state["projects"][0])
            found = backups(data)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].read_bytes(), b"{not valid json")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["projects"],
                             state["projects"])

    def test_non_dict_top_level_quarantined(self):
        for payload in (b"[1, 2, 3]", b'"a string"'):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as directory:
                data = Path(directory)
                (data / "projects.json").write_bytes(payload)
                with mock.patch.object(core, "DATA", data):
                    state = core.initial_state()
                self.assertIsInstance(state, dict)
                self.assertEqual(len(state["projects"]), 1)
                found = backups(data)
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0].read_bytes(), payload)

    def test_non_dict_number_save_treated_as_no_save(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            (data / "projects.json").write_bytes(b"42")
            with mock.patch.object(core, "DATA", data):
                self.assertIsNone(core.read_saved_state())
            found = backups(data)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].read_bytes(), b"42")

    def test_missing_file_starts_fresh_without_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            with mock.patch.object(core, "DATA", data):
                state = core.initial_state()
            self.assertIsInstance(state, dict)
            self.assertEqual(len(state["projects"]), 1)
            self.assertEqual(backups(data), [])
            self.assertTrue((data / "projects.json").is_file())

    def test_empty_file_is_no_save_without_backup(self):
        for payload in (b"", b"  \n\t "):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as directory:
                data = Path(directory)
                (data / "projects.json").write_bytes(payload)
                with mock.patch.object(core, "DATA", data):
                    self.assertIsNone(core.read_saved_state())
                self.assertEqual(backups(data), [])

    def test_unreadable_file_starts_fresh(self):
        # chmod(0) cannot make a file unreadable to its owner on Windows
        # (the ACL grants the owner access whatever the mode bits say),
        # and root bypasses mode bits on POSIX too, so permissions are
        # not a portable way to simulate an unreadable save. Instead the
        # first Path.read_bytes() on projects.json -- the exact read
        # read_saved_state() makes -- raises PermissionError, as a locked
        # or ACL-denied file would. quarantine_state_file() retries the
        # read, preserves the bytes as a .bak, and startup falls back to
        # a fresh state. The mock is permission-independent, so no
        # platform or root skip is needed.
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "projects.json"
            payload = b'{"active": 0, "projects": []}'
            path.write_bytes(payload)
            real_read_bytes = Path.read_bytes
            denied = {"done": False}

            def flaky_read_bytes(self_path):
                if self_path == path and not denied["done"]:
                    denied["done"] = True
                    raise PermissionError("simulated unreadable state file")
                return real_read_bytes(self_path)

            with mock.patch.object(core, "DATA", data), \
                    mock.patch.object(Path, "read_bytes", flaky_read_bytes):
                self.assertIsNone(core.read_saved_state())
                state = core.initial_state()
            self.assertTrue(denied["done"])
            self.assertIsInstance(state, dict)
            self.assertEqual(len(state["projects"]), 1)
            self.assertEqual(state["active"], 0)
            found = backups(data)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].read_bytes(), payload)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["projects"],
                             state["projects"])

    def test_valid_file_loaded_unchanged_without_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "projects.json"
            payload = {
                "active": 0,
                "projects": [full_project(custom_field="keep me")],
                "collector_root": "/kits/my-kit",
                "theme": "Vice City Nights",
                "animate_launcher": True,
                "auto_update": False,
                "update_channel": "prerelease",
                "review_api": "https://example.invalid/api/review",
                "my_unknown_key": {"nested": [1, 2, 3]},
            }
            text = json.dumps(payload, indent=2) + "\n"
            path.write_text(text, encoding="utf-8")
            with mock.patch.object(core, "DATA", data):
                self.assertEqual(core.read_saved_state(), payload)
                self.assertEqual(core.initial_state(), payload)
            self.assertEqual(path.read_text(encoding="utf-8"), text)
            self.assertEqual(backups(data), [])

    def test_missing_project_keys_filled_with_defaults(self):
        state = core.normalize_state({"projects": [{"root": "/kits/a"}], "active": 0})
        project = state["projects"][0]
        self.assertEqual(project["root"], "/kits/a")
        for key in ("name", "mode", "build_dir", "game", "presentmon", "source", "ref",
                    "code", "only", "test_kit", "run_queue", "local_builds"):
            self.assertIn(key, project)
        self.assertEqual(project["run_queue"], [])
        self.assertEqual(project["local_builds"], [])
        self.assertEqual(project["test_kit"], "standard")
        self.assertTrue(project["name"])

    def test_active_clamped_high_and_low(self):
        two = [full_project(name="A"), full_project(name="B")]
        self.assertEqual(core.normalize_state({"projects": copy.deepcopy(two), "active": 99})["active"], 1)
        self.assertEqual(core.normalize_state({"projects": copy.deepcopy(two), "active": -5})["active"], 0)
        self.assertEqual(core.normalize_state({"projects": copy.deepcopy(two)})["active"], 0)
        self.assertEqual(core.normalize_state({"projects": copy.deepcopy(two), "active": "bogus"})["active"], 0)

    def test_no_projects_active_is_minus_one(self):
        self.assertEqual(core.normalize_state({"projects": [], "active": 3})["active"], -1)
        self.assertEqual(core.normalize_state({"projects": "oops", "active": 0})["active"], -1)
        state = core.normalize_state({"active": 2})
        self.assertEqual(state["projects"], [])
        self.assertEqual(state["active"], -1)

    def test_non_dict_project_entries_dropped_and_user_keys_preserved(self):
        state = {
            "projects": [123, full_project(name="Kept"), "junk", None],
            "active": 7,
            "theme": "Macabre",
            "animate_launcher": False,
            "auto_update": True,
            "update_channel": "stable",
            "review_api": "https://example.invalid/api",
            "future_key": "future value",
        }
        result = core.normalize_state(state)
        self.assertEqual([p["name"] for p in result["projects"]], ["Kept"])
        self.assertEqual(result["active"], 0)
        for key in ("theme", "animate_launcher", "auto_update", "update_channel",
                    "review_api", "future_key"):
            self.assertEqual(result[key], state[key])

    def test_wrong_typed_fields_repaired(self):
        project = full_project(run_queue="oops", local_builds=[{"slug": "x"}, 5],
                               test_kit="weird", root=None, name=123)
        result = core.normalize_state({"projects": [project], "active": 0})
        project = result["projects"][0]
        self.assertEqual(project["run_queue"], [])
        self.assertEqual(project["local_builds"], [{"slug": "x"}])
        self.assertEqual(project["test_kit"], "standard")
        self.assertEqual(project["root"], "")
        self.assertEqual(project["name"], "123")

    def test_backup_collisions_never_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "projects.json"
            plain_bak = data / "projects.json.bak"
            plain_bak.write_bytes(b"pre-existing backup")
            payloads = [b"corrupt-one", b"corrupt-two", b"corrupt-three"]
            made = []
            for payload in payloads:
                path.write_bytes(payload)
                backup = core.quarantine_state_file(path)
                self.assertIsNotNone(backup)
                self.assertFalse(path.exists())
                made.append(backup)
            self.assertEqual(len({str(p) for p in made}), 3)
            self.assertEqual(sorted(p.read_bytes() for p in made), sorted(payloads))
            self.assertEqual(plain_bak.read_bytes(), b"pre-existing backup")


class StudioStateRepairTests(unittest.TestCase):
    def test_studio_starts_fresh_from_corrupt_save(self):
        if not os.environ.get("DISPLAY"):
            self.skipTest("needs a display (run under Xvfb)")
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "projects.json"
            path.write_bytes(b"{corrupt!!!")
            with mock.patch.object(core, "DATA", data):
                window = Studio()
                try:
                    self.assertEqual(len(window.state["projects"]), 1)
                    self.assertEqual(window.state["active"], 0)
                    self.assertTrue(window.project["name"])
                finally:
                    window.destroy()
            found = backups(data)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].read_bytes(), b"{corrupt!!!")
            self.assertIsInstance(json.loads(path.read_text(encoding="utf-8")), dict)

    def test_studio_clamps_out_of_range_active(self):
        if not os.environ.get("DISPLAY"):
            self.skipTest("needs a display (run under Xvfb)")
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            kit = data / "kit"
            kit.mkdir()
            core.write_json(kit / "benchkit.json", core.starter_manifest())
            payload = {"animate_launcher": False, "active": 99,
                       "projects": [{"name": "First", "root": str(kit), "mode": "custom"},
                                    {"name": "Second", "root": str(kit), "mode": "custom"}]}
            (data / "projects.json").write_text(json.dumps(payload), encoding="utf-8")
            with mock.patch.object(core, "DATA", data):
                window = Studio()
                try:
                    self.assertEqual(window.state["active"], 1)
                    self.assertEqual(window.project["name"], "Second")
                    self.assertEqual(window.project["mode"], "custom")
                finally:
                    window.destroy()
            self.assertEqual(backups(data), [])


if __name__ == "__main__":
    unittest.main()
