"""Main window shell for the Qt Benchmark Studio.

State handling mirrors ``benchdesk``: the saved state comes from
``bench_core.read_saved_state`` (normalized), a missing save seeds a
fresh library via ``bench_core.initial_state``, stale ``running``
queue rows are reset at startup, and ``save()`` writes
``<data dir>/projects.json`` through ``bench_core.write_json``.

Pages are imported statically from ``studio_qt.pages_<name>`` (class
``<Name>Page``, ``__init__(window)`` plus ``refresh()``) so the frozen
bundle collects them; a missing page module yields a centered-title
placeholder so the shell always runs.
"""
import sys
from pathlib import Path

import bench_core as core
import bench_theme
from studio_qt import theme as qt_theme
from studio_qt.widgets import glyph_icon, set_combo_value

# Static page imports (guarded): PyInstaller's analysis must see these
# names, so dynamic importlib loading is not used here.
try:
    from studio_qt.pages_builds import BuildsPage
except Exception:  # missing slice -> placeholder page
    BuildsPage = None
try:
    from studio_qt.pages_home import HomePage
except Exception:
    HomePage = None
try:
    from studio_qt.pages_results import ResultsPage
except Exception:
    ResultsPage = None
try:
    from studio_qt.pages_settings import SettingsPage
except Exception:
    SettingsPage = None

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMainWindow, QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

PAGE_NAMES = ("home", "builds", "results", "settings")
PAGE_TITLES = {"home": "Home", "builds": "Builds", "results": "Results", "settings": "Settings"}
# Freedesktop icon names per page, mirroring the Tk NAV_TABS glyphs.
# Each tuple is tried in order; _nav_icon falls back to an empty icon,
# so a theme missing every name still leaves working text buttons.
NAV_ICONS = {
    "home": ("go-home", "user-home"),
    "builds": ("system-runner", "applications-system"),
    "results": ("utilities-system-monitor", "document-chart"),
    "settings": ("preferences-system", "applications-system"),
}


def _nav_icon(name, color=None):
    """Nav glyph from the LUNA asset sheet, then a freedesktop fallback."""
    try:
        icon = glyph_icon(name, 18, color or "#acbed0")
        if not icon.isNull():
            return icon
    except Exception:  # a broken icon theme must never break the shell
        pass
    try:
        for icon_name in NAV_ICONS.get(name, ()):
            icon = QIcon.fromTheme(icon_name)
            if not icon.isNull():
                return icon
    except Exception:
        pass
    return QIcon()


def _placeholder_page(title):
    page = QWidget()
    box = QVBoxLayout(page)
    box.addStretch(1)
    label = QLabel(title, page)
    label.setObjectName("Heading")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.addWidget(label)
    box.addStretch(1)
    return page


PAGE_CLASSES = {"home": HomePage, "builds": BuildsPage,
              "results": ResultsPage, "settings": SettingsPage}


def _load_page(name, window):
    page_class = PAGE_CLASSES.get(name)
    if page_class is None:
        return _placeholder_page(PAGE_TITLES[name])
    return page_class(window)


def _fresh_state():
    try:
        fresh = core.initial_state()
    except Exception:  # a broken bundle must never brick shell startup
        fresh = {}
    return core.normalize_state(fresh if isinstance(fresh, dict) else {})


def _load_state():
    saved = core.read_saved_state(core.DATA / "projects.json")
    if saved is not None:
        return core.normalize_state(saved)
    return _fresh_state()


