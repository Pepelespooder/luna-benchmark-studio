"""Qt shell parity tests: run-kit picker, kit buttons, status panel, headers.

Skips cleanly when PySide6 is unavailable; otherwise drives a real
(offscreen) QApplication + MainWindow against a temp DATA dir, mirroring
tests.test_qt_foundation. Seeded projects carry explicit test_kit values
so the run-kit picker sync is observable in both directions.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_core as core

try:
    from PySide6.QtWidgets import QApplication, QFrame, QLabel, QMessageBox, QWidget

    from studio_qt.app import PAGE_TITLES, MainWindow
    from studio_qt.widgets import page_header

    HAS_QT = True
except ImportError:
    HAS_QT = False


def seed_state(data_dir, projects, active=0):
    data_dir.mkdir(parents=True, exist_ok=True)
    state = {"active": active, "theme": "Lunar Dark", "projects": projects}
    core.write_json(data_dir / "projects.json", state)
    return state


def standard_project(name="Demo Project"):
    return {"name": name, "test_kit": "standard"}


@unittest.skipUnless(HAS_QT, "PySide6 is not installed")
class QtShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self, directory, projects=None, active=0):
        data_dir = Path(directory)
        seed_state(data_dir, projects if projects is not None else [standard_project()], active)
        patcher = mock.patch.object(core, "DATA", data_dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        window = MainWindow()
        self.addCleanup(window.close)
        return window, data_dir

    def saved_state(self, data_dir):
        return json.loads((data_dir / "projects.json").read_text(encoding="utf-8"))

    def test_run_kit_picker_labels_and_current(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            labels = [window.run_kit_picker.itemText(i)
                      for i in range(window.run_kit_picker.count())]
            self.assertEqual(labels, [label for _key, label in core.TEST_KITS])
            self.assertEqual(window.run_kit_picker.currentText(),
                             core.test_kit_label("standard"))
            self.assertTrue(window.run_kit_picker.isEnabled())

    def test_run_kit_picker_syncs_fairbench_project(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(
                directory, [{"name": "Fair Project", "test_kit": "fairbench"}])
            self.assertEqual(window.run_kit_picker.currentText(),
                             core.test_kit_label("fairbench"))

    def test_run_kit_change_writes_and_saves(self):
        with tempfile.TemporaryDirectory() as directory:
            window, data_dir = self.make_window(directory)
            index = window.run_kit_picker.findText(core.test_kit_label("fairbench"))
            self.assertGreaterEqual(index, 0)
            window.run_kit_picker.setCurrentIndex(index)
            self.app.processEvents()
            self.assertEqual(window.project.get("test_kit"), "fairbench")
            saved = self.saved_state(data_dir)
            self.assertEqual(saved["projects"][0]["test_kit"], "fairbench")
            self.assertEqual(window.status_label.text(),
                             f"Test kit: {core.test_kit_label('fairbench')}")

    def test_refresh_project_picker_syncs_run_kit(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            core.set_project_test_kit(window.project, "fairbench")
            window.refresh_project_picker()
            self.assertEqual(window.run_kit_picker.currentText(),
                             core.test_kit_label("fairbench"))

    def test_project_switch_syncs_run_kit(self):
        projects = [standard_project("First Kit"),
                    {"name": "Second Kit", "test_kit": "fairbench"}]
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory, projects, active=0)
            self.assertEqual(window.run_kit_picker.currentText(),
                             core.test_kit_label("standard"))
            window.project_picker.setCurrentIndex(1)
            self.app.processEvents()
            self.assertEqual(window.project.get("name"), "Second Kit")
            self.assertEqual(window.run_kit_picker.currentText(),
                             core.test_kit_label("fairbench"))

    def test_add_remove_buttons_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            self.assertEqual(window.add_kit_button.text(), "Add kit")
            self.assertEqual(window.remove_kit_button.text(), "Remove kit")
            self.assertTrue(window.add_kit_button.isEnabled())
            self.assertTrue(window.remove_kit_button.isEnabled())

    def test_no_projects_disables_kit_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory, projects=[], active=-1)
            self.assertFalse(window.run_kit_picker.isEnabled())
            self.assertFalse(window.project_picker.isEnabled())
            self.assertFalse(window.remove_kit_button.isEnabled())
            self.assertTrue(window.add_kit_button.isEnabled())

    def test_remove_flow_removes_and_clamps(self):
        projects = [standard_project("First Kit"), standard_project("Second Kit")]
        with tempfile.TemporaryDirectory() as directory:
            window, data_dir = self.make_window(directory, projects, active=1)
            yes = QMessageBox.StandardButton.Yes
            with mock.patch.object(QMessageBox, "question", return_value=yes) as asked:
                window.remove_kit_button.click()
            self.app.processEvents()
            asked.assert_called_once()
            self.assertEqual([p["name"] for p in window.state["projects"]], ["First Kit"])
            self.assertEqual(window.state["active"], 0)
            self.assertEqual(window.project.get("name"), "First Kit")
            self.assertEqual(window.project_picker.count(), 1)
            saved = self.saved_state(data_dir)
            self.assertEqual([p["name"] for p in saved["projects"]], ["First Kit"])
            self.assertEqual(saved["active"], 0)
            self.assertIn("Second Kit", window.status_label.text())

    def test_remove_flow_declined_keeps_project(self):
        projects = [standard_project("First Kit"), standard_project("Second Kit")]
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory, projects, active=1)
            no = QMessageBox.StandardButton.No
            with mock.patch.object(QMessageBox, "question", return_value=no):
                window.remove_kit_button.click()
            self.app.processEvents()
            self.assertEqual(len(window.state["projects"]), 2)
            self.assertEqual(window.state["active"], 1)

    def test_status_panel_wraps_status_label(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            panel = window.findChild(QFrame, "StatusPanel")
            self.assertIsNotNone(panel)
            self.assertIs(window.status_panel, panel)
            self.assertIn(window.status_label, panel.findChildren(QLabel))
            window.set_status("Ready")
            self.assertEqual(window.status_label.text(), "Ready")

    def test_nav_buttons_keep_labels_with_icons(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            self.assertEqual(set(window.nav_buttons), set(PAGE_TITLES))
            for name, button in window.nav_buttons.items():
                with self.subTest(page=name):
                    self.assertEqual(button.text(), PAGE_TITLES[name])
                    self.assertIsNotNone(button.icon())

    def test_page_header_builds_with_project_name(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            header = page_header(window, "Home", "go-home")
            self.assertIsInstance(header, QWidget)
            by_name = {label.objectName(): label
                       for label in header.findChildren(QLabel) if label.objectName()}
            self.assertEqual(by_name["PageTitle"].text(), "Home")
            self.assertEqual(by_name["Muted"].text(), "Demo Project")
            bare = page_header(window, "Builds")
            titles = [label.text() for label in bare.findChildren(QLabel)
                      if label.objectName() == "PageTitle"]
            self.assertEqual(titles, ["Builds"])


if __name__ == "__main__":
    unittest.main()
