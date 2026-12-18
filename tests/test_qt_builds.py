"""Offscreen Qt tests for HomePage (queue engine) and BuildsPage (P2).

HomePage now hosts the hero/specs/run card plus the Run Queue engine
moved from the former BuildsPage (add/remove/move/pause, editor
Apply write-back, SHA prompt once, launch + poll, stop). BuildsPage
is the custom-build page (build command, recent logs, build/open/
verify/import actions). Both are constructed against a stub window
exposing exactly the fixed contract (``state``/``project``/``save``/
``show_page``/``set_status``). Skips cleanly when PySide6 is missing.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
except ImportError:
    QApplication = None

if QApplication is not None:
    import bench_core as core
    from studio_qt import pages_builds, pages_home
    from studio_qt.pages_builds import BuildsPage
    from studio_qt.pages_home import HomePage


class StubWindow:
    """Window stub exposing exactly the fixed contract."""

    def __init__(self, project):
        self.state = {"projects": [project], "active": 0}
        self.project = project
        self.saved = 0
        self.pages = []
        self.statuses = []

    def save(self):
        self.saved += 1

    def show_page(self, name):
        self.pages.append(name)

    def set_status(self, text):
        self.statuses.append(text)

    @property
    def status(self):
        return self.statuses[-1] if self.statuses else ""


class FakeProc:
    """Popen stand-in: poll() replays scripted codes, then sticks."""

    def __init__(self, results):
        self._results = list(results)
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        if self._results:
            self.returncode = self._results.pop(0)
        return self.returncode

    def terminate(self):
        self.terminated = True
        self._results = []
        self.returncode = -15

    def kill(self):
        self.killed = True
        self._results = []
        self.returncode = -9

    def wait(self, timeout=None):
        return self.returncode


def button_by_text(widget, text):
    for button in widget.findChildren(QPushButton):
        if button.text() == text:
            return button
    raise AssertionError(f"button {text!r} not found")


@unittest.skipUnless(QApplication is not None, "PySide6 not installed")
class QtHomeBuildsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.project = {
            "name": "Test Kit",
            "root": str(self.root),
            "mode": "activity",
            "test_kit": "standard",
            "build_dir": str(self.root / "builds-out"),
            "game": str(self.root / "game.exe"),
            "code": "",
            "elevated": False,
            "only": "",
            "run_queue": [],
            "local_builds": [
                {
                    "slug": "local-1",
                    "name": "Local One",
                    "exe": str(self.root / "local.exe"),
                    "version": "1.2",
                }
            ],
            "imports": [],
        }
        core.queue_add_item(
            self.project, "slug-a", name="Build A", profile="series-s",
            test_kit="standard",
        )
        core.queue_add_item(
            self.project, "slug-b", name="Build B", profile="series-x",
            test_kit="fairbench",
        )
        self.window = StubWindow(self.project)

    def tearDown(self):
        self._temp.cleanup()

    def spin_until(self, predicate, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.app.processEvents()
        return predicate()

    # -- HomePage hero / specs / run card -----------------------------------

    def test_home_hero_specs_and_run_card_bindings(self):
        page = HomePage(self.window)
        self.assertEqual(page.name_label.text(), "Test Kit")
        self.assertEqual(page.hero_title_label.text(), "LUNA Benchmark")
        self.assertEqual(page.hero_kit_label.text(), "Standard Kit")
        for name in ("Processor", "Graphics", "Memory", "OS"):
            self.assertIn(name, page.hardware_labels)
            self.assertTrue(page.hardware_labels[name].text().strip())
        self.assertTrue(page.run_selected_build_button.isEnabled())
        self.assertEqual(page.test_kit_combo.currentText(), "Standard Kit")
        self.assertIn("Standard Kit runs", page.kit_description_label.text())
        self.assertFalse(page.elevate_checkbox.isChecked())

        # Project test-kit combo writes through core + save, updates copy.
        saved_before = self.window.saved
        page.test_kit_combo.setCurrentIndex(
            page.test_kit_combo.findData("fairbench")
        )
        self.assertEqual(self.project["test_kit"], "fairbench")
        self.assertGreater(self.window.saved, saved_before)
        self.assertIn("FairBench Kit runs", page.kit_description_label.text())
        self.assertEqual(page.hero_kit_label.text(), "FairBench Kit")

        # Elevate PresentMon binds to project["elevated"] + save.
        saved_before = self.window.saved
        page.elevate_checkbox.setChecked(True)
        self.assertTrue(self.project["elevated"])
        self.assertGreater(self.window.saved, saved_before)

        button_by_text(page, "Open kit settings").click()
        self.assertEqual(self.window.pages, ["settings"])

        # Refresh re-reads the active project (hero + combos follow).
        other = dict(self.project, name="Other Kit", test_kit="standard",
                     elevated=False, run_queue=[])
        self.window.project = other
        page.refresh()
        self.assertEqual(page.name_label.text(), "Other Kit")
        self.assertEqual(page.test_kit_combo.currentText(), "Standard Kit")
        self.assertFalse(page.run_selected_build_button.isEnabled())

    def test_home_empty_project_is_guarded(self):
        page = HomePage(StubWindow({}))
        page.refresh()
        self.assertEqual(page.table.rowCount(), 0)
        self.assertFalse(page.run_selected_build_button.isEnabled())
        self.assertTrue(page.hardware_labels["Processor"].text().strip())

    # -- HomePage queue table / editor / CRUD --------------------------------

    def test_home_queue_table_columns_and_revision(self):
        self.project["run_queue"][0]["revision"] = "a" * 40
        page = HomePage(self.window)
        self.assertIs(page.table, page.queue_table)
        self.assertEqual(page.table.columnCount(), 5)
        headers = [
            page.table.horizontalHeaderItem(c).text() for c in range(5)
        ]
        self.assertEqual(
            headers, ["Build", "Revision", "Profile", "Test kit", "Status"]
        )
        self.assertEqual(page.table.rowCount(), 2)
        self.assertEqual(page.table.item(0, 0).text(), "Build A")
        self.assertEqual(page.table.item(0, 1).text(), "a" * 12)
        self.assertEqual(page.table.item(0, 2).text(), "Series S")
        self.assertEqual(page.table.item(0, 3).text(), "Standard Kit")
        self.assertEqual(page.table.item(0, 4).text(), "Queued")
        self.assertEqual(page.table.item(1, 1).text(), "Latest")
        self.assertEqual(page.table.item(1, 2).text(), "Series X")
        self.assertEqual(page.table.item(1, 3).text(), "FairBench Kit")

    def test_home_editor_syncs_then_apply_writes_back(self):
        page = HomePage(self.window)
        page.table.setCurrentCell(1, 0)
        page.table.selectRow(1)
        self.assertEqual(page.profile_combo.currentText(), "Series X")
        self.assertEqual(page.kit_combo.currentText(), "FairBench Kit")

        # Changing combos alone does not write (benchdesk Apply semantics).
        page.profile_combo.setCurrentIndex(page.profile_combo.findData("series-s"))
        page.kit_combo.setCurrentIndex(page.kit_combo.findData("standard"))
        self.assertEqual(self.project["run_queue"][1]["profile"], "series-x")

        saved_before = self.window.saved
        button_by_text(page, "Apply to selected").click()
        self.assertEqual(self.project["run_queue"][1]["profile"], "series-s")
        self.assertEqual(self.project["run_queue"][1]["test_kit"], "standard")
        self.assertGreater(self.window.saved, saved_before)
        self.assertEqual(page.table.item(1, 2).text(), "Series S")

    def test_home_add_remove_move_pause_and_dialogs(self):
        page = HomePage(self.window)
        page.table.setCurrentCell(0, 0)
        page.table.selectRow(0)
        saved_before = self.window.saved
        button_by_text(page, "Down").click()
        self.assertEqual(
            [i["slug"] for i in self.project["run_queue"]], ["slug-b", "slug-a"]
        )
        self.assertGreater(self.window.saved, saved_before)
        button_by_text(page, "Up").click()
        self.assertEqual(
            [i["slug"] for i in self.project["run_queue"]], ["slug-a", "slug-b"]
        )

        button_by_text(page, "Remove").click()
        self.assertEqual([i["slug"] for i in self.project["run_queue"]], ["slug-b"])

        added = page.add_slug("slug-c", name="Build C")
        self.assertIsNotNone(added)
        self.assertEqual(added["status"], "queued")
        self.assertEqual(self.project["run_queue"][-1]["slug"], "slug-c")
        self.assertEqual(page.table.currentRow(), len(self.project["run_queue"]) - 1)

        # Dialog add picks the local-build candidate; cancel is a no-op.
        with mock.patch.object(
            pages_home.QInputDialog, "getItem",
            return_value=("Local One (local-1)", True),
        ):
            button_by_text(page, "Add build").click()
        self.assertEqual(self.project["run_queue"][-1]["slug"], "local-1")

        count = len(self.project["run_queue"])
        saved_before = self.window.saved
        with mock.patch.object(
            pages_home.QInputDialog, "getItem", return_value=("", False)
        ):
            button_by_text(page, "Add build").click()
        self.assertEqual(len(self.project["run_queue"]), count)
        self.assertEqual(self.window.saved, saved_before)

        # Pause / Resume toggles via core.queue_set_paused.
        page.table.setCurrentCell(0, 0)
        page.table.selectRow(0)
        button_by_text(page, "Pause / Resume").click()
        self.assertTrue(self.project["run_queue"][0]["paused"])
        self.assertEqual(page.table.item(0, 4).text(), "Paused")
        button_by_text(page, "Pause / Resume").click()
        self.assertFalse(self.project["run_queue"][0]["paused"])

    def test_home_text_prompt_when_no_candidates(self):
        self.project["local_builds"] = []
        page = HomePage(self.window)
        with mock.patch.object(
            pages_home.QInputDialog, "getText",
            return_value=("typed-slug", True),
        ):
            button_by_text(page, "Add build").click()
        self.assertEqual(self.project["run_queue"][-1]["slug"], "typed-slug")

    # -- HomePage run paths ----------------------------------------------------

    def test_run_selected_activity_poll_marks_done(self):
        page = HomePage(self.window)
        page.table.setCurrentCell(0, 0)
        page.table.selectRow(0)
        fake = FakeProc([None, 0])
        with mock.patch.object(core, "verify_project_shas", return_value=[]), \
            mock.patch.object(
                core, "prepare_activity_run",
                return_value=(self.root, "", "slug-a"),
            ), \
            mock.patch.object(core, "start_activity", return_value=fake) as start:
            button_by_text(page, "Run selected").click()
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            start.assert_called_once()
            self.assertEqual(start.call_args.args[2], "slug-a")
            self.assertFalse(page.run_queue_button.isEnabled())
            self.assertFalse(page.run_selected_button.isEnabled())
            self.assertFalse(page.run_selected_build_button.isEnabled())
            self.assertTrue(page.stop_button.isEnabled())
            page._poll_timer.stop()

            page._poll_run()  # still running: progress status only
            self.assertIn("Benchmark running", self.window.status)

            saved_before = self.window.saved
            page._poll_run()  # exit 0: done, last_result set, saved
            self.assertEqual(self.project["run_queue"][0]["status"], "done")
            self.assertEqual(
                self.project["run_queue"][0]["last_result"], "Benchmark finished"
            )
            self.assertGreater(self.window.saved, saved_before)
            self.assertTrue(page.run_queue_button.isEnabled())
            self.assertEqual(page.table.item(0, 4).text(), "Done")

    def test_run_queue_advances_and_prompts_once_for_sha(self):
        self.project["run_queue"][1]["test_kit"] = "standard"
        page = HomePage(self.window)
        issues = [
            {"status": "mismatch", "name": "Build A exe", "detail": "Expected abc…"}
        ]
        procs = [FakeProc([0]), FakeProc([0])]
        with mock.patch.object(
            core, "verify_project_shas", return_value=issues
        ), mock.patch.object(
            core, "prepare_activity_run",
            side_effect=lambda project, fresh: (
                self.root, "", project.get("only") or "slug-a",
            ),
        ), mock.patch.object(
            core, "start_activity", side_effect=procs
        ), mock.patch.object(
            pages_home.QMessageBox, "question",
            return_value=QMessageBox.StandardButton.Yes,
        ) as ask:
            button_by_text(page, "Run queue").click()
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            page._poll_timer.stop()
            page._poll_run()  # first exits 0 ->advance verifies (cached) -> launches second
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            page._poll_timer.stop()
            page._poll_run()  # second exits 0 -> queue finished
            self.assertTrue(
                self.spin_until(lambda: not page._queue_active and page._proc is None)
            )
            self.assertEqual(ask.call_count, 1)
        self.assertEqual(
            [i["status"] for i in self.project["run_queue"]], ["done", "done"]
        )
        self.assertTrue(
            all(i["last_result"] for i in self.project["run_queue"])
        )
        self.assertEqual(self.window.status, "Run queue finished")

    def test_run_selected_sha_decline_marks_error_without_launch(self):
        page = HomePage(self.window)
        page.table.setCurrentCell(0, 0)
        page.table.selectRow(0)
        issues = [{"status": "modified", "name": "Game", "detail": "changed"}]
        with mock.patch.object(core, "verify_project_shas", return_value=issues), \
            mock.patch.object(
                core, "prepare_activity_run",
                return_value=(self.root, "", "slug-a"),
            ), \
            mock.patch.object(core, "start_activity") as start, \
            mock.patch.object(
                pages_home.QMessageBox, "question",
                return_value=QMessageBox.StandardButton.No,
            ):
            button_by_text(page, "Run selected").click()
            self.assertTrue(
                self.spin_until(
                    lambda: self.project["run_queue"][0]["status"] == "error"
                )
            )
            start.assert_not_called()
        self.assertIn(
            "cancelled at SHA-256",
            self.project["run_queue"][0]["last_result"],
        )
        self.assertTrue(page.run_selected_button.isEnabled())

    def test_fairbench_selected_launches_directly(self):
        page = HomePage(self.window)
        page.table.setCurrentCell(1, 0)  # slug-b / fairbench item
        page.table.selectRow(1)
        fake = FakeProc([0])
        log_path = self.root / "fairbench.log"
        with mock.patch.object(core, "verify_project_shas") as verify, \
            mock.patch.object(
                core, "start_fairbench_run",
                return_value={"proc": fake, "log": log_path, "root": self.root},
            ) as start:
            button_by_text(page, "Run selected").click()
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            start.assert_called_once()
            verify.assert_not_called()
            page._poll_timer.stop()
            page._poll_run()
        self.assertEqual(self.project["run_queue"][1]["status"], "done")
        self.assertEqual(
            self.project["run_queue"][1]["last_result"], "FairBench finished"
        )

    def test_stop_terminates_running_proc(self):
        page = HomePage(self.window)
        page.table.setCurrentCell(0, 0)
        page.table.selectRow(0)
        fake = FakeProc([None])
        with mock.patch.object(core, "verify_project_shas", return_value=[]), \
            mock.patch.object(
                core, "prepare_activity_run",
                return_value=(self.root, "", "slug-a"),
            ), \
            mock.patch.object(core, "start_activity", return_value=fake):
            button_by_text(page, "Run selected").click()
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            page._poll_timer.stop()
            button_by_text(page, "Stop").click()
            self.assertTrue(fake.terminated)
            page._poll_run()
        self.assertEqual(self.project["run_queue"][0]["status"], "error")
        self.assertEqual(
            self.project["run_queue"][0]["last_result"], "Benchmark stopped"
        )

    def test_double_click_row_runs_it(self):
        page = HomePage(self.window)
        fake = FakeProc([0])
        with mock.patch.object(core, "verify_project_shas", return_value=[]), \
            mock.patch.object(
                core, "prepare_activity_run",
                return_value=(self.root, "", "slug-a"),
            ), \
            mock.patch.object(core, "start_activity", return_value=fake) as start:
            item = page.table.item(0, 0)
            page.table.itemDoubleClicked.emit(item)
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            start.assert_called_once()
            self.assertEqual(start.call_args.args[2], "slug-a")
            page._poll_timer.stop()
            page._poll_run()
        self.assertEqual(self.project["run_queue"][0]["status"], "done")

    def test_run_card_button_falls_back_to_first_runnable(self):
        page = HomePage(self.window)
        page.table.clearSelection()
        page.table.setCurrentCell(-1, -1)
        fake = FakeProc([0])
        with mock.patch.object(core, "verify_project_shas", return_value=[]), \
            mock.patch.object(
                core, "prepare_activity_run",
                return_value=(self.root, "", "slug-a"),
            ), \
            mock.patch.object(core, "start_activity", return_value=fake) as start:
            button_by_text(page, "Run selected build").click()
            self.assertTrue(self.spin_until(lambda: page._proc is not None))
            start.assert_called_once()
            self.assertEqual(start.call_args.args[2], "slug-a")
            page._poll_timer.stop()
            page._poll_run()
        self.assertEqual(self.project["run_queue"][0]["status"], "done")

    # -- BuildsPage custom-build page ------------------------------------------

    def _write_benchkit(self, command):
        (self.root / "benchkit.json").write_text(
            json.dumps({"version": 1, "build": {"command": command}, "run": {}}),
            encoding="utf-8",
        )

    def test_builds_header_command_and_logs(self):
        self._write_benchkit(["make", "release"])
        logs_dir = self.root / "studio-logs"
        logs_dir.mkdir(parents=True)
        (logs_dir / "2026-build.log").write_text("log", encoding="utf-8")
        (logs_dir / "other.log").write_text("log", encoding="utf-8")
        page = BuildsPage(self.window)
        self.assertEqual(page.title_label.text(), "Builds")
        self.assertEqual(page.project_name_label.text(), "Test Kit")
        self.assertEqual(
            page.build_command_edit.toPlainText(),
            json.dumps(["make", "release"]),
        )
        self.assertEqual(
            page.build_dir_label.text(), str(self.root / "builds-out")
        )
        self.assertEqual(page.logs_table.columnCount(), 1)
        self.assertEqual(
            page.logs_table.horizontalHeaderItem(0).text(),
            "Recent build logs for this kit",
        )
        self.assertEqual(page.logs_table.rowCount(), 1)
        self.assertEqual(page.logs_table.item(0, 0).text(), "2026-build.log")

    def test_builds_empty_command_shows_empty_json_and_home_hint(self):
        # Tk builds() renders json.dumps(command) ("[]" when empty) and
        # keeps the "Choose a build folder" hint on the destination line.
        page = BuildsPage(self.window)
        self.assertEqual(page.build_command_edit.toPlainText(), "[]")
        self.assertEqual(
            page.build_dir_label.text(), str(self.root / "builds-out")
        )
        empty = BuildsPage(StubWindow({}))
        empty.refresh()
        self.assertEqual(empty.build_command_edit.toPlainText(), "[]")
        self.assertEqual(
            empty.build_dir_label.text(), "Choose a build folder on Home."
        )
        self.assertEqual(empty.logs_table.rowCount(), 0)

    def test_builds_build_project_runs_and_refreshes_logs(self):
        self._write_benchkit(["make", "release"])

        def fake_operation(project, runner, operation, log):
            self.assertEqual(operation, "build")
            log.write(b"built ok\n")

        page = BuildsPage(self.window)
        with mock.patch.object(core, "custom_operation", side_effect=fake_operation) as run_op:
            button_by_text(page, "Build project").click()
            self.assertTrue(self.spin_until(lambda: not page._building))
            run_op.assert_called_once()
        self.assertEqual(self.window.status, "Custom build finished")
        self.assertTrue(page.build_project_button.isEnabled())
        self.assertEqual(page.logs_table.rowCount(), 1)
        self.assertIn("build", page.logs_table.item(0, 0).text())
        self.assertIsNotNone(page.last_build_log)

    def test_builds_open_folder_and_log_use_desktop_services(self):
        (self.root / "builds-out").mkdir(parents=True, exist_ok=True)
        logs_dir = self.root / "studio-logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        latest = logs_dir / "job.log"
        latest.write_text("log", encoding="utf-8")
        page = BuildsPage(self.window)
        with mock.patch.object(pages_builds.QDesktopServices, "openUrl") as open_url:
            button_by_text(page, "Open build folder").click()
            open_url.assert_called_once()
            self.assertIn("builds-out", open_url.call_args.args[0].toLocalFile())
            open_url.reset_mock()
            button_by_text(page, "Open job log").click()
            open_url.assert_called_once()
            self.assertEqual(open_url.call_args.args[0].toLocalFile(), str(latest))

    def test_builds_open_folder_invalid_shows_critical(self):
        self.project["build_dir"] = str(self.root / "missing-dir")
        page = BuildsPage(self.window)
        with mock.patch.object(pages_builds.QMessageBox, "critical") as critical:
            button_by_text(page, "Open build folder").click()
            critical.assert_called_once()
        self.assertIn("build destination", str(critical.call_args.args[2]))

    def test_builds_verify_sha_summarizes_result(self):
        page = BuildsPage(self.window)
        checks = [
            {"status": "ok", "name": "a.exe", "detail": "fine"},
            {"status": "mismatch", "name": "b.exe", "detail": "Expected x"},
        ]
        with mock.patch.object(core, "verify_project_shas", return_value=checks), \
            mock.patch.object(pages_builds.QMessageBox, "information") as info:
            button_by_text(page, "Verify SHA").click()
            self.assertTrue(self.spin_until(lambda: info.called))
            self.assertFalse(page._verifying)
        text = info.call_args.args[2]
        self.assertIn("Checked 2 file(s): 1 ok, 1 with issues.", text)
        self.assertIn("b.exe", text)
        self.assertTrue(page.verify_sha_button.isEnabled())

    def test_builds_import_exe_registers_and_saves(self):
        page = BuildsPage(self.window)
        saved_before = self.window.saved
        with mock.patch.object(
            pages_builds.QFileDialog, "getOpenFileName",
            return_value=(str(self.root / "game.exe"), True),
        ), mock.patch.object(
            core, "register_local_build", return_value="game"
        ) as register, mock.patch.object(core, "refresh_local_builds"):
            button_by_text(page, "Import local .exe").click()
            register.assert_called_once()
        self.assertGreater(self.window.saved, saved_before)
        self.assertEqual(self.window.status, "Local build registered · game")

        # Cancel: benchdesk saves before the dialog, registers nothing.
        count_before = self.window.saved
        with mock.patch.object(
            pages_builds.QFileDialog, "getOpenFileName", return_value=("", False)
        ), mock.patch.object(core, "register_local_build") as register:
            button_by_text(page, "Import local .exe").click()
            register.assert_not_called()
        self.assertEqual(self.window.status, "Local build registered · game")
        self.assertEqual(self.window.saved, count_before + 1)

    def test_builds_import_error_shows_critical(self):
        page = BuildsPage(self.window)
        with mock.patch.object(
            pages_builds.QFileDialog, "getExistingDirectory",
            return_value=(str(self.root), True),
        ), mock.patch.object(
            core, "register_local_build", side_effect=ValueError("bad exe")
        ), mock.patch.object(pages_builds.QMessageBox, "critical") as critical:
            button_by_text(page, "Import local folder").click()
            critical.assert_called_once()
        self.assertIn("bad exe", str(critical.call_args.args[2]))

    def test_builds_no_project_guards(self):
        page = BuildsPage(StubWindow({}))
        with mock.patch.object(pages_builds.QMessageBox, "critical") as critical:
            button_by_text(page, "Build project").click()
            button_by_text(page, "Verify SHA").click()
            button_by_text(page, "Import local .exe").click()
            self.assertGreaterEqual(critical.call_count, 3)


if __name__ == "__main__":
    unittest.main()
