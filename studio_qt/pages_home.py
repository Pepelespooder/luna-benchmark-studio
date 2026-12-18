"""Home page (Workspace) for the Qt shell.

Mirrors the Tk workspace in ``benchdesk.workspace`` plus the Run Queue
panel (``benchdesk.build_queue_panel``) and its runner paths:

- Hero banner: ``assets/lunar-orbit.png`` (``core.APP``) scaled to the
  page width at ~150 px high, with the app title, project name, and
  test-kit caption overlaid on transparent labels.
- "System specs" card: live Processor/Graphics/Memory/OS values. The
  data source mirrors ``benchdesk.read_hardware``: on non-Windows it
  calls ``core.linux_hardware()``; on Windows it runs the same CIM
  PowerShell query benchdesk uses; any failure falls back to psutil
  (when importable) and then ``platform`` values.
- Run card: big primary "Run selected build" (runs the selected row,
  else the first runnable row), project test-kit combo bound through
  ``core.set_project_test_kit``, kit description text (benchdesk
  FairBench copy for the fairbench kit), "Elevate PresentMon" bound to
  ``project["elevated"]`` (benchdesk ``elevate`` var), and "Open kit
  settings" navigating to the settings page.
- "Run Queue" card: caption, table (Build/Revision/Profile/Test
  kit/Status; revision mirrors ``benchdesk.render_queue_panel``),
  selected-row editor (Profile + Test kit combos + "Apply to
  selected"), and Up/Down/Pause-Resume/Remove + Run
  selected/Run queue buttons. Double-clicking a row runs it now.

The queue/run engine (SHA verify in a ``QThread``, 350 ms poll timer,
log tailing, completion/last_result semantics, stop) moved here from
the former BuildsPage with its tested behavior preserved: add/remove/
move, editor write-back, SHA prompt once per queue run, launch via
``core.start_activity``/``core.start_fairbench_run``, controls disabled
while running.

Contract: ``__init__(window)`` + ``refresh()`` against a stub window
exposing ``state``/``project``/``save()``/``show_page(name)``/
``set_status(text)``. Optional shell theme/widgets helpers are used
only behind guards; the shell app module is never imported.
"""

from __future__ import annotations

import json
import platform
import subprocess
import time
import uuid
from pathlib import Path

import bench_core as core
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

_PROFILE_VALUES = (("series-s", "Series S"), ("series-x", "Series X"))
_DEFAULT_KITS = (("standard", "Standard Kit"), ("fairbench", "FairBench Kit"))
# benchdesk workspace kit description (fairbench branch wording).
_FAIRBENCH_KIT_TEXT = (
    "FairBench Kit runs pass0_prologue, pass1_save1, pass2_save2 and "
    "deterministic pass3_city with G1-G4 gate auditing, fair.json guardrails and "
    "PresentMon telemetry."
)
_STANDARD_KIT_TEXT = (
    "Standard Kit runs the selected build with automated input, screenshots "
    "and PresentMon telemetry."
)
_HERO_HEIGHT = 144
_SPEC_NAMES = ("Processor", "Graphics", "Memory", "OS")


def _make_button(text, on_click=None, parent=None, primary=False):
    """Create a button, preferring a shell widget factory when available."""
    try:
        from studio_qt import widgets as shell_widgets

        factory = None
        if primary:
            factory = getattr(shell_widgets, "primary_button", None)
        factory = factory or getattr(shell_widgets, "make_button", None) or getattr(
            shell_widgets, "styled_button", None
        )
        if callable(factory):
            button = None
            for args in ((text, None, parent), (text, parent), (text,)):
                try:
                    button = factory(*args)
                except TypeError:
                    continue
                break
            if isinstance(button, QPushButton):
                if button.parent() is None and parent is not None:
                    button.setParent(parent)
                if primary:
                    button.setObjectName("PrimaryButton")
                if on_click is not None:
                    button.clicked.connect(on_click)
                return button
    except Exception:
        pass
    button = QPushButton(text, parent)
    if primary:
        button.setObjectName("PrimaryButton")
    if on_click is not None:
        button.clicked.connect(on_click)
    return button


def _apply_theme(widget):
    """Apply the shell theme when the theme module is present."""
    try:
        from studio_qt import theme as shell_theme

        apply = getattr(shell_theme, "apply_theme", None) or getattr(
            shell_theme, "style_widget", None
        )
        if callable(apply):
            result = apply(widget)
            if isinstance(result, str) and result:
                widget.setStyleSheet(result)
    except Exception:
        pass


def _normalize_profile(value):
    normalize = getattr(core, "normalize_profile", None)
    if callable(normalize):
        try:
            return normalize(value)
        except Exception:
            pass
    text = str(value or "").strip().lower()
    return "series-x" if text in ("series-x", "seriesx", "series_x", "sx", "x") else "series-s"


def _normalize_kit(value):
    normalize = getattr(core, "normalize_test_kit", None)
    if callable(normalize):
        try:
            return normalize(value)
        except Exception:
            pass
    text = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    return "fairbench" if text in ("fairbench", "fairbench-kit", "fairbenchkit") else "standard"


def _kit_label(value):
    label = getattr(core, "test_kit_label", None)
    if callable(label):
        try:
            return label(value)
        except Exception:
            pass
    return dict(_DEFAULT_KITS).get(_normalize_kit(value), "Standard Kit")


def _test_kits():
    kits = getattr(core, "TEST_KITS", None)
    if kits:
        try:
            return tuple((key, label) for key, label in kits)
        except Exception:
            pass
    return _DEFAULT_KITS


