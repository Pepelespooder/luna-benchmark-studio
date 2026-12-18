"""Offscreen tests for the PySide6 Settings page (studio_qt).

Uses a stub window exposing the fixed W4 contract (state, project,
save(), show_page(), set_status(), theme_name, apply_theme()) and a
temporary core.DATA, so no display or real save file is involved.
Skips cleanly when PySide6 is not installed.
"""
import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock as mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import bench_core as core
    import bench_theme
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication, QGroupBox, QMessageBox
    from studio_qt.pages_settings import SettingsPage

    HAS_QT = True
except ImportError:
    HAS_QT = False


class StubWindow:
    """Minimal stand-in for the W1 shell window."""

    def __init__(self, project, state):
        self.project = project
        self.state = state
        self.theme_name = state.get("theme", "Lunar Dark")
        self.save_calls = 0
        self.statuses = []
        self.applied_themes = []
        self.pages_shown = []

    def save(self):
        self.save_calls += 1

    def show_page(self, name):
        self.pages_shown.append(name)

    def set_status(self, text):
        self.statuses.append(text)

    def apply_theme(self, name=None):
        self.applied_themes.append(name)
        if name is not None:
            self.theme_name = name


@unittest.skipUnless(HAS_QT, "PySide6 is not installed")
class SettingsPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._temp.name)
        self._saved_data = core.DATA
        core.DATA = self.data_dir
        self.project = {
            "name": "My Project",
            "root": "/tmp/kit",
            "build_dir": "/tmp/builds",
            "game": "/tmp/game.exe",
            "presentmon": "",
            "source": "https://example.invalid/repo",
            "ref": "v1.2.3",
            "code": "ABC",
            "only": "",
            "test_kit": "fairbench",
        }
        self.state = {
            "active": 0,
            "projects": [self.project],
            "auto_update": True,
            "update_channel": "prerelease",
            "theme": "Lunar Dark",
        }
        self.question_answer = QMessageBox.StandardButton.Yes
        self.critical_calls = []
        self.information_calls = []
        self._orig_question = QMessageBox.question
        self._orig_critical = QMessageBox.critical
        self._orig_information = QMessageBox.information
        QMessageBox.question = staticmethod(lambda *_a, **_k: self.question_answer)
        QMessageBox.critical = staticmethod(self._record_critical)
        QMessageBox.information = staticmethod(self._record_information)

    def tearDown(self):
        QMessageBox.question = self._orig_question
        QMessageBox.critical = self._orig_critical
        QMessageBox.information = self._orig_information
        core.DATA = self._saved_data
        self._temp.cleanup()

    def _record_critical(self, *args, **kwargs):
        self.critical_calls.append((args, kwargs))
        return QMessageBox.StandardButton.Ok

    def _record_information(self, *args, **kwargs):
        self.information_calls.append((args, kwargs))
        return QMessageBox.StandardButton.Ok

    def _wait_for_update_dialog(self):
        # The update check runs on a QThread; pump events until the
        # mocked core.check_app_update result reaches a dialog.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self._app.processEvents()
            if self.information_calls or self.critical_calls:
                return
            time.sleep(0.01)
        self._app.processEvents()

    def make_page(self):
        window = StubWindow(self.project, self.state)
        return window, SettingsPage(window)

    def theme_file(self, slug):
        return self.data_dir / "themes" / f"{slug}.json"

    def test_fields_populate_from_project(self):
        window, page = self.make_page()
        self.assertEqual(page.project_fields["name"].text(), "My Project")
        self.assertEqual(page.project_fields["root"].text(), "/tmp/kit")
        self.assertEqual(page.project_fields["build_dir"].text(), "/tmp/builds")
        self.assertEqual(page.project_fields["game"].text(), "/tmp/game.exe")
        self.assertEqual(page.project_fields["ref"].text(), "v1.2.3")
        self.assertEqual(page.project_fields["code"].text(), "ABC")
        self.assertEqual(page.test_kit_combo.currentText(), "FairBench Kit")
        self.assertTrue(page.auto_update_check.isChecked())
        self.assertEqual(page.update_channel_combo.currentText(), "prerelease")
        self.assertEqual(window.save_calls, 0)

    def test_refresh_does_not_save(self):
        window, page = self.make_page()
        page.refresh()
        page.refresh()
        self.assertEqual(window.save_calls, 0)
        self.assertEqual(self.project["name"], "My Project")

    def test_editing_name_updates_project_and_saves(self):
        window, page = self.make_page()
        edit = page.project_fields["name"]
        edit.setText("  Renamed Project  ")
        edit.editingFinished.emit()
        self.assertEqual(self.project["name"], "Renamed Project")
        self.assertEqual(window.save_calls, 1)

    def test_test_kit_change_writes_project(self):
        window, page = self.make_page()
        page.test_kit_combo.setCurrentIndex(0)
        self.assertEqual(self.project["test_kit"], "standard")
        self.assertEqual(window.save_calls, 1)

    def test_preferences_write_state_and_save(self):
        window, page = self.make_page()
        page.auto_update_check.setChecked(False)
        self.assertIs(self.state["auto_update"], False)
        page.update_channel_combo.setCurrentText("stable")
        self.assertEqual(self.state["update_channel"], "stable")
        self.assertEqual(window.save_calls, 2)

    def test_slug_suggestion_follows_name_until_touched(self):
        _window, page = self.make_page()
        page.new_theme_name.setText("Cool Kids Theme")
        self.assertEqual(page.new_theme_slug.text(), "cool-kids-theme")
        page.new_theme_name.setText("Other Name")
        self.assertEqual(page.new_theme_slug.text(), "other-name")
        page.new_theme_slug.setText("mine")
        page.new_theme_name.setText("Third Name")
        self.assertEqual(page.new_theme_slug.text(), "mine")

    def test_create_theme_writes_file_and_lists_it(self):
        window, page = self.make_page()
        page.new_theme_name.setText("My Cool Theme")
        page.new_theme_base.setCurrentText("Vice City Nights")
        page.create_theme_button.click()
        path = self.theme_file("my-cool-theme")
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "My Cool Theme")
        self.assertEqual(data["slug"], "my-cool-theme")
        self.assertEqual(data["extends"], "Vice City Nights")
        self.assertEqual(page.custom_theme_combo.count(), 1)
        self.assertEqual(page.custom_theme_combo.currentData(), "my-cool-theme")
        self.assertEqual(page.custom_theme_combo.currentText(), "My Cool Theme")
        self.assertEqual(window.applied_themes, ["custom:my-cool-theme"])
        self.assertTrue(any("Created custom theme" in text
                            for text in window.statuses))

    def test_create_theme_empty_name_shows_error(self):
        _window, page = self.make_page()
        page.create_theme_button.click()
        self.assertTrue(self.critical_calls)
        self.assertEqual(list((self.data_dir / "themes").glob("*.json"))
                         if (self.data_dir / "themes").exists() else [], [])

    def test_overlay_apply_updates_background(self):
        bench_theme.create_custom_theme(self.data_dir, "Base Theme", "base-theme")
        window, page = self.make_page()
        self.assertEqual(page.custom_theme_combo.currentData(), "base-theme")
        page.overlay_image.setText("wall.png")
        page.overlay_x.setValue(5)
        page.overlay_y.setValue(-3)
        page.overlay_anchor.setCurrentText("se")
        page.overlay_mode.setCurrentText("cover")
        page.overlay_opacity.setValue(0.5)
        page.apply_overlay_button.click()
        data = json.loads(self.theme_file("base-theme").read_text(encoding="utf-8"))
        background = data["background"]
        self.assertEqual(background["image"], "wall.png")
        self.assertEqual(background["x"], 5)
        self.assertEqual(background["y"], -3)
        self.assertEqual(background["anchor"], "se")
        self.assertEqual(background["mode"], "cover")
        self.assertAlmostEqual(background["opacity"], 0.5)
        self.assertTrue(any("Saved background overlay" in text
                            for text in window.statuses))

    def test_overlay_invalid_leaves_file_untouched(self):
        bench_theme.create_custom_theme(self.data_dir, "Base Theme", "base-theme")
        _window, page = self.make_page()
        before = self.theme_file("base-theme").read_bytes()
        page.overlay_image.setText("x" * 501)
        page.apply_overlay_button.click()
        self.assertTrue(self.critical_calls)
        self.assertEqual(self.theme_file("base-theme").read_bytes(), before)

    def test_delete_theme_declined_then_confirmed(self):
        bench_theme.create_custom_theme(self.data_dir, "Alpha", "alpha")
        bench_theme.create_custom_theme(self.data_dir, "Beta", "beta")
        _window, page = self.make_page()
        page.custom_theme_combo.setCurrentIndex(
            page.custom_theme_combo.findData("alpha"))
        self.question_answer = QMessageBox.StandardButton.No
        page.delete_theme_button.click()
        self.assertTrue(self.theme_file("alpha").is_file())
        self.question_answer = QMessageBox.StandardButton.Yes
        page.delete_theme_button.click()
        self.assertFalse(self.theme_file("alpha").exists())
        remaining = [page.custom_theme_combo.itemData(index)
                     for index in range(page.custom_theme_combo.count())]
        self.assertEqual(remaining, ["beta"])

    def test_settings_page_scrolls_instead_of_compressing_rows(self):
        # Tall content in a short window must scroll, not squeeze rows
        # into each other (clipped edits / overlapping labels on :0).
        _window, page = self.make_page()
        page.resize(520, 300)
        page.show()
        self._app.processEvents()
        self.assertGreater(page.scroll_area.verticalScrollBar().maximum(), 0)
        content = page.scroll_area.widget()
        self.assertGreater(content.sizeHint().height(), page.height())

    def test_reload_picks_up_external_theme(self):
        window, page = self.make_page()
        self.assertEqual(page.custom_theme_combo.count(), 0)
        bench_theme.create_custom_theme(self.data_dir, "Later", "later")
        page.reload_themes_button.click()
        self.assertEqual(page.custom_theme_combo.currentData(), "later")
        self.assertTrue(any("Reloaded custom themes (1)" in text
                            for text in window.statuses))

    # -- P4: Output and tools -------------------------------------------

    def test_group_order(self):
        _window, page = self.make_page()
        content = page.scroll_area.widget()
        titles = []
        for index in range(content.layout().count()):
            widget = content.layout().itemAt(index).widget()
            if isinstance(widget, QGroupBox):
                titles.append(widget.title())
        self.assertEqual(titles, ["Output and tools", "Studio preferences",
                                  "Kit file", "Project", "Custom themes"])

    def test_zip_output_edit_saves_project_key(self):
        window, page = self.make_page()
        edit = page.zip_output_edit
        self.assertEqual(edit.text(), "")
        edit.setText("  /tmp/zips-out  ")
        edit.editingFinished.emit()
        self.assertEqual(self.project["zip_output"], "/tmp/zips-out")
        self.assertEqual(window.save_calls, 1)

    def test_zip_output_refresh_populates_without_saving(self):
        window, page = self.make_page()
        self.project["zip_output"] = "/tmp/from-project"
        page.refresh()
        self.assertEqual(page.zip_output_edit.text(), "/tmp/from-project")
        self.assertEqual(window.save_calls, 0)

    def test_save_project_button_saves_and_sets_status(self):
        window, page = self.make_page()
        page.zip_output_edit.setText("  /tmp/saved-zips  ")
        page.save_project_button.click()
        self.assertEqual(self.project["zip_output"], "/tmp/saved-zips")
        self.assertGreaterEqual(window.save_calls, 1)
        self.assertTrue(any("Project saved" in text
                            for text in window.statuses))

    def test_open_zip_folder_opens_custom_folder(self):
        _window, page = self.make_page()
        custom = self.data_dir / "zip-out"
        self.project["zip_output"] = str(custom)
        page.refresh()
        with mock.patch.object(QDesktopServices, "openUrl",
                               return_value=True) as opener:
            page.open_zip_folder_button.click()
        self.assertTrue(custom.is_dir())
        self.assertEqual(opener.call_args.args[0].toLocalFile(), str(custom))

    def test_open_run_logs_opens_studio_logs(self):
        _window, page = self.make_page()
        kit = self.data_dir / "kit"
        kit.mkdir()
        self.project["root"] = str(kit)
        page.refresh()
        with mock.patch.object(QDesktopServices, "openUrl",
                               return_value=True) as opener:
            page.open_run_logs_button.click()
        logs = kit / "studio-logs"
        self.assertTrue(logs.is_dir())
        self.assertEqual(opener.call_args.args[0].toLocalFile(), str(logs))

    # -- P4: Studio preferences -----------------------------------------

    def test_include_prereleases_toggles_update_channel(self):
        window, page = self.make_page()
        # setUp state is prerelease, mirrored by toggle and combo.
        self.assertTrue(page.include_prereleases_check.isChecked())
        page.include_prereleases_check.setChecked(False)
        self.assertEqual(self.state["update_channel"], "stable")
        self.assertEqual(page.update_channel_combo.currentText(), "stable")
        page.include_prereleases_check.setChecked(True)
        self.assertEqual(self.state["update_channel"], "prerelease")
        self.assertEqual(page.update_channel_combo.currentText(), "prerelease")
        self.assertEqual(window.save_calls, 2)

    def test_animate_launcher_toggles_state_default_on(self):
        window, page = self.make_page()
        # benchdesk defaults animate_launcher to True when unset.
        self.assertTrue(page.animate_launcher_check.isChecked())
        page.animate_launcher_check.setChecked(False)
        self.assertIs(self.state["animate_launcher"], False)
        self.assertEqual(window.save_calls, 1)

    def test_preference_attrs_mirror_only_when_present(self):
        window, page = self.make_page()
        page.auto_update_check.setChecked(False)
        self.assertIs(self.state["auto_update"], False)
        self.assertFalse(hasattr(window, "auto_update"))
        window.update_channel = "prerelease"
        window.animate_launcher = True
        page.include_prereleases_check.setChecked(False)
        self.assertEqual(window.update_channel, "stable")
        self.assertEqual(self.state["update_channel"], "stable")
        page.include_prereleases_check.setChecked(True)
        self.assertEqual(window.update_channel, "prerelease")
        page.animate_launcher_check.setChecked(False)
        self.assertIs(window.animate_launcher, False)
        self.assertIs(self.state["animate_launcher"], False)

    def test_check_updates_shows_available_dialog(self):
        _window, page = self.make_page()
        available = {"version": "9.9.9", "tag": "v9.9.9"}
        with mock.patch.object(core, "check_app_update",
                               return_value=available) as check:
            page.check_updates_button.click()
            self._wait_for_update_dialog()
        self.assertEqual(check.call_args.kwargs.get("channel"), "prerelease")
        self.assertEqual(len(self.information_calls), 1)
        args, _kwargs = self.information_calls[0]
        dialog_text = " ".join(str(part) for part in args)
        self.assertIn("9.9.9", dialog_text)
        self.assertIn(core.APP_VERSION, dialog_text)

    def test_check_updates_shows_up_to_date_dialog(self):
        _window, page = self.make_page()
        with mock.patch.object(core, "check_app_update", return_value=None):
            page.check_updates_button.click()
            self._wait_for_update_dialog()
        self.assertEqual(len(self.information_calls), 1)
        args, _kwargs = self.information_calls[0]
        dialog_text = " ".join(str(part) for part in args)
        self.assertIn("is up to date", dialog_text)
        self.assertIn(core.APP_VERSION, dialog_text)

    def test_check_updates_error_shows_dialog(self):
        _window, page = self.make_page()
        failed = RuntimeError("network down")
        with mock.patch.object(core, "check_app_update", side_effect=failed):
            page.check_updates_button.click()
            self._wait_for_update_dialog()
        self.assertEqual(len(self.critical_calls), 1)
        args, _kwargs = self.critical_calls[0]
        dialog_text = " ".join(str(part) for part in args)
        self.assertIn("Could not check for app updates", dialog_text)
        self.assertIn("network down", dialog_text)

    # -- P4: Kit file editor --------------------------------------------

    def _make_custom_kit_page(self, content):
        kit_dir = self.data_dir / "kit"
        kit_dir.mkdir()
        kit_file = kit_dir / "benchkit.json"
        if content is not None:
            kit_file.write_text(content, encoding="utf-8")
        self.project["root"] = str(kit_dir)
        self.project["test_kit"] = "standard"
        self.project["mode"] = "custom"
        window, page = self.make_page()
        return window, page, kit_file

    def test_kit_editor_loads_temp_kit_file(self):
        content = '{"version": 1, "name": "Demo"}\n'
        _window, page, _kit_file = self._make_custom_kit_page(content)
        self.assertEqual(page.kit_file_combo.count(), 1)
        self.assertEqual(page.kit_file_combo.currentText(),
                         "Custom kit settings")
        self.assertEqual(page.kit_file_combo.currentData(), "benchkit.json")
        self.assertEqual(page.kit_file_editor.toPlainText(), content)

    def test_kit_editor_save_writes_modified_content(self):
        _window, page, kit_file = self._make_custom_kit_page(
            '{"version": 1, "name": "Demo"}\n')
        page.kit_file_editor.setPlainText('{"version": 1, "name": "Changed"}')
        page.save_kit_settings_button.click()
        self.assertEqual(kit_file.read_text(encoding="utf-8"),
                         '{"version": 1, "name": "Changed"}')
        self.assertTrue(any("Saved benchkit.json" in text
                            for text in page.window.statuses))

    def test_kit_editor_save_rejects_wrong_version(self):
        _window, page, kit_file = self._make_custom_kit_page(
            '{"version": 1}\n')
        page.kit_file_editor.setPlainText('{"version": 2}')
        page.save_kit_settings_button.click()
        self.assertTrue(self.critical_calls)
        self.assertEqual(kit_file.read_text(encoding="utf-8"),
                         '{"version": 1}\n')

    def test_kit_editor_refresh_keeps_unsaved_edits(self):
        _window, page, _kit_file = self._make_custom_kit_page(
            '{"version": 1}\n')
        page.kit_file_editor.setPlainText("unsaved edit")
        page.refresh()
        self.assertEqual(page.kit_file_editor.toPlainText(), "unsaved edit")

    def test_kit_editor_missing_file_is_guarded(self):
        _window, page, _kit_file = self._make_custom_kit_page(None)
        self.assertEqual(page.kit_file_combo.currentData(), "benchkit.json")
        self.assertEqual(page.kit_file_editor.toPlainText(), "")
        self.assertFalse(self.critical_calls)
        self.assertTrue(any("Could not load benchkit.json" in text
                            for text in page.window.statuses))

    def test_open_kit_folder_opens_project_root(self):
        _window, page, kit_file = self._make_custom_kit_page(
            '{"version": 1}\n')
        with mock.patch.object(QDesktopServices, "openUrl",
                               return_value=True) as opener:
            page.open_kit_folder_button.click()
        self.assertEqual(opener.call_args.args[0].toLocalFile(),
                         str(kit_file.parent))


if __name__ == "__main__":
    unittest.main()
