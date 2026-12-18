"""Settings page (PySide6) for Luna Benchmark Studio.

Qt counterpart of the Tk page in benchdesk.py: ``Studio.settings()``
(Output and tools with the ZIP output folder, Studio preferences,
the kit-file editor, and the project fields) and
``Studio._custom_themes_card()`` (create/delete/reload custom themes,
background-overlay editing). Behaviour mirrors the Tk page where the
fixed contract allows it; simplifications are noted on the class.

The window object supplies ``state`` (projects.json dict), ``project``
(active project dict), ``save()``, ``show_page(name)``,
``set_status(text)``, ``theme_name`` and optionally
``apply_theme(name=None)``, so the page works against both the real
shell (W1) and a plain stub in tests. This module imports only
``bench_core``, ``bench_theme``, PySide6 and the standard library;
``studio_qt.theme`` is consulted lazily and guarded, and no Tk module
(benchdesk) is imported, so the page loads offscreen with no display.

Provenance: field keys, pickers and copy follow benchdesk.py
``field()`` calls and ``settings()`` (the ``zip_output`` folder field
and caption, the automatic-updates / prerelease / launcher-motion
checkboxes with ``set_auto_update`` / ``set_update_channel`` /
``set_launcher_motion``, the kit-file picker built as
``values=list(files)`` over the fairbench/activity/custom file maps,
and the ``save_file`` JSON validation plus ``core.atomic_text``
write); folder opening mirrors ``open_zip_folder`` /
``open_run_logs`` / ``open_kit_folder`` over
``core.zip_output_folder`` and ``core.validate_paths``; the update
check mirrors ``check_app_update`` / ``poll_app_update`` over
``core.check_app_update(channel=...)``. Custom-theme operations call
the bench_theme helpers at HEAD (``create_custom_theme``,
``delete_custom_theme``, ``parse_background_form``,
``update_custom_theme_background``, ``list_custom_themes``,
``suggest_slug``) exactly as benchdesk's wrappers do.
"""

from __future__ import annotations

import json
from pathlib import Path

import bench_core as core
import bench_theme
from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

# Built-in theme display names (benchdesk.THEMES keys, in definition
# order: DEFAULT_THEME, "Vice City Nights", LUNAR_THEME,
# MACABRE_THEME). benchdesk itself is Tk code and must not be imported
# here, so the names are mirrored as data.
BUILTIN_THEME_NAMES = ("Lunar Dark", "Vice City Nights", "Lunar Studio", "Crimson Macabre")
DEFAULT_THEME_NAME = "Lunar Dark"
UPDATE_CHANNELS = ("stable", "prerelease")

# Raw channel spellings that mean "prerelease" (benchdesk
# set_update_channel and core.check_app_update share this mapping).
PRERELEASE_CHANNELS = ("prerelease", "pre-release", "beta", "preview", "all")

# Caption under the ZIP output field, verbatim from benchdesk settings().
ZIP_OUTPUT_CAPTION = (
    "Leave blank to use the kit default. "
    "A custom location gets one folder per session.")

# Kit-file maps from benchdesk settings(): picker label -> path below
# the config root. The fairbench and activity maps are filtered to
# files that exist; the custom map is not filtered.
_FAIRBENCH_KIT_FILES = {
    "FairBench Series S profile": "config/series_s.json",
    "FairBench Series X profile": "config/series_x.json",
    "FairBench runner": "run_fairbench.ps1",
    "FairBench README": "README.md",
}
_ACTIVITY_KIT_FILES = {
    "Queue": "queue.txt",
    "Controller bindings": "builds/bindings.ini",
    "Series S profile": "fair/profiles/series-s.ini",
    "Series X profile": "fair/profiles/series-x.ini",
    "Series S expectations": "fair/profiles/series-s.expect",
    "Series X expectations": "fair/profiles/series-x.expect",
    "Shortcut policy": "fair/switches.json",
    "Detection rules": "fair/cuts.json",
    "Benchmark runner": "scripts/run_bench.ps1",
}
_CUSTOM_KIT_FILES = {"Custom kit settings": "benchkit.json"}


def _normalize_update_channel(value):
    """Map a raw stored channel to "prerelease" or "stable"."""
    text = str(value or "").strip().lower()
    return "prerelease" if text in PRERELEASE_CHANNELS else "stable"


class _UpdateCheckWorker(QThread):
    """Run ``core.check_app_update`` off the UI thread.

    Mirrors the worker thread in benchdesk ``check_app_update``,
    which calls ``core.check_app_update(channel=...)`` and reports
    through a queue that ``poll_app_update`` drains.
    """

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, channel, parent=None):
        super().__init__(parent)
        self._channel = channel

    def run(self):
        try:
            info = core.check_app_update(channel=self._channel)
        except Exception as error:  # queue "check_error" in benchdesk
            self.failed.emit(str(error))
            return
        self.done.emit(info)

# Project string fields shown as line edits: (key, label, picker) with
# picker "dir", "file" or None. Mirrors the benchdesk field() calls
# for build_dir/game/source/ref (project setup), presentmon
# (settings) and code/only (run controls); name/root are the other
# PROJECT_DEFAULTS string keys a user edits by hand.
_PROJECT_FIELDS = (
    ("name", "Project name", None),
    ("root", "Kit root folder", "dir"),
    ("build_dir", "Build destination", "dir"),
    ("game", "Game executable", "file"),
    ("presentmon", "PresentMon executable", "file"),
    ("source", "Git or release URL / source folder", "dir"),
    ("ref", "Tag or commit", None),
    ("code", "Run code (optional)", None),
    ("only", "Run scope", None),
)