def _kit_description(kit_value):
    """Kit description label text (benchdesk workspace copy)."""
    return _FAIRBENCH_KIT_TEXT if _normalize_kit(kit_value) == "fairbench" else _STANDARD_KIT_TEXT


def _revision_text(item):
    """Revision column text, mirroring benchdesk.render_queue_panel."""
    revision = str(item.get("revision") or "Latest")
    if len(revision) in (40, 64) and all(c in "0123456789abcdef" for c in revision.lower()):
        revision = revision[:12]
    return revision


def _system_specs():
    """Live Processor/Graphics/Memory/OS, mirroring benchdesk.read_hardware.

    Non-Windows delegates to ``core.linux_hardware()`` exactly as
    benchdesk does; Windows runs benchdesk's CIM PowerShell query.
    Failures fall back to psutil (when importable), then platform.
    """
    linux = getattr(core, "linux_hardware", None)
    windows = bool(getattr(core, "WINDOWS", False))
    if not windows and callable(linux):
        try:
            info = linux() or {}
            if info:
                return {name: str(info.get(name) or "Unavailable") for name in _SPEC_NAMES}
        except Exception:
            pass
    if windows:
        specs = _windows_specs()
        if specs:
            return specs
    return _fallback_specs()


def _windows_specs():
    """benchdesk.read_hardware Windows CIM query, guarded."""
    script = (
        "$c=Get-CimInstance Win32_Processor | Select-Object -First 1; "
        "$g=@(Get-CimInstance Win32_VideoController | ForEach-Object Name); "
        "$s=Get-CimInstance Win32_ComputerSystem; $o=Get-CimInstance Win32_OperatingSystem; "
        "@{cpu=$c.Name;gpu=$g;ram=[Math]::Round($s.TotalPhysicalMemory/1GB);"
        "os=$o.Caption -replace '^Microsoft ',''} | ConvertTo-Json -Compress"
    )
    powershell = str(getattr(core, "POWERSHELL", "powershell") or "powershell")
    try:
        output = subprocess.check_output(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            creationflags=getattr(core, "HIDDEN", 0), timeout=12, text=True,
        )
        info = json.loads(output)
    except Exception:
        return {}
    gpu = info.get("gpu") or []
    if isinstance(gpu, str):
        gpu = [gpu]
    visible_filter = getattr(core, "is_virtual_gpu_adapter", None)
    if callable(visible_filter):
        visible = [card for card in gpu if not visible_filter(card)]
    else:
        visible = list(gpu)
    return {
        "Processor": (info.get("cpu") or "Unavailable").strip(),
        "Graphics": ", ".join(visible or gpu) or "Unavailable",
        "Memory": f"{info['ram']} GB" if info.get("ram") else "Unavailable",
        "OS": info.get("os") or "Unavailable",
    }


def _fallback_specs():
    """psutil-first (when importable), platform-second spec values."""
    cpu = str(platform.processor() or platform.machine() or "").strip()
    memory = "Unavailable"
    try:
        import psutil

        total = psutil.virtual_memory().total
        if total:
            memory = f"{round(total / 1024**3)} GB"
    except Exception:
        pass
    os_name = str(platform.system() or "Unavailable")
    release = str(platform.release() or "").strip()
    if release and release not in os_name:
        os_name = f"{os_name} {release}".strip()
    return {
        "Processor": cpu or "Unavailable",
        "Graphics": "Unavailable",
        "Memory": memory,
        "OS": os_name or "Unavailable",
    }