class MainWindow(QMainWindow):
    """Sidebar + stacked-pages shell shared by every studio page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"LUNA Benchmark Studio {core.APP_VERSION}")
        self.resize(1210, 790)
        self.setMinimumSize(980, 720)
        self.state = _load_state()
        for item in self.state.get("projects", []):
            if isinstance(item, dict):
                core.project_test_kit(item)
                core.project_run_queue(item)
                item.setdefault("local_builds", [])
        # No job can be live before the first window; a saved "running" row is stale.
        if core.reset_stale_queue_running(self.state):
            self.save()
        self.theme_name = qt_theme.normalize_theme_value(self.state.get("theme"), core.DATA)
        resolved = qt_theme.resolve_theme(self.theme_name, core.DATA)
        self.palette = resolved["palette"]
        self.layout = resolved["layout"]
        self._resolved_theme = resolved
        self.pages = {}
        self.nav_buttons = {}
        self._theme_by_display = {}
        self._logo_label = None
        self._background_label = None
        self.central_widget = None
        self._bg_timer = None
        self._bg_shown = False
        self._build_ui()
        self.apply_theme(self.theme_name, save=False)
        self.show_page("home")

    @property
    def project(self):
        """Active project dict, or an empty dict when there is none."""
        projects = self.state.get("projects") or []
        active = self.state.get("active", -1)
        if isinstance(active, int) and 0 <= active < len(projects):
            return projects[active]
        return {}

    def save(self):
        """Write the in-memory state to <data dir>/projects.json."""
        path = core.DATA / "projects.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        core.write_json(path, self.state)

    def set_status(self, text):
        self.status_label.setText(str(text))

    def show_page(self, name):
        """Show one page and refresh it; unknown names change nothing."""
        page = self.pages.get(name)
        if page is None:
            return None
        self.stack.setCurrentWidget(page)
        for page_name, button in self.nav_buttons.items():
            button.setChecked(page_name == name)
        self._refresh_nav_icons()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()
        return page

    def apply_theme(self, name=None, save=True):
        """Resolve and apply a theme; update state and (by default) save.

        ``name`` is a stored value (built-in name or ``custom:<slug>``);
        display names and bare slugs are accepted too. Passing
        ``save=False`` applies without writing projects.json (startup).
        Returns the resolved theme dict.
        """
        stored = qt_theme.normalize_theme_value(
            self.theme_name if name is None else name, core.DATA)
        self.theme_name = stored
        self.state["theme"] = stored
        app = QApplication.instance()
        if app is not None:
            resolved = qt_theme.apply_to_app(app, stored, core.DATA)
        else:
            resolved = qt_theme.resolve_theme(stored, core.DATA)
            self.setStyleSheet(qt_theme.stylesheet(resolved["palette"], resolved["layout"]))
        self.palette = resolved["palette"]
        self.layout = resolved["layout"]
        self._resolved_theme = resolved
        width = int(resolved["layout"].get("sidebar_width") or 0)
        if width > 0:
            self.sidebar.setFixedWidth(width)
        padding = int(resolved["layout"].get("sidebar_padding") or 0)
        self._side_layout.setContentsMargins(padding, padding, padding, padding)
        self._sync_theme_picker()
        self._refresh_logo()
        self._refresh_background()
        self._refresh_nav_icons()
        if save:
            self.save()
        return resolved

    def _separator(self):
        """Thin themed rule between sidebar sections (Tk separator)."""
        line = QFrame(self.sidebar)
        line.setObjectName("Separator")
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(1)
        return line

    def _refresh_nav_icons(self):
        """Tint nav glyphs: checked page accent, others muted (Tk nav art)."""
        palette = self.palette if isinstance(getattr(self, "palette", None), dict) else {}
        active = str(palette.get("accent") or "#83d6f4")
        idle = str(palette.get("muted") or "#acbed0")
        for name, button in getattr(self, "nav_buttons", {}).items():
            button.setIcon(_nav_icon(name, active if button.isChecked() else idle))
            button.setIconSize(QSize(18, 18))

    def refresh_project_picker(self):
        """Rebuild the project picker from state (pages call after edits)."""
        self._sync_project_picker()

    def refresh_pages(self):
        """Call ``refresh()`` on every page that provides one."""
        for page in self.pages.values():
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                refresh()

    def _display_for_stored(self, stored):
        for display, value in self._theme_by_display.items():
            if value == stored:
                return display
        return stored if stored in qt_theme.BUILTIN_NAMES else qt_theme.DEFAULT_THEME

    def _sync_theme_picker(self):
        entries = qt_theme.picker_entries(core.DATA)
        self._theme_by_display = {display: stored for display, stored in entries}
        self.theme_picker.blockSignals(True)
        try:
            self.theme_picker.clear()
            self.theme_picker.addItems([display for display, _stored in entries])
            set_combo_value(self.theme_picker, self._display_for_stored(self.theme_name))
        finally:
            self.theme_picker.blockSignals(False)

    def _sync_project_picker(self):
        projects = self.state.get("projects") or []
        names = [str(item.get("name") or "Project") for item in projects]
        active = self.state.get("active", -1)
        self.project_picker.blockSignals(True)
        try:
            self.project_picker.clear()
            self.project_picker.addItems(names)
            self.project_picker.setCurrentIndex(active if 0 <= active < len(names) else -1)
        finally:
            self.project_picker.blockSignals(False)
        # Tk update_projects disables the project/run-kit pickers and the
        # Remove kit button while there are no project kits.
        self.project_picker.setEnabled(bool(projects))
        self._sync_run_kit_picker()
        remove_button = getattr(self, "remove_kit_button", None)
        if remove_button is not None:
            remove_button.setEnabled(bool(projects))

    def _sync_run_kit_picker(self):
        """Sync the run-kit picker with the active project (Tk update_projects)."""
        picker = getattr(self, "run_kit_picker", None)
        if picker is None:
            return
        projects = self.state.get("projects") or []
        picker.blockSignals(True)
        try:
            if projects:
                label = core.test_kit_label(core.project_test_kit(self.project))
                index = picker.findText(label)
                picker.setCurrentIndex(index if index >= 0 else -1)
            else:
                picker.setCurrentIndex(-1)
        finally:
            picker.blockSignals(False)
        picker.setEnabled(bool(projects))

    def _on_theme_picked(self, display):
        stored = self._theme_by_display.get(display)
        if stored:
            self.apply_theme(stored)

    def _on_project_picked(self, index):
        projects = self.state.get("projects") or []
        if not (0 <= index < len(projects)):
            return
        self.state["active"] = index
        self.save()
        # The theme is global state; reapplying keeps the picker in sync.
        self.apply_theme(self.theme_name, save=False)
        self._sync_run_kit_picker()
        self.refresh_pages()

    def _on_run_kit_picked(self, label):
        if not (self.state.get("projects") or []):
            return
        key = {text: item for item, text in core.TEST_KITS}.get(label)
        if key is None:
            return
        core.set_project_test_kit(self.project, key)
        self.save()
        self.refresh_pages()
        self.set_status(f"Test kit: {core.test_kit_label(self.project.get('test_kit'))}")

    def _on_add_kit(self):
        # Mirrors benchdesk.choose_kit + install_project: reuse the active
        # project's game exe when it still exists, import via
        # core.import_kit, inherit paths, append and activate the new kit.
        previous = dict(self.project) if (self.state.get("projects") or []) else {}
        game = previous.get("game") or None
        if game and not Path(game).is_file():
            game = None
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Add bench kit")
        dialog.setText("Import a kit folder or a kit ZIP/manifest file.")
        folder_button = dialog.addButton("Import folder", QMessageBox.ButtonRole.ActionRole)
        file_button = dialog.addButton("Import file", QMessageBox.ButtonRole.ActionRole)
        dialog.addButton(QMessageBox.StandardButton.Cancel)
        dialog.exec()
        clicked = dialog.clickedButton()
        if clicked == folder_button:
            path = QFileDialog.getExistingDirectory(self, "Import folder")
        elif clicked == file_button:
            path, _selected = QFileDialog.getOpenFileName(
                self, "Import file", "", "Kit ZIP or manifest (*.zip *.json)")
        else:
            return
        if not path:
            return
        chosen = Path(path)
        name = chosen.parent.name if chosen.name == "benchkit.json" else chosen.stem
        try:
            project = core.import_kit(path, name or chosen.name or "Kit", game_exe=game)
        except Exception as error:
            QMessageBox.critical(self, "Add bench kit", str(error))
            return
        if self.state.get("projects"):
            core.inherit_kit_paths(project, previous)
        self.state.setdefault("projects", []).append(project)
        self.state["active"] = len(self.state["projects"]) - 1
        self.save()
        self.refresh_project_picker()
        self.apply_theme(self.theme_name, save=False)
        self.refresh_pages()
        self.show_page("home")
        if game:
            self.set_status(f"Kit extracted beside game exe · {project['root']}")
        else:
            self.set_status(f"Added kit {project['name']}")

    def _on_remove_kit(self):
        # Mirrors benchdesk.remove_project: confirm, drop the active kit,
        # clamp the active index, then save and refresh the pickers/pages.
        # The kit folder, builds, and results stay on disk.
        projects = self.state.get("projects") or []
        if not projects:
            return
        name = str(self.project.get("name") or "Project")
        answer = QMessageBox.question(
            self, "Remove project kit",
            f"Remove {name} from Studio? The kit folder, builds, and results will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        index = self.state.get("active", -1)
        if not isinstance(index, int) or not (0 <= index < len(projects)):
            index = 0
        remaining = projects[:index] + projects[index + 1:]
        self.state["projects"] = remaining
        # Tk clamps with max(0, min(index, len(remaining) - 1)); with no
        # kits left the Qt convention (normalize_state) is -1, no selection.
        self.state["active"] = max(0, min(index, len(remaining) - 1)) if remaining else -1
        self.save()
        self.refresh_project_picker()
        self.refresh_pages()
        self.set_status(f"Removed {name} from Studio")

    def resizeEvent(self, event):
        """Resize the theme background now; rebuild it debounced."""
        super().resizeEvent(event)
        label = getattr(self, "_background_label", None)
        central = getattr(self, "central_widget", None)
        if label is not None and central is not None and not central.rect().isEmpty():
            label.setGeometry(central.rect())
        timer = getattr(self, "_bg_timer", None)
        if timer is not None:
            timer.start()

    def showEvent(self, event):
        """Render the theme background once the window first shows."""
        super().showEvent(event)
        if not self._bg_shown:
            self._bg_shown = True
            self._refresh_background()

    def _refresh_background(self):
        """Rebuild the background pixmap for the current theme/size."""
        label = getattr(self, "_background_label", None)
        central = getattr(self, "central_widget", None)
        if label is None or central is None or QApplication.instance() is None:
            return
        size = central.size()
        if size.width() <= 0 or size.height() <= 0:
            size = self.size()
        if size.width() <= 0 or size.height() <= 0:
            return
        label.setGeometry(0, 0, size.width(), size.height())
        try:
            pixmap = qt_theme.render_background(
                getattr(self, "_resolved_theme", None), size, core.DATA)
        except Exception:  # background art must never break the shell
            pixmap = None
        if pixmap is None or pixmap.isNull():
            label.clear()
        else:
            label.setPixmap(pixmap)
        label.lower()

    def _build_ui(self):
        central = QWidget(self)
        central.setObjectName("CentralHost")
        self.central_widget = central
        self._background_label = QLabel(central)
        self._background_label.setObjectName("ThemeBackground")
        self._background_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._background_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = QWidget(central)
        self.sidebar.setObjectName("Sidebar")
        self._side_layout = QVBoxLayout(self.sidebar)
        self._add_logo()
        self._side_layout.addSpacing(8)
        self._side_layout.addWidget(self._separator())
        self._side_layout.addSpacing(8)
        for name in PAGE_NAMES:
            button = QPushButton(PAGE_TITLES[name], self.sidebar)
            button.setObjectName("NavButton")
            button.setIcon(_nav_icon(name))
            button.setIconSize(QSize(18, 18))
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(lambda _checked=False, page=name: self.show_page(page))
            self.nav_buttons[name] = button
            self._side_layout.addWidget(button)
        self._side_layout.addSpacing(10)
        self._side_layout.addWidget(self._separator())
        self._side_layout.addSpacing(10)
        theme_caption = QLabel("Theme", self.sidebar)
        theme_caption.setObjectName("Muted")
        self._side_layout.addWidget(theme_caption)
        self.theme_picker = QComboBox(self.sidebar)
        self.theme_picker.currentTextChanged.connect(self._on_theme_picked)
        self._side_layout.addWidget(self.theme_picker)
        self._side_layout.addSpacing(4)
        project_caption = QLabel("Project kit", self.sidebar)
        project_caption.setObjectName("Muted")
        self._side_layout.addWidget(project_caption)
        self.project_picker = QComboBox(self.sidebar)
        self.project_picker.currentIndexChanged.connect(self._on_project_picked)
        self._side_layout.addWidget(self.project_picker)
        self._side_layout.addSpacing(4)
        run_kit_caption = QLabel("Run kit", self.sidebar)
        run_kit_caption.setObjectName("Muted")
        self._side_layout.addWidget(run_kit_caption)
        self.run_kit_picker = QComboBox(self.sidebar)
        self.run_kit_picker.addItems([label for _key, label in core.TEST_KITS])
        self.run_kit_picker.currentTextChanged.connect(self._on_run_kit_picked)
        self._side_layout.addWidget(self.run_kit_picker)
        self._side_layout.addSpacing(8)
        kit_actions = QHBoxLayout()
        kit_actions.setContentsMargins(0, 0, 0, 0)
        self.add_kit_button = QPushButton("Add kit", self.sidebar)
        self.add_kit_button.clicked.connect(self._on_add_kit)
        kit_actions.addWidget(self.add_kit_button, 1)
        self.remove_kit_button = QPushButton("Remove kit", self.sidebar)
        self.remove_kit_button.clicked.connect(self._on_remove_kit)
        kit_actions.addWidget(self.remove_kit_button, 1)
        self._side_layout.addLayout(kit_actions)
        self._side_layout.addStretch(1)
        # Tk status_bar: a bordered panel pinned to the sidebar bottom.
        # Styling lands with the theme pass; here only the frame + label.
        self.status_panel = QFrame(self.sidebar)
        self.status_panel.setObjectName("StatusPanel")
        status_box = QVBoxLayout(self.status_panel)
        status_box.setContentsMargins(9, 7, 9, 7)
        self.status_label = QLabel("Ready", self.status_panel)
        self.status_label.setWordWrap(True)
        status_box.addWidget(self.status_label)
        self._side_layout.addWidget(self.status_panel)
        root.addWidget(self.sidebar)

        self.stack = QStackedWidget(central)
        for name in PAGE_NAMES:
            page = _load_page(name, self)
            self.pages[name] = page
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        # Behind the sidebar and pages (the sidebar keeps its own QSS
        # background); rebuilt debounced on resize, like Tk's overlay.
        self._background_label.lower()
        self._bg_timer = QTimer(self)
        self._bg_timer.setSingleShot(True)
        self._bg_timer.setInterval(50)
        self._bg_timer.timeout.connect(self._refresh_background)
        self._sync_project_picker()
        self._sync_theme_picker()

    def _logo_pixmap(self):
        """Sidebar logo pixmap for the current theme (None when absent).

        A custom ``logo.image`` token (resolved like background images,
        under ``<data dir>/themes`` or absolute) replaces the shipped
        ``assets/luna-logo.png``; ``logo.opacity`` below 1 fades the
        result onto a transparent copy. Scaled to ``layout.logo_size``
        keeping aspect, as before.
        """
        if QApplication.instance() is None:
            return None
        layout = self.layout if isinstance(getattr(self, "layout", None), dict) else {}
        size = int(layout.get("logo_size") or 140)
        resolved = getattr(self, "_resolved_theme", None) or {}
        tokens = resolved.get("tokens") if isinstance(resolved, dict) else None
        logo = (tokens or {}).get("logo") or {}
        image = logo.get("image") if isinstance(logo, dict) else None
        pixmap = None
        if image:
            path = bench_theme.resolve_background_image(image, core.DATA)
            if path is not None:
                candidate = QPixmap(str(path))
                if not candidate.isNull():
                    pixmap = candidate
        if pixmap is None:
            pixmap = QPixmap(str(core.APP / "assets" / "luna-logo.png"))
            if pixmap.isNull():
                return None
        try:
            opacity = float(logo.get("opacity", 1.0)) if isinstance(logo, dict) else 1.0
        except (TypeError, ValueError):
            opacity = 1.0
        if 0.0 <= opacity < 1.0:
            faded = QPixmap(pixmap.size())
            faded.fill(Qt.GlobalColor.transparent)
            painter = QPainter(faded)
            painter.setOpacity(opacity)
            painter.drawPixmap(0, 0, pixmap)
            painter.end()
            pixmap = faded
        if size > 0:
            pixmap = pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        return pixmap

    def _refresh_logo(self):
        """Replace the sidebar logo pixmap for the current theme."""
        self._add_logo()

    def _add_logo(self):
        try:
            pixmap = self._logo_pixmap()
        except Exception:  # a missing/broken logo must never break startup
            return
        if pixmap is None or pixmap.isNull():
            return
        label = getattr(self, "_logo_label", None)
        if label is not None:
            label.setPixmap(pixmap)
            return
        layout = getattr(self, "_side_layout", None)
        if layout is None:
            return
        label = QLabel(self.sidebar)
        label.setObjectName("SidebarLogo")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setPixmap(pixmap)
        layout.addWidget(label)
        self._logo_label = label


def main(argv=None):
    """Run the Qt studio; returns the QApplication exit code."""
    app = QApplication(sys.argv if argv is None else list(argv))
    window = MainWindow()
    window.show()
    return app.exec()