# Overlay fallbacks when bench_theme is older than the helpers or a
# theme file cannot be read (Tk falls back to empty BackgroundTokens).
_FALLBACK_ANCHORS = ("nw", "n", "ne", "e", "se", "s", "sw", "w", "center")
_FALLBACK_MODES = ("stretch", "tile", "cover", "native")
_IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;All files (*)"


class SettingsPage(QWidget):
    """Output/tools, preferences, kit-file editor, project form and
    custom-theme editor, in that order inside the scroll area.

    Simplified versus Tk: the kit editor keeps its text while the
    same file (same config root and filename) stays selected, which
    replaces benchdesk's editor_view capture across re-renders, and
    per-theme contrast warnings are not shown because they live in
    benchdesk registries this module must not import. The update
    channel combo from W4 is kept next to the Include prereleases
    checkbox; both controls write the same normalized state key.
    """

    def __init__(self, window):
        super().__init__()
        self.window = window
        self._loading = False
        self._slug_suggested = ""
        self._custom_themes = []  # [(slug, display name, path), ...]
        self.project_fields = {}
        self._kit_files_map = {}  # picker label -> filename, in picker order
        self._kit_config_root = None  # Path under which kit files live
        self._kit_editor_file = None  # filename currently shown in the editor
        self._kit_editor_root = None  # config root the editor text belongs to
        self._update_worker = None
        self._build_ui()
        self.refresh()

    # -- window helpers -------------------------------------------------

    def _state(self):
        state = getattr(self.window, "state", None)
        return state if isinstance(state, dict) else {}

    def _project(self):
        project = getattr(self.window, "project", None)
        return project if isinstance(project, dict) else None

    def _is_activity(self):
        # benchdesk.Studio.activity: the active project is activity mode.
        project = self._project()
        return bool(project) and str(project.get("mode") or "") == "activity"

    def _is_fairbench(self):
        # benchdesk.Studio.fairbench: normalized test kit is "fairbench".
        project = self._project()
        if not project:
            return False
        normalize = getattr(core, "normalize_test_kit", None)
        if callable(normalize):
            return normalize(project.get("test_kit")) == "fairbench"
        return str(project.get("test_kit") or "").strip().lower() == "fairbench"

    def _kit_path(self):
        # benchdesk.Studio.kit: Path(project["root"]).
        project = self._project()
        root = str(project.get("root") or "") if project else ""
        return Path(root) if root else None

    def _save(self):
        save = getattr(self.window, "save", None)
        if callable(save):
            save()

    def _set_status(self, text):
        set_status = getattr(self.window, "set_status", None)
        if callable(set_status):
            set_status(text)

    def _apply_theme(self, name=None):
        apply_theme = getattr(self.window, "apply_theme", None)
        if callable(apply_theme):
            apply_theme(name)

    def _window_theme_name(self):
        value = getattr(self.window, "theme_name", None)
        if callable(value):
            value = value()
        if isinstance(value, str) and value:
            return value
        return str(self._state().get("theme") or "")

    def _active_custom_slug(self):
        value = self._window_theme_name()
        prefix = getattr(bench_theme, "CUSTOM_PREFIX", "custom:")
        if isinstance(value, str) and value.startswith(prefix):
            return value[len(prefix):] or None
        return None

    # -- construction ---------------------------------------------------

    def _build_ui(self):
        # The groups are taller than the window at minimum sizes;
        # without a scroll area the layout compresses rows into each
        # other (clipped edits, overlapping labels). Order follows
        # benchdesk settings() with the W4 groups kept below: Output
        # and tools, Studio preferences, Kit file, Project, Custom
        # themes.
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(12)
        layout.addWidget(self._build_output_group())
        layout.addWidget(self._build_preferences_group())
        layout.addWidget(self._build_kit_group())
        layout.addWidget(self._build_project_group())
        layout.addWidget(self._build_custom_themes_group())
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("settingsScrollArea")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        self.scroll_area = scroll
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 0)
        outer.setSpacing(8)
        outer.addWidget(self._build_header())
        outer.addWidget(scroll)

    def _build_header(self):
        # benchdesk page_header: a bordered card with glyph, page title
        # and the active kit name on the right.
        frame = QFrame(self)
        frame.setObjectName("PageHeader")
        header = QHBoxLayout(frame)
        header.setContentsMargins(12, 8, 12, 8)
        palette = getattr(self.window, "palette", None)
        palette = palette if isinstance(palette, dict) else {}
        accent = str(palette.get("accent") or "#83d6f4")
        try:
            from studio_qt.widgets import glyph_label

            header.addWidget(glyph_label("settings", 23, accent, frame))
        except Exception:  # noqa: BLE001 - icon is cosmetic only
            pass
        title = QLabel("Settings", frame)
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)
        project = self._project() or {}
        kit = QLabel(str(project.get("name") or ""), frame)
        kit.setObjectName("Muted")
        header.addWidget(kit)
        return frame

    def _build_output_group(self):
        # benchdesk settings() "Output and tools" card: the ZIP output
        # folder field (project key "zip_output", folder picker), its
        # caption, Open ZIP folder / Open run logs on the left and
        # Save project on the right (save_notice).
        group = QGroupBox("Output and tools")
        form = QFormLayout(group)
        zip_row = QWidget()
        zip_layout = QHBoxLayout(zip_row)
        zip_layout.setContentsMargins(0, 0, 0, 0)
        self.zip_output_edit = QLineEdit()
        self.zip_output_edit.setObjectName("zipOutputEdit")
        self.zip_output_edit.editingFinished.connect(self._commit_zip_output)
        zip_layout.addWidget(self.zip_output_edit, 1)
        self.zip_output_browse = QPushButton("Browse")
        self.zip_output_browse.setObjectName("zipOutputBrowse")
        self.zip_output_browse.clicked.connect(self._browse_zip_output)
        zip_layout.addWidget(self.zip_output_browse)
        form.addRow("ZIP output folder", zip_row)
        form.addRow(QLabel(ZIP_OUTPUT_CAPTION))
        actions = QHBoxLayout()
        self.open_zip_folder_button = QPushButton("Open ZIP folder")
        self.open_zip_folder_button.setObjectName("openZipFolderButton")
        self.open_zip_folder_button.clicked.connect(self._open_zip_folder)
        actions.addWidget(self.open_zip_folder_button)
        self.open_run_logs_button = QPushButton("Open run logs")
        self.open_run_logs_button.setObjectName("openRunLogsButton")
        self.open_run_logs_button.clicked.connect(self._open_run_logs)
        actions.addWidget(self.open_run_logs_button)
        actions.addStretch(1)
        self.save_project_button = QPushButton("Save project")
        self.save_project_button.setObjectName("saveProjectButton")
        self.save_project_button.clicked.connect(self._save_project)
        actions.addWidget(self.save_project_button)
        form.addRow(actions)
        return group

    def _build_project_group(self):
        group = QGroupBox("Project")
        form = QFormLayout(group)
        for key, label, picker in _PROJECT_FIELDS:
            edit = QLineEdit()
            edit.setObjectName(f"project_{key}")
            edit.editingFinished.connect(
                lambda key=key: self._commit_project_field(key))
            self.project_fields[key] = edit
            if picker is None:
                form.addRow(label, edit)
            else:
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.addWidget(edit, 1)
                browse = QPushButton("Browse")
                browse.setObjectName(f"project_{key}_browse")
                browse.clicked.connect(
                    lambda _checked=False, key=key: self._browse_project_field(key))
                row_layout.addWidget(browse)
                form.addRow(label, row)
        # Test kit: labels from core.TEST_KITS, stored via
        # core.set_project_test_kit (normalize + write project key).
        self.test_kit_combo = QComboBox()
        self.test_kit_combo.setObjectName("testKitCombo")
        for _key, kit_label in core.TEST_KITS:
            self.test_kit_combo.addItem(kit_label)
        self.test_kit_combo.currentIndexChanged.connect(self._on_test_kit_changed)
        form.addRow("Test kit", self.test_kit_combo)
        return group

    def _build_preferences_group(self):
        # benchdesk settings() preferences card: Automatic updates,
        # Include prereleases and Animate launcher checkboxes with
        # Check for updates on the right. The W4 update-channel combo
        # is kept below the checkboxes; both channel controls write
        # the same normalized state key through _store_update_channel.
        group = QGroupBox("Studio preferences")
        layout = QVBoxLayout(group)
        checks_row = QHBoxLayout()
        self.auto_update_check = QCheckBox("Automatic updates")
        self.auto_update_check.setObjectName("autoUpdateCheck")
        self.auto_update_check.toggled.connect(self._on_auto_update_toggled)
        checks_row.addWidget(self.auto_update_check)
        self.include_prereleases_check = QCheckBox("Include prereleases")
        self.include_prereleases_check.setObjectName("includePrereleasesCheck")
        self.include_prereleases_check.toggled.connect(
            self._on_include_prereleases_toggled)
        checks_row.addWidget(self.include_prereleases_check)
        self.animate_launcher_check = QCheckBox("Animate launcher")
        self.animate_launcher_check.setObjectName("animateLauncherCheck")
        self.animate_launcher_check.toggled.connect(
            self._on_animate_launcher_toggled)
        checks_row.addWidget(self.animate_launcher_check)
        checks_row.addStretch(1)
        layout.addLayout(checks_row)
        channel_form = QFormLayout()
        self.update_channel_combo = QComboBox()
        self.update_channel_combo.setObjectName("updateChannelCombo")
        self.update_channel_combo.addItems(list(UPDATE_CHANNELS))
        self.update_channel_combo.currentIndexChanged.connect(
            self._on_update_channel_changed)
        channel_form.addRow("Update channel", self.update_channel_combo)
        layout.addLayout(channel_form)
        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.check_updates_button = QPushButton("Check for updates")
        self.check_updates_button.setObjectName("checkUpdatesButton")
        self.check_updates_button.clicked.connect(self._check_for_updates)
        button_row.addWidget(self.check_updates_button)
        layout.addLayout(button_row)
        return group

    def _build_kit_group(self):
        # benchdesk settings() kit-file box: a readonly picker over
        # list(files), a monospace editor loaded via core.read_text,
        # Save kit settings (primary there) and Open Kit Folder.
        group = QGroupBox("Kit file")
        layout = QVBoxLayout(group)
        picker_row = QHBoxLayout()
        self.kit_file_combo = QComboBox()
        self.kit_file_combo.setObjectName("kitFileCombo")
        self.kit_file_combo.currentIndexChanged.connect(
            self._on_kit_file_changed)
        picker_row.addWidget(self.kit_file_combo, 1)
        layout.addLayout(picker_row)
        self.kit_file_editor = QPlainTextEdit()
        self.kit_file_editor.setObjectName("kitFileEditor")
        self.kit_file_editor.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.kit_file_editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.NoWrap)
        self.kit_file_editor.setMinimumHeight(240)
        layout.addWidget(self.kit_file_editor)
        actions = QHBoxLayout()
        self.save_kit_settings_button = QPushButton("Save kit settings")
        self.save_kit_settings_button.setObjectName("saveKitSettingsButton")
        self.save_kit_settings_button.clicked.connect(self._save_kit_file)
        actions.addWidget(self.save_kit_settings_button)
        self.open_kit_folder_button = QPushButton("Open Kit Folder")
        self.open_kit_folder_button.setObjectName("openKitFolderButton")
        self.open_kit_folder_button.clicked.connect(self._open_kit_folder)
        actions.addWidget(self.open_kit_folder_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        return group

    def _build_custom_themes_group(self):
        group = QGroupBox("Custom themes")
        layout = QVBoxLayout(group)
        layout.addWidget(QLabel(
            "Create a theme from a built-in base. Leave the slug blank "
            "to derive it from the name."))
        create_form = QFormLayout()
        self.new_theme_name = QLineEdit()
        self.new_theme_name.setObjectName("newThemeName")
        self.new_theme_name.textChanged.connect(self._on_new_theme_name_changed)
        create_form.addRow("New theme name", self.new_theme_name)
        self.new_theme_slug = QLineEdit()
        self.new_theme_slug.setObjectName("newThemeSlug")
        create_form.addRow("Slug", self.new_theme_slug)
        self.new_theme_base = QComboBox()
        self.new_theme_base.setObjectName("newThemeBase")
        self.new_theme_base.addItems(list(BUILTIN_THEME_NAMES))
        active = self._window_theme_name()
        base_index = (self.new_theme_base.findText(active)
                      if active in BUILTIN_THEME_NAMES else -1)
        self.new_theme_base.setCurrentIndex(
            base_index if base_index >= 0 else 0)
        create_form.addRow("Base theme", self.new_theme_base)
        layout.addLayout(create_form)
        create_row = QHBoxLayout()
        self.create_theme_button = QPushButton("Create theme")
        self.create_theme_button.setObjectName("createThemeButton")
        self.create_theme_button.clicked.connect(self._create_theme)
        create_row.addWidget(self.create_theme_button)
        self.reload_themes_button = QPushButton("Reload themes")
        self.reload_themes_button.setObjectName("reloadThemesButton")
        self.reload_themes_button.clicked.connect(self._reload_themes)
        create_row.addWidget(self.reload_themes_button)
        create_row.addStretch(1)
        layout.addLayout(create_row)
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(separator)
        layout.addWidget(QLabel(
            "Edit or delete a custom theme. Background image paths are "
            "absolute, or relative to the themes folder."))
        edit_form = QFormLayout()
        self.custom_theme_combo = QComboBox()
        self.custom_theme_combo.setObjectName("customThemeCombo")
        self.custom_theme_combo.currentIndexChanged.connect(
            self._on_custom_theme_selected)
        edit_form.addRow("Custom theme", self.custom_theme_combo)
        self.overlay_image = QLineEdit()
        self.overlay_image.setObjectName("overlayImage")
        image_row = QWidget()
        image_layout = QHBoxLayout(image_row)
        image_layout.setContentsMargins(0, 0, 0, 0)
        image_layout.addWidget(self.overlay_image, 1)
        self.overlay_browse_button = QPushButton("Browse")
        self.overlay_browse_button.setObjectName("overlayBrowseButton")
        self.overlay_browse_button.clicked.connect(self._browse_overlay_image)
        image_layout.addWidget(self.overlay_browse_button)
        edit_form.addRow("Background image", image_row)
        self.overlay_x = QSpinBox()
        self.overlay_x.setObjectName("overlayX")
        self.overlay_x.setRange(-10000, 10000)
        edit_form.addRow("X", self.overlay_x)
        self.overlay_y = QSpinBox()
        self.overlay_y.setObjectName("overlayY")
        self.overlay_y.setRange(-10000, 10000)
        edit_form.addRow("Y", self.overlay_y)
        self.overlay_anchor = QComboBox()
        self.overlay_anchor.setObjectName("overlayAnchor")
        self.overlay_anchor.addItems(
            list(getattr(bench_theme, "ANCHORS", _FALLBACK_ANCHORS)))
        edit_form.addRow("Anchor", self.overlay_anchor)
        self.overlay_mode = QComboBox()
        self.overlay_mode.setObjectName("overlayMode")
        self.overlay_mode.addItems(
            list(getattr(bench_theme, "BACKGROUND_MODES", _FALLBACK_MODES)))
        edit_form.addRow("Mode", self.overlay_mode)
        self.overlay_opacity = QDoubleSpinBox()
        self.overlay_opacity.setObjectName("overlayOpacity")
        self.overlay_opacity.setRange(0.0, 1.0)
        self.overlay_opacity.setSingleStep(0.05)
        self.overlay_opacity.setDecimals(2)
        edit_form.addRow("Opacity", self.overlay_opacity)
        layout.addLayout(edit_form)
        overlay_row = QHBoxLayout()
        self.apply_overlay_button = QPushButton("Apply overlay")
        self.apply_overlay_button.setObjectName("applyOverlayButton")
        self.apply_overlay_button.clicked.connect(self._apply_overlay)
        overlay_row.addWidget(self.apply_overlay_button)
        self.delete_theme_button = QPushButton("Delete theme")
        self.delete_theme_button.setObjectName("deleteThemeButton")
        self.delete_theme_button.clicked.connect(self._delete_theme)
        overlay_row.addWidget(self.delete_theme_button)
        overlay_row.addStretch(1)
        layout.addLayout(overlay_row)
        self._overlay_widgets = [
            self.custom_theme_combo, self.overlay_image,
            self.overlay_browse_button, self.overlay_x, self.overlay_y,
            self.overlay_anchor, self.overlay_mode, self.overlay_opacity,
            self.apply_overlay_button, self.delete_theme_button,
        ]
        return group

    # -- refresh ----------------------------------------------------------

    def refresh(self):
        """Repopulate every control from window.project/state.

        Guarded by _loading (handlers return early while it is set),
        so repopulating never writes back or calls window.save().
        The create-theme name/slug fields are left as typed, matching
        the Tk page, which only refreshes the picker and overlay.
        """
        self._loading = True
        try:
            self._refresh_output()
            self._refresh_preferences()
            self._refresh_kit_files()
            self._refresh_project_fields()
            self._refresh_custom_themes()
        finally:
            self._loading = False

    def _refresh_output(self):
        project = self._project()
        has_project = project is not None
        value = project.get("zip_output", "") if has_project else ""
        self.zip_output_edit.setText("" if value is None else str(value))
        self.zip_output_edit.setEnabled(has_project)
        self.zip_output_browse.setEnabled(has_project)

    def _refresh_project_fields(self):
        project = self._project()
        has_project = project is not None
        for key, edit in self.project_fields.items():
            value = project.get(key, "") if has_project else ""
            edit.setText("" if value is None else str(value))
            edit.setEnabled(has_project)
        # Test kit index from the normalized stored key.
        current_key = core.project_test_kit(project) if has_project else "standard"
        index = 0
        for position, (kit_key, _label) in enumerate(core.TEST_KITS):
            if kit_key == current_key:
                index = position
                break
        self.test_kit_combo.setCurrentIndex(index)
        self.test_kit_combo.setEnabled(has_project)

    def _refresh_preferences(self):
        state = self._state()
        self.auto_update_check.setChecked(bool(state.get("auto_update", True)))
        channel = _normalize_update_channel(state.get("update_channel", "stable"))
        self.include_prereleases_check.setChecked(channel == "prerelease")
        index = self.update_channel_combo.findText(channel)
        if index >= 0:
            self.update_channel_combo.setCurrentIndex(index)
        # benchdesk load_library defaults animate_launcher to True.
        self.animate_launcher_check.setChecked(
            bool(state.get("animate_launcher", True)))

    # -- kit file editor ----------------------------------------------------

    def _kit_files(self):
        """(config root, {picker label: filename}) as in benchdesk settings().

        The fairbench branch resolves its root through
        ``core.fairbench_project_root(project) or kit`` and filters
        its map to existing files (benchdesk raises there when no
        file is found; the Qt page instead shows an empty, disabled
        picker so it still loads). The activity branch filters its
        map the same way. The custom branch is unfiltered.
        """
        project = self._project()
        kit = self._kit_path()
        if self._is_fairbench():
            root = core.fairbench_project_root(project) or kit
            files = {label: name for label, name in _FAIRBENCH_KIT_FILES.items()
                     if root is not None and (root / name).is_file()}
            return root, files
        if self._is_activity():
            files = {label: name for label, name in _ACTIVITY_KIT_FILES.items()
                     if kit is not None and (kit / name).is_file()}
            return kit, files
        return kit, dict(_CUSTOM_KIT_FILES)

    def _selected_kit_filename(self):
        filename = self.kit_file_combo.currentData()
        if isinstance(filename, str) and filename:
            return filename
        return self._kit_files_map.get(self.kit_file_combo.currentText())

    def _refresh_kit_files(self):
        """Rebuild the kit picker; reload the editor only on change.

        Simplified editor_view capture: while the same file (same
        config root and filename) stays selected, the editor text is
        kept as-is, so revisiting the page never clobbers unsaved
        edits. A different selection, a different config root, or a
        forced load on project change reloads via core.read_text.
        """
        previous = self._selected_kit_filename()
        root, files = self._kit_files()
        self._kit_config_root = root
        self._kit_files_map = dict(files)
        filenames = list(files.values())
        target = previous if previous in filenames else (
            filenames[0] if filenames else None)
        self.kit_file_combo.blockSignals(True)
        try:
            self.kit_file_combo.clear()
            for label, filename in files.items():
                self.kit_file_combo.addItem(label, filename)
            if target is not None:
                self.kit_file_combo.setCurrentIndex(filenames.index(target))
        finally:
            self.kit_file_combo.blockSignals(False)
        has_files = target is not None
        self.kit_file_combo.setEnabled(has_files)
        self.kit_file_editor.setEnabled(has_files)
        self.save_kit_settings_button.setEnabled(has_files)
        if not has_files:
            self.kit_file_editor.setPlainText("")
            self._kit_editor_file = None
            self._kit_editor_root = None
            return
        if target != self._kit_editor_file or root != self._kit_editor_root:
            self._load_kit_editor(target)

    def _load_kit_editor(self, filename):
        root = self._kit_config_root
        if root is None or not filename:
            self.kit_file_editor.setPlainText("")
            self._kit_editor_file = None
            self._kit_editor_root = None
            return
        try:
            text = core.read_text(root / filename)
        except (OSError, ValueError) as error:
            # Guarded like benchdesk's safely(load): report through
            # the status line instead of a modal, so page refresh
            # can never block on a dialog.
            self.kit_file_editor.setPlainText("")
            self._kit_editor_file = None
            self._kit_editor_root = None
            self._set_status(f"Could not load {filename}: {error}")
            return
        self.kit_file_editor.setPlainText(text)
        self._kit_editor_file = filename
        self._kit_editor_root = root

    def _on_kit_file_changed(self, index):
        if self._loading or index < 0:
            return
        filename = self._selected_kit_filename()
        if filename is None:
            return
        if (filename == self._kit_editor_file
                and self._kit_config_root == self._kit_editor_root):
            return  # same file re-selected: keep unsaved edits
        self._load_kit_editor(filename)

    def _save_kit_file(self):
        # Mirror benchdesk save_file(): JSON files must parse, a
        # custom benchkit.json must declare version 1, and the write
        # goes through core.atomic_text (utf-8-sig for .ps1 runners).
        filename = self._selected_kit_filename()
        if not filename or self._kit_config_root is None:
            self._show_error("Save kit settings",
                             "Select a kit file to save.")
            return
        contents = self.kit_file_editor.toPlainText()
        if filename.endswith(".json"):
            try:
                parsed = json.loads(contents)
            except (ValueError, RecursionError) as error:
                self._show_error("Save kit settings", str(error))
                return
            if filename == "benchkit.json" and (
                    not isinstance(parsed, dict) or parsed.get("version") != 1):
                self._show_error("Save kit settings",
                                 "A custom kit must declare version 1.")
                return
        try:
            core.atomic_text(
                self._kit_config_root / filename, contents,
                "utf-8-sig" if filename.endswith(".ps1") else "utf-8")
        except OSError as error:
            self._show_error("Save kit settings", str(error))
            return
        self._kit_editor_file = filename
        self._kit_editor_root = self._kit_config_root
        self._save()
        self._set_status(f"Saved {filename}")

    def _open_kit_folder(self):
        # benchdesk open_kit_folder(): save first, then the project
        # root must be an existing directory.
        self._save()
        folder = self._kit_path()
        if folder is None or not folder.is_dir():
            self._show_error("Open Kit Folder",
                             "The kit folder does not exist.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # -- project and preference handlers ----------------------------------

    def _store_zip_output(self):
        """Write the ZIP edit into project["zip_output"] (no save)."""
        project = self._project()
        if project is None:
            return False
        # benchdesk save() strips field values before storing.
        project["zip_output"] = self.zip_output_edit.text().strip()
        return True

    def _commit_zip_output(self):
        if self._loading:
            return
        if self._store_zip_output():
            self._save()

    def _browse_zip_output(self):
        path = QFileDialog.getExistingDirectory(
            self, "Browse", self.zip_output_edit.text().strip())
        if path:
            self.zip_output_edit.setText(path)
            self._commit_zip_output()

    def _save_project(self):
        # benchdesk save_notice(): save() then status "Project saved".
        if not self._loading:
            self._store_zip_output()
        self._save()
        self._set_status("Project saved")

    def _open_zip_folder(self):
        # Mirror benchdesk open_zip_folder(): save first, create a
        # custom folder, else the activity zips folder or the
        # validate_paths benchmark-results folder, and require the
        # resolved folder to exist.
        self._store_zip_output()
        self._save()
        project = self._project()
        if project is None:
            self._show_error("Open ZIP folder", "No project is selected.")
            return
        # core.zip_output_folder indexes project["mode"] for a custom
        # folder; normalized projects always carry it, stubs may not.
        project.setdefault("mode", "custom")
        try:
            folder = core.zip_output_folder(project)
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
            elif self._is_activity():
                kit = self._kit_path()
                if kit is None:
                    raise ValueError("The kit folder does not exist.")
                folder = kit / "zips"
            else:
                work = core.validate_paths(
                    project, game_required=False, check_game=False)
                kit = self._kit_path()
                folder = work / "benchmark-results" / (kit.name if kit else "")
            if not folder.is_dir():
                raise ValueError("The kit has not produced any ZIPs yet.")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            self._show_error("Open ZIP folder", str(error))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_run_logs(self):
        # Mirror benchdesk open_run_logs(): kit/studio-logs, created
        # when possible, falling back to the kit folder itself.
        kit = self._kit_path()
        if kit is None:
            self._show_error("Open run logs", "The kit folder does not exist.")
            return
        target = kit / "studio-logs"
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        folder = target if target.is_dir() else kit
        if not folder.is_dir():
            self._show_error("Open run logs", "The kit folder does not exist.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _commit_project_field(self, key):
        if self._loading:
            return
        project = self._project()
        if project is None:
            return
        # benchdesk save() strips field values before storing.
        project[key] = self.project_fields[key].text().strip()
        self._save()

    def _browse_project_field(self, key):
        picker = dict((field_key, kind)
                      for field_key, _label, kind in _PROJECT_FIELDS)[key]
        edit = self.project_fields[key]
        start = edit.text().strip()
        if picker == "dir":
            path = QFileDialog.getExistingDirectory(
                self, "Browse", start)
        else:
            file_filter = ("Windows executable (*.exe);;All files (*)"
                           if core.WINDOWS else "All files (*)")
            path, _selected = QFileDialog.getOpenFileName(
                self, "Browse", start, file_filter)
        if path:
            edit.setText(path)
            self._commit_project_field(key)

    def _on_test_kit_changed(self, index):
        if self._loading or index < 0:
            return
        project = self._project()
        if project is None or index >= len(core.TEST_KITS):
            return
        core.set_project_test_kit(project, core.TEST_KITS[index][0])
        self._save()

    def _on_auto_update_toggled(self, checked):
        if self._loading:
            return
        self._state()["auto_update"] = bool(checked)
        if hasattr(self.window, "auto_update"):
            try:
                self.window.auto_update = bool(checked)
            except (AttributeError, TypeError):
                pass
        self._save()

    def _mirror_window_attr(self, name, value):
        """Set window.<name> only when the window already has it."""
        if hasattr(self.window, name):
            try:
                setattr(self.window, name, value)
            except (AttributeError, TypeError):
                pass

    def _store_update_channel(self, channel):
        """Normalize and store the channel; sync both channel controls."""
        normalized = _normalize_update_channel(channel)
        self._state()["update_channel"] = normalized
        self._mirror_window_attr("update_channel", normalized)
        self.include_prereleases_check.blockSignals(True)
        try:
            self.include_prereleases_check.setChecked(normalized == "prerelease")
        finally:
            self.include_prereleases_check.blockSignals(False)
        index = self.update_channel_combo.findText(normalized)
        if index >= 0:
            self.update_channel_combo.blockSignals(True)
            try:
                self.update_channel_combo.setCurrentIndex(index)
            finally:
                self.update_channel_combo.blockSignals(False)
        return normalized

    def _on_update_channel_changed(self, index):
        if self._loading or index < 0:
            return
        channel = self.update_channel_combo.currentText()
        if channel not in UPDATE_CHANNELS:
            return
        self._store_update_channel(channel)
        self._save()

    def _on_include_prereleases_toggled(self, checked):
        if self._loading:
            return
        # benchdesk wires the checkbox to set_update_channel with
        # "prerelease" when checked and "stable" otherwise.
        self._store_update_channel("prerelease" if checked else "stable")
        self._save()

    def _on_animate_launcher_toggled(self, checked):
        if self._loading:
            return
        # benchdesk set_launcher_motion(): state key plus save (its
        # sync_motion() call has no Qt window counterpart here).
        self._state()["animate_launcher"] = bool(checked)
        self._mirror_window_attr("animate_launcher", bool(checked))
        self._save()

    def _current_update_channel(self):
        raw = getattr(self.window, "update_channel", None)
        if callable(raw):
            try:
                raw = raw()
            except Exception:
                raw = None
        if raw is None:
            raw = self._state().get("update_channel", "stable")
        return _normalize_update_channel(raw)

    def _check_for_updates(self):
        # Mirror benchdesk check_app_update(manual=True): guard a
        # check already running, announce the manual check, and run
        # core.check_app_update(channel=...) on a worker thread.
        if self._update_worker is not None:
            self._set_status("Already checking for app updates")
            return
        self._set_status("Checking GitHub for app updates…")
        worker = _UpdateCheckWorker(self._current_update_channel(), self)
        self._update_worker = worker
        self.check_updates_button.setEnabled(False)
        worker.done.connect(self._on_update_check_done)
        worker.failed.connect(self._on_update_check_failed)
        worker.finished.connect(
            lambda worker=worker: self._on_update_thread_finished(worker))
        worker.start()

    def _on_update_thread_finished(self, worker):
        if self._update_worker is worker:
            self._update_worker = None
        self.check_updates_button.setEnabled(True)
        worker.deleteLater()

    def _on_update_check_done(self, info):
        # Mirror poll_app_update "check_done" with manual=True, as a
        # result dialog naming the latest and current versions.
        if info:
            if isinstance(info, dict):
                version = info.get("version") or info.get("tag") or ""
            else:
                version = str(info)
            text = (f"Update available: LUNA Benchmark Studio v{version} "
                    f"(current v{core.APP_VERSION}).")
            self._set_status(text)
            QMessageBox.information(self, "Update available", text)
        else:
            text = f"LUNA Benchmark Studio v{core.APP_VERSION} is up to date"
            self._set_status(text)
            QMessageBox.information(self, "Up to date", text)

    def _on_update_check_failed(self, message):
        # Mirror poll_app_update "check_error" with manual=True.
        self._set_status("Could not check for app updates")
        self._show_error("Could not check for app updates", message)

    # -- custom themes ------------------------------------------------------

    def _list_custom_themes(self):
        """[(slug, display name, path), ...] from core.DATA/themes.

        Primary source is bench_theme.list_custom_themes (the same
        discovery benchdesk uses). studio_qt.theme is only consulted
        when that helper is unavailable, so a future W1 helper can
        never change this page's data shape underneath it.
        """
        lister = getattr(bench_theme, "list_custom_themes", None)
        if callable(lister):
            try:
                found = lister(core.DATA, builtin_names=BUILTIN_THEME_NAMES)
            except TypeError:
                found = lister(core.DATA)
            return [(str(slug), str(name), path)
                    for slug, name, path in found]
        try:
            from studio_qt.theme import custom_theme_names
        except Exception:
            return []
        if not callable(custom_theme_names):
            return []
        try:
            names = custom_theme_names(core.DATA)
        except Exception:
            return []
        return [(str(slug), str(name), None) for slug, name in names]

    def _selected_custom_slug(self):
        slug = self.custom_theme_combo.currentData()
        if isinstance(slug, str) and slug:
            return slug
        text = self.custom_theme_combo.currentText()
        for known_slug, name, _path in self._custom_themes:
            if name == text or known_slug == text:
                return known_slug
        return None

    def _refresh_custom_themes(self, select_slug=None):
        """Rebuild the custom-theme combo and overlay fields.

        Selection mirrors Tk _refresh_custom_theme_controls: the
        requested slug when valid, else the current selection, else
        the active custom theme, else the first theme.
        """
        previous = self._selected_custom_slug()
        self._custom_themes = self._list_custom_themes()
        slugs = [slug for slug, _name, _path in self._custom_themes]
        slug = select_slug if select_slug in slugs else None
        if slug is None and previous in slugs:
            slug = previous
        if slug is None:
            active = self._active_custom_slug()
            if active in slugs:
                slug = active
            elif slugs:
                slug = slugs[0]
        self.custom_theme_combo.blockSignals(True)
        try:
            self.custom_theme_combo.clear()
            for theme_slug, display_name, _path in self._custom_themes:
                self.custom_theme_combo.addItem(display_name, theme_slug)
            if slug is not None:
                self.custom_theme_combo.setCurrentIndex(slugs.index(slug))
        finally:
            self.custom_theme_combo.blockSignals(False)
        has_theme = slug is not None
        for widget in self._overlay_widgets:
            widget.setEnabled(has_theme)
        self._load_overlay_fields(slug)
        return slug

    def _load_overlay_fields(self, slug):
        """Show the resolved background tokens of one custom theme."""
        background = None
        if slug:
            path = None
            for theme_slug, _name, theme_path in self._custom_themes:
                if theme_slug == slug:
                    path = theme_path
                    break
            if path is not None:
                try:
                    background = bench_theme.load_theme_file(path).background
                except (OSError, ValueError, RecursionError, AttributeError):
                    background = None
        if background is None:
            background = bench_theme.BackgroundTokens()
        self.overlay_image.setText(background.image or "")
        self.overlay_x.setValue(int(background.x))
        self.overlay_y.setValue(int(background.y))
        self._set_combo_text(self.overlay_anchor, background.anchor)
        self._set_combo_text(self.overlay_mode, background.mode)
        self.overlay_opacity.setValue(float(background.opacity))

    @staticmethod
    def _set_combo_text(combo, value):
        text = "" if value is None else str(value)
        index = combo.findText(text)
        if index < 0:
            combo.addItem(text)
            index = combo.count() - 1
        combo.setCurrentIndex(index)

    def _on_custom_theme_selected(self, index):
        if self._loading or index < 0:
            return
        self._load_overlay_fields(self._selected_custom_slug())

    def _on_new_theme_name_changed(self, text):
        # Mirror Tk suggest_slug wiring: follow the name only while
        # the slug is blank or still holds our last suggestion.
        if self._loading:
            return
        try:
            suggested = bench_theme.suggest_slug(text)
        except (ValueError, AttributeError):
            suggested = ""
        if self.new_theme_slug.text() in ("", self._slug_suggested):
            self.new_theme_slug.setText(suggested)
            self._slug_suggested = suggested

    def _show_error(self, title, text):
        QMessageBox.critical(self, title, text)

    def _create_theme(self):
        name = self.new_theme_name.text().strip()
        slug_text = self.new_theme_slug.text().strip()
        base = self.new_theme_base.currentText() or None
        try:
            # bench_theme.create_custom_theme validates and writes the
            # file itself (save_theme_file inside), as at HEAD.
            spec, _path = bench_theme.create_custom_theme(
                core.DATA, name, slug_text or None, extends=base,
                builtin_names=BUILTIN_THEME_NAMES)
        except (OSError, ValueError) as error:
            self._show_error("Create custom theme", str(error))
            return
        slug = spec.slug
        self._refresh_custom_themes(select_slug=slug)
        self._apply_theme(f"custom:{slug}")
        self._set_status(f"Created custom theme {spec.name}")

    def _delete_theme(self):
        slug = self._selected_custom_slug()
        if not slug:
            self._show_error("Delete custom theme",
                             "Select a custom theme to delete.")
            return
        display = self.custom_theme_combo.currentText() or slug
        answer = QMessageBox.question(
            self, "Delete custom theme",
            f"Delete custom theme {display!r}? Its file in the themes "
            "folder will be removed. This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        was_active = self._active_custom_slug() == slug
        try:
            bench_theme.delete_custom_theme(core.DATA, slug)
        except (OSError, ValueError) as error:
            self._show_error("Delete custom theme", str(error))
            return
        self._refresh_custom_themes()
        if was_active:
            # Tk falls back to Lunar Dark when the active theme goes.
            self._apply_theme(DEFAULT_THEME_NAME)
        self._set_status(f"Deleted custom theme {display}")

    def _reload_themes(self):
        was_active = self._active_custom_slug()
        self._refresh_custom_themes()
        if was_active is not None and was_active not in [
                slug for slug, _name, _path in self._custom_themes]:
            self._apply_theme(DEFAULT_THEME_NAME)
        elif was_active is not None:
            self._apply_theme(f"custom:{was_active}")
        self._set_status(f"Reloaded custom themes ({len(self._custom_themes)})")

    def _browse_overlay_image(self):
        path, _selected = QFileDialog.getOpenFileName(
            self, "Browse background image",
            self.overlay_image.text().strip(), _IMAGE_FILTER)
        if path:
            self.overlay_image.setText(path)

    def _apply_overlay(self):
        slug = self._selected_custom_slug()
        if not slug:
            self._show_error("Save overlay", "Select a custom theme to edit.")
            return
        try:
            # Parse first: bench_theme validates before touching the
            # file, so a ValueError leaves the theme file untouched.
            updates = bench_theme.parse_background_form(
                self.overlay_image.text(), self.overlay_x.value(),
                self.overlay_y.value(), self.overlay_anchor.currentText(),
                self.overlay_mode.currentText(), self.overlay_opacity.value())
            spec, _path = bench_theme.update_custom_theme_background(
                core.DATA, slug, updates)
        except (OSError, ValueError) as error:
            self._show_error("Save overlay", str(error))
            return
        self._refresh_custom_themes(select_slug=slug)
        if self._active_custom_slug() == slug:
            self._apply_theme(f"custom:{slug}")
        self._set_status(f"Saved background overlay for {spec.name}")