class _VerifyWorker(QThread):
    """Run ``core.verify_project_shas`` off the UI thread."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, project, slugs, parent=None):
        super().__init__(parent)
        self._project = project
        self._slugs = slugs

    def run(self):
        try:
            checks = core.verify_project_shas(self._project, slugs=self._slugs)
        except Exception as error:
            self.failed.emit(str(error))
            return
        self.done.emit(list(checks or []))


class HomePage(QWidget):
    """Workspace page: hero, specs, run card, and the Run Queue engine."""

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self._window = window
        self._proc = None
        self._starting = False
        self._verify_worker = None
        self._syncing = False
        self._queue_active = False
        self._queue_ids = []
        self._single_id = None
        self._active_item_id = ""
        self._sha_decision = None
        self._launch_args = {}
        self._log_path = None
        self._run_root = None
        self._run_slug = ""
        self._run_label = "Benchmark"
        self._run_base = ""
        self._tailer = None
        self._started_at = None
        self._started_wall = None
        self._stop_requested = False
        self._specs_cache = None
        self._hero_pixmap = None

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(350)
        self._poll_timer.timeout.connect(self._poll_run)
        self.poll_timer = self._poll_timer

        self._build_ui()
        _apply_theme(self)
        self.refresh()

    @property
    def proc(self):
        return self._proc

    # -- window contract --------------------------------------------------

    def _project(self):
        project = getattr(self._window, "project", None)
        return project if isinstance(project, dict) else {}

    def _save(self):
        save = getattr(self._window, "save", None)
        if callable(save):
            save()

    def _set_status(self, text):
        set_status = getattr(self._window, "set_status", None)
        if callable(set_status):
            set_status(str(text)[:180])

    def _show_page(self, name):
        show_page = getattr(self._window, "show_page", None)
        if callable(show_page):
            show_page(name)

    # -- construction -----------------------------------------------------

    def _build_ui(self):
        # benchdesk puts the workspace in a scroll area when roomy, so
        # the cards keep their natural height instead of being squeezed
        # (and clipping wrapped text) on short windows.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setObjectName("homeScrollArea")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.scroll_area = scroll

        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        layout.addWidget(self._build_hero())

        upper = QHBoxLayout()
        upper.setSpacing(12)
        upper.addWidget(
            self._build_specs_card(), 1, Qt.AlignmentFlag.AlignTop
        )
        upper.addWidget(self._build_run_card(), 1, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(upper)

        layout.addWidget(self._build_queue_card())
        layout.addStretch(1)

    def _build_hero(self):
        hero = QFrame(self)
        hero.setObjectName("heroBanner")
        hero.setFixedHeight(_HERO_HEIGHT)
        hero.setFrameShape(QFrame.Shape.StyledPanel)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(28, 22, 28, 12)
        hero_layout.setSpacing(2)

        self.hero_title_label = QLabel("LUNA Benchmark", hero)
        self.hero_title_label.setObjectName("Heading")
        self.hero_title_label.setStyleSheet("background: transparent;")
        hero_layout.addWidget(self.hero_title_label)

        self.hero_project_label = QLabel("", hero)
        self.hero_project_label.setStyleSheet("background: transparent;")
        hero_layout.addWidget(self.hero_project_label)
        self.name_label = self.hero_project_label

        self.hero_kit_label = QLabel("", hero)
        self.hero_kit_label.setObjectName("Muted")
        self.hero_kit_label.setStyleSheet("background: transparent;")
        hero_layout.addWidget(self.hero_kit_label)

        hero_layout.addStretch(1)
        self.hero_label = QLabel(hero)
        self.hero_label.setStyleSheet("background: transparent;")
        self.hero_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.hero_frame = hero
        return hero

    def _update_hero_pixmap(self):
        """Scale lunar artwork to the hero width (benchdesk hero art)."""
        try:
            if self._hero_pixmap is None:
                path = Path(core.APP) / "assets" / "lunar-orbit.png"
                pixmap = QPixmap(str(path))
                self._hero_pixmap = None if pixmap.isNull() else pixmap
            if self._hero_pixmap is None:
                self.hero_label.clear()
                return
            width = max(1, self.hero_frame.width())
            scaled = self._hero_pixmap.scaled(
                width, _HERO_HEIGHT,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            if scaled.width() > width:
                x = (scaled.width() - width) // 2
                scaled = scaled.copy(x, 0, width, scaled.height())
            if scaled.height() > _HERO_HEIGHT:
                y = (scaled.height() - _HERO_HEIGHT) // 2
                scaled = scaled.copy(0, y, scaled.width(), _HERO_HEIGHT)
            self.hero_label.setPixmap(scaled)
            self.hero_label.setGeometry(0, 0, width, _HERO_HEIGHT)
            self.hero_label.lower()
        except Exception:
            pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_hero_pixmap()

    def _card(self, parent, title):
        card = QFrame(parent)
        card.setObjectName("Card")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        if title:
            heading = QLabel(title, card)
            heading.setObjectName("CardTitle")
            card_layout.addWidget(heading)
        return card, card_layout

    def _build_specs_card(self):
        card, card_layout = self._card(self, "System specs")
        self.specs_card = card
        self.hardware_labels = {}
        self._spec_labels = {}
        for name in _SPEC_NAMES:
            row = QHBoxLayout()
            caption = QLabel(name, card)
            caption.setObjectName("Muted")
            caption.setFixedWidth(92)
            row.addWidget(caption)
            value = QLabel("Unavailable", card)
            value.setWordWrap(True)
            row.addWidget(value, 1)
            card_layout.addLayout(row)
            self.hardware_labels[name] = value
            self._spec_labels[name] = value
        self.processor_label = self.hardware_labels["Processor"]
        self.graphics_label = self.hardware_labels["Graphics"]
        self.memory_label = self.hardware_labels["Memory"]
        self.os_label = self.hardware_labels["OS"]
        card_layout.addStretch(1)
        return card

    def _build_run_card(self):
        card, card_layout = self._card(self, "Run")
        self.run_card = card

        self.run_selected_build_button = _make_button(
            "Run selected build", self.run_selected_build, card, primary=True
        )
        self.run_card_run_button = self.run_selected_build_button
        card_layout.addWidget(self.run_selected_build_button)

        kit_row = QHBoxLayout()
        kit_row.addWidget(QLabel("Test kit", card))
        self.test_kit_combo = QComboBox(card)
        self.test_kit_combo.setObjectName("projectKitBox")
        for value, label in _test_kits():
            self.test_kit_combo.addItem(label, value)
        self.test_kit_combo.currentIndexChanged.connect(self._on_project_kit_changed)
        kit_row.addWidget(self.test_kit_combo, 1)
        card_layout.addLayout(kit_row)
        self.project_kit_combo = self.test_kit_combo

        self.kit_description_label = QLabel("", card)
        self.kit_description_label.setObjectName("Muted")
        self.kit_description_label.setWordWrap(True)
        card_layout.addWidget(self.kit_description_label)
        self.test_kit_description_label = self.kit_description_label

        self.elevate_checkbox = QCheckBox("Elevate PresentMon", card)
        self.elevate_checkbox.setObjectName("elevatePresentMon")
        self.elevate_checkbox.toggled.connect(self._on_elevate_toggled)
        card_layout.addWidget(self.elevate_checkbox)
        self.elevated_checkbox = self.elevate_checkbox

        self.open_kit_settings_button = _make_button(
            "Open kit settings", lambda: self._show_page("settings"), card
        )
        card_layout.addWidget(self.open_kit_settings_button)
        card_layout.addStretch(1)
        return card

    def _build_queue_card(self):
        card, card_layout = self._card(self, "Run Queue")
        self.queue_card = card

        caption = QLabel(
            "Double-click any row (or press Run selected) to run it now. "
            "Select rows to reorder, pause, remove, or change profile and test kit.",
            card,
        )
        caption.setObjectName("Muted")
        caption.setWordWrap(True)
        card_layout.addWidget(caption)

        self.table = QTableWidget(0, 5, card)
        self.table.setObjectName("queueTable")
        self.table.setHorizontalHeaderLabels(
            ["Build", "Revision", "Profile", "Test kit", "Status"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(130)
        self.table.setMaximumHeight(215)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        header.setSectionResizeMode(0, header.ResizeMode.Stretch)
        for column, width in ((1, 110), (2, 95), (3, 120), (4, 90)):
            header.setSectionResizeMode(
                column, header.ResizeMode.Interactive
            )
            header.resizeSection(column, width)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(self._on_row_double_clicked)
        card_layout.addWidget(self.table)
        self.queue_table = self.table

        editor_row = QHBoxLayout()
        editor_row.addWidget(QLabel("Profile", card))
        self.profile_combo = QComboBox(card)
        self.profile_combo.setObjectName("queueProfileBox")
        for value, label in _PROFILE_VALUES:
            self.profile_combo.addItem(label, value)
        editor_row.addWidget(self.profile_combo)
        editor_row.addWidget(QLabel("Test kit", card))
        self.kit_combo = QComboBox(card)
        self.kit_combo.setObjectName("queueKitBox")
        for value, label in _test_kits():
            self.kit_combo.addItem(label, value)
        editor_row.addWidget(self.kit_combo)
        self.apply_button = _make_button(
            "Apply to selected", self.apply_editor_to_selected, card
        )
        self.apply_selected_button = self.apply_button
        editor_row.addWidget(self.apply_button)
        editor_row.addStretch(1)
        card_layout.addLayout(editor_row)
        self.queue_profile_box = self.profile_combo
        self.queue_kit_box = self.kit_combo

        button_row = QHBoxLayout()
        self.up_button = _make_button("Up", lambda: self.move_selected(-1), card)
        self.down_button = _make_button("Down", lambda: self.move_selected(1), card)
        self.pause_button = _make_button(
            "Pause / Resume", self.toggle_pause_selected, card
        )
        self.remove_button = _make_button("Remove", self.remove_selected, card)
        self.add_button = _make_button("Add build", self._prompt_add, card)
        self.stop_button = _make_button("Stop", self.stop_run, card)
        self.run_selected_button = _make_button(
            "Run selected", self.run_selected, card
        )
        self.run_queue_button = _make_button("Run queue", self.run_queue, card)
        for button in (
            self.up_button,
            self.down_button,
            self.pause_button,
            self.remove_button,
            self.add_button,
        ):
            button_row.addWidget(button)
        button_row.addStretch(1)
        button_row.addWidget(self.stop_button)
        button_row.addWidget(self.run_selected_button)
        button_row.addWidget(self.run_queue_button)
        card_layout.addLayout(button_row)

        self.move_up_button = self.up_button
        self.move_down_button = self.down_button
        self.pause_resume_button = self.pause_button
        return card

    # -- queue data helpers -----------------------------------------------

    def _queue(self):
        project = self._project()
        try:
            return core.project_run_queue(project)
        except Exception:
            items = project.get("run_queue")
            if not isinstance(items, list):
                items = []
                project["run_queue"] = items
            return items

    def _busy(self):
        return self._proc is not None or self._starting

    def _selected_ids(self):
        ids = []
        seen = set()
        for row in sorted({index.row() for index in self.table.selectedIndexes()}):
            cell = self.table.item(row, 0)
            if cell is None:
                continue
            item_id = str(cell.data(Qt.ItemDataRole.UserRole) or "")
            if item_id and item_id not in seen:
                seen.add(item_id)
                ids.append(item_id)
        if not ids:
            current = self._table_selected_id()
            if current:
                ids.append(current)
        return ids

    def _table_selected_id(self):
        row = self.table.currentRow()
        if row < 0:
            return ""
        cell = self.table.item(row, 0)
        if cell is None:
            return ""
        return str(cell.data(Qt.ItemDataRole.UserRole) or "")

    def _selected_item(self):
        ids = self._selected_ids()
        if ids:
            for item in self._queue():
                if str(item.get("id") or "") == ids[0]:
                    return item
            return None
        row = self.table.currentRow()
        items = self._queue()
        if 0 <= row < len(items):
            return items[row]
        return None

    def _project_kit(self, project):
        project_kit = getattr(core, "project_test_kit", None)
        if callable(project_kit):
            try:
                return project_kit(project)
            except Exception:
                pass
        return _normalize_kit(project.get("test_kit"))

    @staticmethod
    def _profile_label(value):
        return dict(_PROFILE_VALUES).get(_normalize_profile(value), "Series S")

    @staticmethod
    def _status_text(item):
        if item.get("paused"):
            return "Paused"
        return str(item.get("status") or "queued").title()

    def _first_runnable(self):
        for item in self._queue():
            if not item.get("paused"):
                return item
        return None

    def _sync_enabled(self):
        busy = self._busy()
        for widget in (
            self.run_queue_button,
            self.run_selected_button,
            self.add_button,
            self.remove_button,
            self.up_button,
            self.down_button,
            self.pause_button,
            self.profile_combo,
            self.kit_combo,
            self.apply_button,
            self.test_kit_combo,
        ):
            widget.setEnabled(not busy)
        self.run_selected_build_button.setEnabled(
            not busy and self._first_runnable() is not None
        )
        self.stop_button.setEnabled(self._proc is not None)

    # -- refresh, hero/specs/run-card sync, editor -------------------------

    def refresh(self):
        """Re-read ``window.project``: hero, specs, run card, queue table."""
        project = self._project()
        self._update_hero_pixmap()
        self.hero_project_label.setText(str(project.get("name") or ""))
        kit = self._project_kit(project) if project else _normalize_kit(project.get("test_kit"))
        self.hero_kit_label.setText(_kit_label(kit))
        self.test_kit_label = self.hero_kit_label

        if self._specs_cache is None:
            self._specs_cache = _system_specs()
        for name, label in self.hardware_labels.items():
            label.setText(str(self._specs_cache.get(name) or "Unavailable"))

        self._syncing = True
        try:
            kit_index = self.test_kit_combo.findData(kit)
            if kit_index >= 0:
                self.test_kit_combo.setCurrentIndex(kit_index)
            self.elevate_checkbox.setChecked(bool(project.get("elevated", True)))
        finally:
            self._syncing = False
        self.kit_description_label.setText(_kit_description(kit))

        self._refresh_queue_table()
        self._sync_enabled()

    def _refresh_queue_table(self):
        items = self._queue()
        for item in items:
            if isinstance(item, dict) and not item.get("id"):
                item["id"] = uuid.uuid4().hex[:10]
        selected_ids = set(self._selected_ids())
        old_row = self.table.currentRow()
        self._syncing = True
        try:
            self.table.setRowCount(len(items))
            for index, item in enumerate(items):
                values = (
                    str(item.get("name") or item.get("slug") or "—"),
                    _revision_text(item),
                    self._profile_label(item.get("profile")),
                    _kit_label(item.get("test_kit")),
                    self._status_text(item),
                )
                for column, value in enumerate(values):
                    cell = QTableWidgetItem(value)
                    cell.setFlags(
                        Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    )
                    if column == 0:
                        cell.setData(Qt.ItemDataRole.UserRole, str(item.get("id") or ""))
                    self.table.setItem(index, column, cell)
            self.table.clearSelection()
            restored = [
                index
                for index, item in enumerate(items)
                if str(item.get("id") or "") in selected_ids
            ]
            if restored:
                for index in restored:
                    self.table.selectRow(index)
                self.table.setCurrentCell(restored[0], 0)
            elif items and old_row >= 0:
                row = min(old_row, len(items) - 1)
                self.table.selectRow(row)
                self.table.setCurrentCell(row, 0)
            else:
                self.table.setCurrentCell(-1, -1)
        finally:
            self._syncing = False
        self._sync_editor_from_selection()

    def _on_selection_changed(self):
        if not self._syncing:
            self._sync_editor_from_selection()

    def _sync_editor_from_selection(self):
        item = self._selected_item()
        if item is None:
            return
        self._syncing = True
        try:
            profile_index = self.profile_combo.findData(
                _normalize_profile(item.get("profile"))
            )
            if profile_index >= 0:
                self.profile_combo.setCurrentIndex(profile_index)
            kit_index = self.kit_combo.findData(_normalize_kit(item.get("test_kit")))
            if kit_index >= 0:
                self.kit_combo.setCurrentIndex(kit_index)
        finally:
            self._syncing = False

    def apply_editor_to_selected(self):
        """Apply editor combos to every selected row (benchdesk parity)."""
        if self._busy():
            return
        ids = self._selected_ids()
        if not ids:
            self._set_status("Select one or more run queue items first.")
            return
        profile = self.profile_combo.currentData()
        kit = self.kit_combo.currentData()
        if profile is None or kit is None:
            return
        project = self._project()
        for item_id in ids:
            try:
                core.queue_update_item(
                    project, item_id, profile=str(profile), test_kit=str(kit)
                )
            except Exception:
                for item in self._queue():
                    if str(item.get("id") or "") == item_id:
                        item["profile"] = _normalize_profile(profile)
                        item["test_kit"] = _normalize_kit(kit)
        self._save()
        self.refresh()

    # benchdesk name for the same action.
    queue_apply_selected = apply_editor_to_selected

    def _on_project_kit_changed(self, _index=0):
        if self._syncing or self._busy():
            return
        project = self._project()
        value = self.test_kit_combo.currentData()
        if value is None:
            return
        setter = getattr(core, "set_project_test_kit", None)
        try:
            if callable(setter):
                setter(project, str(value))
            else:
                project["test_kit"] = _normalize_kit(value)
        except Exception:
            project["test_kit"] = _normalize_kit(value)
        self.kit_description_label.setText(_kit_description(project.get("test_kit")))
        self.hero_kit_label.setText(_kit_label(project.get("test_kit")))
        self._save()

    def _on_elevate_toggled(self, checked):
        if self._syncing:
            return
        self._project()["elevated"] = bool(checked)
        self._save()

    def _on_row_double_clicked(self, item):
        if item is None:
            return
        self.table.setCurrentCell(item.row(), 0)
        self._sync_editor_from_selection()
        self.run_selected()

    # -- add / remove / move / pause ---------------------------------------

    def add_slug(self, slug, name="", revision="", source="", exe_path="",
                 profile="series-s"):
        """Append a queue item for ``slug`` without prompting; returns it."""
        slug = str(slug or "").strip()
        if not slug:
            return None
        project = self._project()
        kit = self._project_kit(project)
        add_item = getattr(core, "queue_add_item", None)
        item = None
        if callable(add_item):
            try:
                item = add_item(
                    project, slug, name=name or slug, revision=revision,
                    profile=profile, test_kit=kit, source=source,
                    exe_path=exe_path,
                )
            except Exception:
                item = None
        if item is None:
            item = {
                "id": uuid.uuid4().hex[:10],
                "slug": slug,
                "name": str(name or slug).strip(),
                "revision": str(revision or "").strip(),
                "profile": _normalize_profile(profile),
                "test_kit": kit,
                "source": str(source or "").strip(),
                "exe_path": str(exe_path or "").strip(),
                "paused": False,
                "status": "queued",
                "last_result": "",
            }
            self._queue().append(item)
        self._save()
        self.refresh()
        for index, queued in enumerate(self._queue()):
            if str(queued.get("id") or "") == str(item.get("id") or ""):
                self.table.setCurrentCell(index, 0)
                self.table.selectRow(index)
                self._sync_editor_from_selection()
                break
        return item

    def _add_candidates(self):
        project = self._project()
        candidates = []
        seen = set()

        def offer(slug, name, revision, source, exe_path):
            slug = str(slug or "").strip()
            if not slug or slug in seen:
                return
            seen.add(slug)
            label = str(name or slug).strip()
            candidates.append(
                {
                    "slug": slug,
                    "name": str(name or slug),
                    "revision": str(revision or ""),
                    "source": str(source or ""),
                    "exe_path": str(exe_path or ""),
                    "label": label if label == slug else f"{label} ({slug})",
                }
            )

        try:
            local_items = core.local_builds(project)
        except Exception:
            local_items = project.get("local_builds") or []
        for build in list(local_items):
            if not isinstance(build, dict):
                continue
            offer(
                build.get("slug") or build.get("id"),
                build.get("name", ""),
                build.get("version")
                or build.get("commit")
                or str(build.get("sha256") or "")[:12],
                build.get("source", ""),
                build.get("exe") or build.get("exe_path", ""),
            )
        root_text = str(project.get("root") or "")
        if root_text:
            try:
                rows = core.catalog(Path(root_text))
            except Exception:
                rows = []
            for row in rows:
                if not row:
                    continue
                offer(
                    row[0],
                    row[1] if len(row) > 1 else "",
                    row[3] if len(row) > 3 else "",
                    row[2] if len(row) > 2 else "",
                    "",
                )
        return candidates

    def _prompt_add(self):
        if self._busy():
            self._set_status("Wait for the current build or benchmark to finish.")
            return
        candidates = self._add_candidates()
        if candidates:
            labels = [candidate["label"] for candidate in candidates]
            text, accepted = QInputDialog.getItem(
                self, "Add build", "Build:", labels, 0, False
            )
            if not accepted or text not in labels:
                return
            chosen = candidates[labels.index(text)]
            self.add_slug(
                chosen["slug"], name=chosen["name"], revision=chosen["revision"],
                source=chosen["source"], exe_path=chosen["exe_path"],
            )
            return
        text, accepted = QInputDialog.getText(self, "Add build", "Build slug or name:")
        if accepted and str(text).strip():
            self.add_slug(str(text).strip())

    def remove_selected(self):
        if self._busy():
            return
        ids = self._selected_ids()
        if not ids:
            return
        project = self._project()
        for item_id in ids:
            try:
                core.queue_remove_item(project, item_id)
            except Exception:
                items = self._queue()
                kept = [i for i in items if str(i.get("id") or "") != item_id]
                project["run_queue"] = kept
        self._save()
        self.refresh()

    def move_selected(self, offset):
        if self._busy():
            return
        ids = self._selected_ids()
        if not ids:
            return
        project = self._project()
        ordered = list(reversed(ids)) if offset > 0 else ids
        for item_id in ordered:
            try:
                core.queue_move_item(project, item_id, offset)
            except Exception:
                items = self._queue()
                item = next(
                    (i for i in items if str(i.get("id") or "") == item_id), None
                )
                if item is not None:
                    index = items.index(item)
                    destination = max(0, min(len(items) - 1, index + int(offset)))
                    if destination != index:
                        items.insert(destination, items.pop(index))
        self._save()
        self.refresh()
        rows = [
            index
            for index, item in enumerate(self._queue())
            if str(item.get("id") or "") in set(ids)
        ]
        for row in rows:
            self.table.selectRow(row)
        if rows:
            self.table.setCurrentCell(rows[0], 0)

    def toggle_pause_selected(self):
        if self._busy():
            return
        ids = self._selected_ids()
        if not ids:
            self._set_status("Select a run queue item to pause or resume.")
            return
        project = self._project()
        setter = getattr(core, "queue_set_paused", None)
        for item_id in ids:
            try:
                if callable(setter):
                    setter(project, item_id)
                else:
                    raise ValueError("queue_set_paused unavailable")
            except Exception:
                for item in self._queue():
                    if str(item.get("id") or "") == item_id:
                        item["paused"] = not bool(item.get("paused"))
        self._save()
        self.refresh()

    # benchdesk-style alias.
    queue_toggle_pause = toggle_pause_selected

    # -- running the queue --------------------------------------------------

    def run_queue(self):
        """Run every unpaused queue item in order (benchdesk queue runner)."""
        if self._busy():
            self._set_status("Wait for the current build or benchmark to finish.")
            return
        self._save()
        runnable = [item for item in self._queue() if not item.get("paused")]
        if not runnable:
            self._set_status(
                "No unpaused run queue items are available. "
                "Add builds to the Run Queue first."
            )
            return
        for item in runnable:
            item["status"] = "queued"
        self._queue_active = True
        self._queue_ids = [str(item.get("id") or "") for item in runnable]
        self._single_id = None
        self._sha_decision = None
        self._save()
        self.refresh()
        self._set_status(f"Run queue started · {len(runnable)} item(s)")
        self._advance_queue()

    def _run_single(self, item):
        self._save()
        item["status"] = "queued"
        self._queue_active = False
        self._queue_ids = []
        self._single_id = str(item.get("id") or "")
        self._sha_decision = None
        self._save()
        self.refresh()
        self._advance_queue()

    def run_selected(self):
        """Run only the selected queue item (no queue advance afterwards)."""
        if self._busy():
            self._set_status("Wait for the current build or benchmark to finish.")
            return
        item = self._selected_item()
        if item is None or item.get("paused"):
            self._set_status("Click a queued build first, then run it.")
            return
        self._run_single(item)

    def run_selected_build(self):
        """Run-card primary: selected row, else the first runnable row."""
        if self._busy():
            self._set_status("Wait for the current build or benchmark to finish.")
            return
        item = self._selected_item()
        if item is None or item.get("paused"):
            item = self._first_runnable()
        if item is None:
            self._set_status("Click a queued build first, then run it.")
            return
        self._run_single(item)

    def _runnable_next(self):
        items = self._queue()
        if self._queue_active:
            allowed = set(self._queue_ids)
            for item in items:
                if (
                    not item.get("paused")
                    and item.get("status") == "queued"
                    and str(item.get("id") or "") in allowed
                ):
                    return item
            return None
        if self._single_id:
            for item in items:
                if str(item.get("id") or "") == self._single_id:
                    return None if item.get("paused") else item
        return None

    def _end_run(self):
        self._queue_active = False
        self._queue_ids = []
        self._single_id = None
        self._active_item_id = ""
        self._sync_enabled()

    def _advance_queue(self):
        if self._proc is not None:
            return
        item = self._runnable_next()
        if item is None:
            was_queue = self._queue_active
            self._end_run()
            if was_queue:
                self._set_status("Run queue finished")
            self.refresh()
            return
        item["status"] = "running"
        self._active_item_id = str(item.get("id") or "")
        self._save()
        self.refresh()
        try:
            self._begin_item(item)
        except Exception as error:
            self._fail_item(item, error)

    def _fail_item(self, item, error, advance=True):
        """Mark an item error with ``last_result`` set, then advance or end."""
        item["status"] = "error"
        item["last_result"] = str(error)
        if self._active_item_id == str(item.get("id") or ""):
            self._active_item_id = ""
        self._save()
        self.refresh()
        self._set_status(f"Queue item failed · {error}")
        if advance and self._queue_active:
            self._advance_queue()
        else:
            self._end_run()

    def _begin_item(self, item):
        """Prepare launch arguments, then SHA-verify (standard kit only)."""
        project = self._project()
        kit = _normalize_kit(item.get("test_kit") or project.get("test_kit"))
        if kit == "fairbench":
            # Benchdesk launches FairBench directly, without SHA checks.
            self._launch_args = {"kind": "fairbench"}
            self._do_launch(item)
            return

        slug = str(item.get("slug") or "")
        root = Path(str(project.get("root") or "."))
        code = str(project.get("code") or "")
        only = slug
        if str(project.get("mode") or "") == "activity":
            project["only"] = slug
            self._save()
            prepare = getattr(core, "prepare_activity_run", None)
            if callable(prepare):
                try:
                    root, code, only = prepare(project, False)
                except Exception:
                    root = Path(str(project.get("root") or "."))
                    code = str(project.get("code") or "")
                    only = slug
            if only:
                slugs = [only]
            else:
                try:
                    slugs = list(core.queue(Path(root)))
                except Exception:
                    slugs = [slug] if slug else []
        else:
            slugs = [only] if only else []
        self._launch_args = {
            "kind": "activity", "root": root, "code": code, "only": only,
        }

        if not callable(getattr(core, "verify_project_shas", None)):
            self._do_launch(item)
            return
        self._starting = True
        self._sync_enabled()
        self._set_status("Verifying SHA-256 hashes…")
        worker = _VerifyWorker(dict(project), list(slugs), self)
        self._verify_worker = worker
        worker.done.connect(
            lambda checks, item=item: self._on_verify_done(item, checks)
        )
        worker.failed.connect(
            lambda message, item=item: self._on_verify_failed(item, message)
        )
        worker.finished.connect(
            lambda worker=worker: self._on_verify_thread_finished(worker)
        )
        worker.start()

    def _on_verify_thread_finished(self, worker):
        if self._verify_worker is worker:
            self._verify_worker = None
        worker.deleteLater()

    def _on_verify_failed(self, item, message):
        self._starting = False
        self._fail_item(item, ValueError(message))

    def _on_verify_done(self, item, checks):
        self._starting = False
        issues = [
            check for check in (checks or [])
            if isinstance(check, dict) and check.get("status") in ("mismatch", "modified")
        ]
        if not issues:
            self._do_launch(item)
            return
        if self._queue_active and self._sha_decision is not None:
            if self._sha_decision:
                self._do_launch(item)
            else:
                self._fail_item(
                    item, ValueError("Run cancelled at SHA-256 verification."),
                    advance=False,
                )
            return
        preview = "\n".join(
            f"• {check.get('name')}: {check.get('detail')}" for check in issues[:8]
        )
        if len(issues) > 8:
            preview += f"\n…and {len(issues) - 8} more."
        answer = QMessageBox.question(
            self,
            "SHA-256 mismatch detected",
            "The following files failed SHA-256 verification:\n\n"
            f"{preview}\n\nContinue running the benchmark anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        decision = answer == QMessageBox.StandardButton.Yes
        if self._queue_active:
            self._sha_decision = decision
        if decision:
            self._do_launch(item)
        else:
            self._fail_item(
                item, ValueError("Run cancelled at SHA-256 verification."),
                advance=False,
            )

    def _do_launch(self, item):
        project = self._project()
        args = self._launch_args or {}
        elevated = bool(project.get("elevated", True))
        try:
            if args.get("kind") == "fairbench":
                start = getattr(core, "start_fairbench_run", None)
                if not callable(start):
                    raise ValueError("FairBench launch is unavailable in bench_core.")
                info = start(project, item, elevated=elevated)
                if isinstance(info, dict):
                    proc, log = info.get("proc"), info.get("log")
                    root = info.get("root") or project.get("root")
                else:
                    proc, log, root = info, None, project.get("root")
                label = "FairBench"
                name = item.get("name") or item.get("slug")
                base = f"FairBench running · {name} ({item.get('profile')})"
            else:
                start = getattr(core, "start_activity", None)
                if not callable(start):
                    raise ValueError("actiVIty launch is unavailable in bench_core.")
                proc = start(
                    args.get("root") or Path(str(project.get("root") or ".")),
                    args.get("code", str(project.get("code") or "")),
                    args.get("only", str(item.get("slug") or "")),
                    elevated,
                    False,
                )
                log, root = None, args.get("root") or project.get("root")
                label = "Benchmark"
                base = f"Benchmark running · {item.get('name') or item.get('slug')}"
        except Exception as error:
            self._starting = False
            self._fail_item(item, error)
            return
        self._proc = proc
        self._log_path = Path(log) if log else None
        self._run_root = Path(root) if root else None
        self._run_slug = str(item.get("slug") or "")
        self._run_label = label
        self._run_base = base
        self._stop_requested = False
        self._started_at = time.monotonic()
        self._started_wall = time.time()
        tailer_class = getattr(core, "LogTailer", None)
        try:
            self._tailer = tailer_class(None) if callable(tailer_class) else None
        except Exception:
            self._tailer = None
        self._set_status(base)
        self._sync_enabled()
        self._poll_timer.start()

    # -- polling, progress, completion --------------------------------------

    def _find_item(self, item_id):
        for item in self._queue():
            if str(item.get("id") or "") == str(item_id):
                return item
        return None

    def _clear_run_progress(self):
        self._tailer = None
        self._started_at = None
        self._started_wall = None
        self._log_path = None
        self._run_root = None
        self._run_slug = ""
        self._run_base = ""
        self._stop_requested = False

    def _poll_run(self):
        proc = self._proc
        if proc is None:
            self._poll_timer.stop()
            return
        try:
            code = proc.poll()
        except Exception:
            code = None
        if code is None:
            self._update_progress()
            return
        self._poll_timer.stop()
        self._proc = None
        try:
            proc.wait(timeout=2)
        except Exception:
            pass
        finish_marker = getattr(core, "finish_run_marker", None)
        if callable(finish_marker):
            try:
                finish_marker()
            except Exception:
                pass
        label = self._run_label or "Benchmark"
        success = code == 0
        if success:
            status_text = "FairBench finished" if label == "FairBench" else "Benchmark finished"
            item_status = "done"
        elif self._stop_requested:
            status_text = f"{label} stopped"
            item_status = "error"
        else:
            status_text = f"{label} exited with code {code}"
            item_status = "error"
        item = self._find_item(self._active_item_id)
        if item is not None:
            item["status"] = item_status
            item["last_result"] = status_text
        was_queue = self._queue_active
        self._clear_run_progress()
        self._active_item_id = ""
        self._save()
        self.refresh()
        self._set_status(status_text)
        self._sync_enabled()
        if was_queue and success:
            self._advance_queue()
        elif was_queue:
            self._end_run()
        else:
            self._single_id = None
            self._sync_enabled()

    def _current_log(self):
        if self._log_path is not None:
            return self._log_path
        if self._run_root is None or self._run_label != "Benchmark":
            return None
        since = (self._started_wall or 0) - 5
        try:
            entries = []
            for path in (self._run_root / "results").glob("*.log"):
                try:
                    if path.is_file() and path.stat().st_mtime >= since:
                        entries.append((path.stat().st_mtime, path))
                except OSError:
                    continue
        except OSError:
            return None
        if self._run_slug:
            preferred = [
                entry for entry in entries
                if entry[1].name.startswith(f"{self._run_slug}-")
            ]
            if not preferred:
                return None
            entries = preferred
        return max(entries, key=lambda entry: entry[0])[1] if entries else None

    def _update_progress(self):
        if self._started_at is None:
            return
        tailer = self._tailer
        log = self._current_log()
        if tailer is not None and log is not None:
            try:
                tailer.retarget(log)
                tailer.read_new()
            except Exception:
                pass
        phase = ""
        phase_line = getattr(core, "run_phase_line", None)
        if tailer is not None and callable(phase_line):
            try:
                phase = phase_line(tailer.tail_lines())
            except Exception:
                phase = ""
        elapsed = time.monotonic() - self._started_at
        format_elapsed = getattr(core, "format_elapsed", None)
        if callable(format_elapsed):
            try:
                clock = format_elapsed(elapsed)
            except Exception:
                clock = f"{int(elapsed)}s"
        else:
            clock = f"{int(elapsed)}s"
        text = f"{self._run_base or 'Running'} · {clock}"
        if phase:
            text = f"{text} · {phase}"
        self._set_status(text)

    def stop_run(self):
        """Terminate the running process, if any (benchdesk parity: stop)."""
        proc = self._proc
        if proc is None:
            return
        self._stop_requested = True
        self._set_status("Stopping run…")
        terminate = getattr(proc, "terminate", None)
        try:
            if callable(terminate):
                terminate()
                return
            raise AttributeError("terminate unavailable")
        except Exception:
            kill = getattr(proc, "kill", None)
            if callable(kill):
                try:
                    kill()
                except Exception:
                    pass

    stop = stop_run

    def closeEvent(self, event):
        self._poll_timer.stop()
        super().closeEvent(event)
