"""Qt foundation tests: theme data (always) and the window shell (Qt only).

The pure theme tests need no Qt and run in Tk-era CI. The window
tests skip cleanly when PySide6 is unavailable and otherwise drive a
real (offscreen) QApplication + MainWindow against a temp DATA dir.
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
from studio_qt import theme as qt_theme

try:
    from PySide6.QtWidgets import QApplication, QWidget

    from studio_qt.app import MainWindow

    HAS_QT = True
except ImportError:
    HAS_QT = False


class ThemeModuleTests(unittest.TestCase):
    def test_builtin_names_and_tables(self):
        self.assertEqual(
            qt_theme.BUILTIN_NAMES,
            ["Lunar Dark", "Vice City Nights", "Lunar Studio", "Crimson Macabre"])
        self.assertEqual(list(qt_theme.BUILTINS), qt_theme.BUILTIN_NAMES)
        for name, entry in qt_theme.BUILTINS.items():
            with self.subTest(theme=name):
                self.assertEqual(len(entry["palette"]), 20)
                self.assertEqual(len(entry["palette"]["chart"]), 5)
                self.assertEqual(len(entry["layout"]["card_padding"]), 2)
        vice = qt_theme.BUILTINS["Vice City Nights"]["palette"]
        self.assertEqual(vice["bg"], "#150A2E")
        self.assertEqual(vice["side"], "#100820")
        self.assertEqual(vice["chart"][1], "#FF3E9A")
        lunar = qt_theme.BUILTINS["Lunar Dark"]["palette"]
        self.assertEqual(lunar["bg"], "#101820")
        self.assertEqual(lunar["accent"], "#83d6f4")

    def test_resolve_builtin_and_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            resolved = qt_theme.resolve_theme("Vice City Nights", Path(directory))
            self.assertEqual(resolved["display_name"], "Vice City Nights")
            self.assertEqual(resolved["palette"]["bg"], "#150A2E")
            self.assertEqual(len(resolved["palette"]), 20)
            self.assertEqual(resolved["layout"]["sidebar_width"], 272)
            fallback = qt_theme.resolve_theme("custom:no-such-theme", Path(directory))
            self.assertEqual(fallback["display_name"], "Lunar Dark")
            self.assertEqual(fallback["palette"]["bg"], "#101820")
            self.assertEqual(
                qt_theme.normalize_theme_value("custom:nope", Path(directory)), "Lunar Dark")

    def test_custom_theme_extends_builtin(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            themes = data_dir / "themes"
            themes.mkdir(parents=True)
            spec = {
                "version": 2,
                "name": "Test Dusk",
                "slug": "test-dusk",
                "extends": "Vice City Nights",
                "palette": {"bg": "#1B1035"},
            }
            (themes / "test-dusk.json").write_text(json.dumps(spec), encoding="utf-8")
            self.assertEqual(qt_theme.custom_theme_names(data_dir), [("test-dusk", "Test Dusk")])
            resolved = qt_theme.resolve_theme("custom:test-dusk", data_dir)
            self.assertEqual(resolved["display_name"], "Test Dusk")
            self.assertEqual(resolved["palette"]["bg"], "#1b1035")
            # Untouched fields inherit from the Vice City Nights base.
            self.assertEqual(resolved["palette"]["side"], "#100820")
            self.assertEqual(
                qt_theme.normalize_theme_value("Test Dusk", data_dir), "custom:test-dusk")
            by_display = qt_theme.resolve_theme("Test Dusk", data_dir)
            self.assertEqual(by_display["palette"]["bg"], "#1b1035")

    def test_stylesheet_covers_required_selectors(self):
        resolved = qt_theme.resolve_theme("Vice City Nights", Path(tempfile.gettempdir()))
        qss = qt_theme.stylesheet(resolved["palette"], resolved["layout"])
        for needle in ("QMainWindow", "#Sidebar", "QPushButton:hover", "QPushButton:pressed",
                       "QPushButton:disabled", "QLineEdit", "QComboBox", "QSpinBox",
                       "QAbstractItemView", "QTreeWidget::item", "QTableWidget::item",
                       "QScrollBar:vertical", "QLabel#Heading", "#150A2E", "39px"):
            with self.subTest(selector=needle):
                self.assertIn(needle, qss)


def seed_state(data_dir, theme="Lunar Dark"):
    data_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "active": 0,
        "theme": theme,
        "projects": [{"name": "Demo Project"}, {"name": "Second Project"}],
    }
    core.write_json(data_dir / "projects.json", state)
    return state


@unittest.skipUnless(HAS_QT, "PySide6 is not installed")
class QtFoundationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self, directory):
        data_dir = Path(directory)
        seed_state(data_dir)
        patcher = mock.patch.object(core, "DATA", data_dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        window = MainWindow()
        self.addCleanup(window.close)
        return window, data_dir

    def test_shell_pages_and_pickers(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            self.assertEqual(set(window.pages), {"home", "builds", "results", "settings"})
            for page in window.pages.values():
                self.assertIsInstance(page, QWidget)
            self.assertEqual(window.stack.count(), 4)
            picker_texts = [window.theme_picker.itemText(i)
                            for i in range(window.theme_picker.count())]
            self.assertEqual(picker_texts[:4], qt_theme.BUILTIN_NAMES)
            self.assertEqual(window.theme_picker.currentText(), "Lunar Dark")
            project_texts = [window.project_picker.itemText(i)
                             for i in range(window.project_picker.count())]
            self.assertEqual(project_texts, ["Demo Project", "Second Project"])
            self.assertEqual(window.project.get("name"), "Demo Project")
            self.assertEqual(window.theme_name, "Lunar Dark")
            self.assertTrue(window.status_label is not None)

    def test_theme_switch_applies_and_saves(self):
        with tempfile.TemporaryDirectory() as directory:
            window, data_dir = self.make_window(directory)
            index = window.theme_picker.findText("Vice City Nights")
            self.assertGreaterEqual(index, 0)
            window.theme_picker.setCurrentIndex(index)
            self.app.processEvents()
            self.assertEqual(window.theme_name, "Vice City Nights")
            self.assertEqual(window.state.get("theme"), "Vice City Nights")
            self.assertEqual(window.palette["bg"], "#150A2E")
            sheet = self.app.styleSheet()
            self.assertTrue(sheet.strip())
            self.assertIn("#150A2E", sheet)
            saved = json.loads((data_dir / "projects.json").read_text(encoding="utf-8"))
            self.assertEqual(saved.get("theme"), "Vice City Nights")

    def test_show_page_status_and_project_switch(self):
        with tempfile.TemporaryDirectory() as directory:
            window, data_dir = self.make_window(directory)
            shown = window.show_page("settings")
            self.assertIs(shown, window.pages["settings"])
            self.assertIs(window.stack.currentWidget(), window.pages["settings"])
            self.assertIsNone(window.show_page("no-such-page"))
            self.assertIs(window.stack.currentWidget(), window.pages["settings"])
            window.set_status("ready")
            self.assertEqual(window.status_label.text(), "ready")
            window.project_picker.setCurrentIndex(1)
            self.app.processEvents()
            self.assertEqual(window.state.get("active"), 1)
            self.assertEqual(window.project.get("name"), "Second Project")
            saved = json.loads((data_dir / "projects.json").read_text(encoding="utf-8"))
            self.assertEqual(saved.get("active"), 1)


if __name__ == "__main__":
    unittest.main()
