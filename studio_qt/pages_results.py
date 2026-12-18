"""Results page for the PySide6 Studio shell (Qt bitelets W3 + P3).

Layout mirrors the Tk results page in ``benchdesk.py``
(``result_page``, ``update_results``, ``render_gate_summary``,
``render_results_screen``, ``gate_strip_tag``, ``draw_bars``,
``show_failed_runs_dialog``, ``import_result``, ``export_results``),
top to bottom: page-local header (title + project name), the
"FairBench gates" strip, the cyberpunk results screen panel, the
filter/button row (sessions, metric, passes, status, Failed runs /
Export CSV / Import ZIP), then the FPS chart (or the nebula-style
empty art panel) above the records table, with gate/fair details in
a pane below the table. Data comes from ``bench_core``:
``results(project)`` gathers per-folder records via
``result_records(file_names, read, group, run)`` and attaches gate
extras read by ``read_fairbench_gates(source)`` (see
``_attach_gate_extras``). Imports use ``core.zip_results`` and
exports write the same CSV columns as ``benchdesk.export_results``.

Record keys used here are the ones those functions produce: ``label``,
``scope``, ``pass``, ``capture``, ``game``, ``p99``, ``ram``, ``status``
(plus optional ``watched_pid``, ``watched_proc``, ``last_title``) and
the gate extras ``gates``, ``gate_overall``, ``console_values_held``,
``fair``, ``kit_version``, ``schema``, ``kit_warning``, ``fairbench``.

This page is read-only apart from import/export file dialogs. Imports
are limited to ``bench_core``, PySide6, stdlib, and the optional
``studio_qt.theme``/``studio_qt.widgets`` helpers, imported
lazily/guarded so this file imports standalone (local color fallbacks
apply). ``window`` needs only ``.state``, ``.project``, ``.save()``,
``.show_page(name)`` and ``.set_status(text)``.
"""

import csv
import html
from pathlib import Path

try:
    import bench_core as core
except Exception:  # bench_core sits beside this package at the repo root.
    core = None

try:
    from studio_qt import theme as _qt_theme
except Exception:
    _qt_theme = None
try:
    from studio_qt import widgets as _qt_widgets
except Exception:
    _qt_widgets = None

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWidgets import QMessageBox

EMPTY_TEXT = "No benchmark results yet — run a benchmark or import a result ZIP."
EMPTY_TITLE = "No benchmark results yet"
EMPTY_SUBTITLE = "Run a benchmark or import a result ZIP."
NO_MATCH_TEXT = "No records match the current filters."
COLUMNS = ("Build", "Pass / Run", "Avg FPS", "P99 ms", "RAM peak (MiB)", "Status")
# benchdesk.py render_gate_summary field order and captions.
GATE_FIELDS = (
    ("gate_overall", "Gate receipt"),
    ("G1", "G1 Pipelines"),
    ("G2", "G2 RT Geometry"),
    ("G3", "G3 Present Sync"),
    ("G4", "G4 Loops/Mesh"),
    ("Item5", "Item 5 FG"),
    ("consoleValuesHeld", "consoleValuesHeld"),
)
FAIR_FIELDS = ("consoleValuesHeld", "restored", "ranOnOwnSettings", "findings", "imageDetail")
# Cyberpunk results screen colors: benchdesk render_results_screen uses
# a #080A16 card with #00F0FF heading/border; P3 pins the panel to the
# darker #05060f background with a #19d3da border (same cyan family).
SCREEN_BG = "#05060f"
SCREEN_FG = "#00F0FF"
SCREEN_BORDER = "#19d3da"
SCREEN_HEADING = "FAIRBENCH // CYBERPUNK RESULTS SCREEN"
NO_SCREEN_TEXT = (
    "No FairBench results screen in this result. Run the FairBench "
    "Kit to generate results_screen.json / results_screen.png "
    "inside the ZIP."
)
_METRIC_LABELS_FALLBACK = (
    "Frame capture average FPS",
    "Game-reported average FPS",
    "99th-percentile frame time",
    "Process memory peak",
)
# benchdesk result_page metric combo: core.METRICS labels, then timelines.
METRIC_TIMELINES = ("Game FPS over time", "Process memory over time")


def metric_options():
    """Metric combo labels, mirroring benchdesk result_page."""
    labels = list(core.METRICS) if core is not None else list(_METRIC_LABELS_FALLBACK)
    return [*labels, *METRIC_TIMELINES]


_DEFAULT_COLORS = {
    "pass": "#2e7d32",
    "fail": "#c62828",
    "hold": "#9a6a00",
    "reject_fg": "#ffffff",
    "reject_bg": "#c62828",
    "muted": "#6b7686",
}
_ROLE_ALIASES = {"success": "pass", "danger": "fail", "error": "fail", "warning": "hold"}
CHART_COLORS = ("#83d6f4", "#a9a0ff", "#6fdfb3", "#ffc585", "#fd8fb2")
_FAILED_MARKERS = ("fail", "error", "crash", "cancel", "abort", "not reached", "timed out", "timeout")
_FAILED_SUMMARY_STATUSES = ("CANCELLED", "CANCELED", "FAILED", "FAIL", "ERROR")


def verdict_role(text):
    """Color role for one gate verdict, mirroring benchdesk.gate_strip_tag."""
    value = str(text)
    if value in ("PASS", "true"):
        return "pass"
    if value in ("FAIL", "false"):
        return "fail"
    if value == "REJECT":
        return "reject"
    if value == "HOLD":
        return "hold"
    return "value"


def format_number(value):
    """Format a metric like benchdesk (``:g``), ``—`` when missing."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:g}"
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


def _bool_text(value):
    """benchdesk render_gate_summary spelling: true/false, else —."""
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "—" if value is None else str(value)


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "; ".join(str(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(f"{key}: {item}" for key, item in value.items())
    return str(value)


def _theme_colors():
    colors = dict(_DEFAULT_COLORS)
    for module in (_qt_theme, _qt_widgets):
        if module is None:
            continue
        for attr in ("COLORS", "PALETTE"):
            mapping = getattr(module, attr, None)
            if not isinstance(mapping, dict):
                continue
            for key, value in mapping.items():
                if not isinstance(value, str):
                    continue
                role = _ROLE_ALIASES.get(str(key), str(key)).lower()
                if role in colors:
                    colors[role] = value
    return colors


def _avg_fps(record):
    """Headline average FPS: game-reported, falling back to capture."""
    game = record.get("game")
    return game if game is not None else record.get("capture")


def _low_value(record):
    """1% low when a record carries one, else the p99 frame time (ms)."""
    for key in ("low1", "one_percent_low", "low_1", "p99"):
        if record.get(key) is not None:
            return record.get(key)
    return None


def _build_text(record):
    label = str(record.get("label") or "")
    run = label.rsplit(" / ", 1)[0] if " / " in label else label
    run = run.strip()
    if run:
        return run
    return str(record.get("build") or record.get("run") or "—")


def is_failed_record(record):
    """True when a record reads as a failed/cancelled run.

    Simplified faithful analogue of benchdesk's failed-runs dialog
    (``core.fairbench_failed_runs`` lists cancelled FairBench folders):
    the record status mentions failure/crash/cancellation, exits with
    a nonzero code, reached no world, or its FairBench run summary
    ended cancelled/failed. A bare gate REJECT is not a failed run.
    """
    low = str(record.get("status") or "").lower()
    if low.startswith("exit "):
        try:
            if int(low[5:].strip().split()[0]) > 0:
                return True
        except (ValueError, IndexError):
            pass
    if any(marker in low for marker in _FAILED_MARKERS):
        return True
    bench = record.get("fairbench")
    summary = bench.get("run_summary") if isinstance(bench, dict) else None
    if isinstance(summary, dict):
        overall = str(summary.get("overallStatus") or "").upper()
        if overall in _FAILED_SUMMARY_STATUSES:
            return True
    return False


def _gates_dict(record):
    gates = record.get("gates")
    if not isinstance(gates, dict) or not gates:
        bench = record.get("fairbench")
        receipt = bench.get("gate_receipt") if isinstance(bench, dict) else None
        candidate = receipt.get("gates") if isinstance(receipt, dict) else None
        if isinstance(candidate, dict):
            gates = candidate
    return gates if isinstance(gates, dict) else {}


def _fair_dict(record):
    fair = record.get("fair")
    if not isinstance(fair, dict) or not fair:
        bench = record.get("fairbench")
        candidate = bench.get("fair") if isinstance(bench, dict) else None
        if isinstance(candidate, dict) and candidate:
            fair = candidate
    return fair if isinstance(fair, dict) else {}


def _gate_value(gates, key):
    entry = gates.get(key)
    if isinstance(entry, dict):
        entry = entry.get("status", "")
    text = "" if entry is None else str(entry)
    return text or "—"


def _screen_dict(record):
    if not isinstance(record, dict):
        return {}
    bench = record.get("fairbench")
    screen = bench.get("results_screen") if isinstance(bench, dict) else None
    if not isinstance(screen, dict) or not screen:
        candidate = record.get("results_screen")
        screen = candidate if isinstance(candidate, dict) else {}
    return screen if isinstance(screen, dict) else {}


def _orbit_path():
    """assets/lunar-orbit.png beside the repo root (this file's parent)."""
    candidates = (
        Path(__file__).resolve().parent.parent / "assets" / "lunar-orbit.png",
        Path.cwd() / "assets" / "lunar-orbit.png",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def _faded_pixmap(path, height=168, max_width=560, opacity=0.45):
    """Lunar-orbit art scaled to ``height`` and faded for text overlay."""
    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return pixmap
    scaled = pixmap.scaledToHeight(max(1, height), Qt.TransformationMode.SmoothTransformation)
    if scaled.width() > max_width:
        scaled = scaled.scaledToWidth(max_width, Qt.TransformationMode.SmoothTransformation)
    faded = QPixmap(scaled.size())
    faded.fill(Qt.GlobalColor.transparent)
    painter = QPainter(faded)
    painter.setOpacity(opacity)
    painter.drawPixmap(0, 0, scaled)
    painter.end()
    return faded


class FpsChart(QWidget):
    """Horizontal bar chart for the selected metric, benchdesk-style.

    ``draw_bars`` in benchdesk draws one row per record for the metric
    chosen in its combo (``core.METRICS`` key/unit), with the record
    label at left and ``value unit`` at the bar end. Timeline metric
    labels fall back to headline average FPS bars here (avg FPS,
    metric-independent) instead of trace lines. The title shows the
    metric label and the top-right corner shows min/max labels.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fpsChart")
        self.setMinimumHeight(150)
        self._records = []
        options = metric_options()
        self._metric_label = options[0] if options else _METRIC_LABELS_FALLBACK[0]
        self._colors = list(CHART_COLORS)

    def set_metric(self, label):
        if label:
            self._metric_label = str(label)
        self.update()

    def set_records(self, records, metric_label=None):
        if metric_label:
            self._metric_label = str(metric_label)
        self._records = [record for record in (records or []) if isinstance(record, dict)]
        self.update()

    def metric_key(self):
        """Record key for the current metric (None means avg FPS bars)."""
        label = self._metric_label
        if core is not None and label in core.METRICS:
            return core.METRICS[label][0]
        if label.startswith("Game"):
            return "game_trace"
        if label.startswith("Process"):
            return "ram_trace"
        return None

    def _record_value(self, record):
        key = self.metric_key()
        if key in (None, "game_trace", "ram_trace"):
            return _avg_fps(record)
        return record.get(key)

    def bars(self):
        """(label, float value) per record with a measurement, in order."""
        rows = []
        for record in self._records:
            value = self._record_value(record)
            if value is None or isinstance(value, bool):
                continue
            try:
                rows.append((str(record.get("label") or "—"), float(value)))
            except (TypeError, ValueError):
                continue
        return rows

    def values(self):
        """Bar values in record order (measurements only)."""
        return [value for _label, value in self.bars()]

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self._paint(painter)
        finally:
            painter.end()
        super().paintEvent(event)

    def _unit(self):
        label = self._metric_label
        if core is not None and label in core.METRICS:
            return core.METRICS[label][1]
        return "MiB" if label.startswith("Process") else "FPS"

    def _paint(self, painter):
        rect = self.rect()
        width, height = rect.width(), rect.height()
        if width <= 0 or height <= 0:
            return
        # benchdesk paints the chart on palette.panel (dark in every
        # theme); fixed dark colors stay readable under QSS theming,
        # unlike QPalette roles which stylesheets do not update.
        painter.fillRect(rect, QColor("#1a2632"))
        muted = QColor("#acbed0")
        text_color = QColor("#edf3f8")
        title_font = QFont("SansSerif", 11)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(text_color)
        painter.drawText(10, 24, self._metric_label)
        data = self.bars()
        if not data:
            painter.setFont(QFont("SansSerif", 10))
            painter.setPen(muted)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                             "No measurements for this metric in the selected runs.")
            return
        unit = self._unit()
        numbers = [value for _label, value in data]
        low, high = min(numbers), max(numbers)
        painter.setFont(QFont("SansSerif", 9))
        painter.setPen(muted)
        painter.drawText(rect.adjusted(0, 8, -10, 0),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                         f"min {low:g} {unit} · max {high:g} {unit}")
        spacing = 24
        count = max(1, (height - 48) // spacing)
        shown = data[:count]
        label_width = min(250, max(90, int(width * 0.34)))
        left = 10 + label_width
        right = max(left + 40, width - 100)
        small = QFont("SansSerif", 9)
        metrics = QFontMetrics(small)
        painter.setFont(small)
        for index, (label, value) in enumerate(shown):
            y = 42 + spacing * index
            painter.setPen(text_color)
            elided = metrics.elidedText(label, Qt.TextElideMode.ElideRight, max(20, label_width - 6))
            painter.drawText(10, y + 10, elided)
            painter.fillRect(left, y + 2, right - left, 10, QColor("#334455"))
            if value and high:
                fill_width = int((right - left) * value / high)
                if fill_width > 0:
                    color = QColor(self._colors[index % len(self._colors)])
                    painter.fillRect(left, y + 2, fill_width, 10, color)
            painter.setPen(muted)
            end = left + (int((right - left) * value / high) if high else 0)
            painter.drawText(end + 8, y + 11, f"{value:g} {unit}")
        if len(data) > count:
            painter.setPen(muted)
            painter.drawText(rect.adjusted(0, 0, -10, -8),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                             f"{count} of {len(data)} · Select rows to compare")


class ResultsPage(QWidget):
    """Results page: gates strip, cyberpunk screen, chart and table.

    ``window`` provides ``.state``, ``.project`` (active project dict),
    ``.save()``, ``.show_page(name)`` and ``.set_status(text)``; a stub
    exposing exactly those is enough (project access is guarded).
    Optional ``window.palette`` (dict or attribute object with
    success/danger/warning/muted) overrides the fixed gate colors.
    """

    def __init__(self, window):
        super().__init__()
        self.window = window
        try:
            self.state = getattr(window, "state", None)
        except Exception:
            self.state = None
        self.records = []
        self._visible = []
        self._failed_only = False
        self._colors = _theme_colors()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        header_frame = QFrame(self)
        header_frame.setObjectName("PageHeader")
        header_row = QHBoxLayout(header_frame)
        header_row.setContentsMargins(12, 8, 12, 8)
        try:
            from studio_qt.widgets import glyph_label

            palette = getattr(window, "palette", None)
            accent = str((palette or {}).get("accent") or "#83d6f4") if isinstance(palette, dict) else "#83d6f4"
            header_row.addWidget(glyph_label("results_icon", 23, accent, header_frame))
        except Exception:  # noqa: BLE001 - icon is cosmetic only
            pass
        title = QLabel("Results")
        title.setObjectName("resultsTitle")
        title_font = QFont("SansSerif", 14)
        title_font.setBold(True)
        title.setFont(title_font)
        header_row.addWidget(title)
        header_row.addStretch(1)
        self.project_label = QLabel("")
        self.project_label.setObjectName("projectLabel")
        self.project_label.setStyleSheet(f"color:{self._colors['muted']}")
        header_row.addWidget(self.project_label)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setObjectName("refreshButton")
        self.refresh_button.clicked.connect(self.refresh)
        header_row.addWidget(self.refresh_button)
        layout.addWidget(header_frame)

        layout.addWidget(self._build_gates_strip())
        layout.addWidget(self._build_screen_panel())
        layout.addLayout(self._build_filter_row())

        self.chart = FpsChart(self)
        self.fps_chart = self.chart
        self.chart.setFixedHeight(168)
        layout.addWidget(self.chart)

        layout.addWidget(self._build_empty_panel(), 1)

        self.table = QTableWidget(0, len(COLUMNS))
        self.results_table = self.table
        self.table.setObjectName("resultsTable")
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        header.setStretchLastSection(True)
        for index in range(len(COLUMNS)):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.setMinimumHeight(120)

        self.details = QTextEdit()
        self.details_view = self.details
        self.details.setObjectName("detailsView")
        self.details.setReadOnly(True)
        self.details.setMinimumHeight(110)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(self.details)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        self.splitter = splitter
        layout.addWidget(splitter, 1)

        apply_page = getattr(_qt_theme, "apply_page", None) if _qt_theme else None
        if callable(apply_page):
            try:
                apply_page(self)
            except Exception:
                pass

        self.refresh()

    # -- panel builders -----------------------------------------------------
    def _build_gates_strip(self):
        frame = QFrame(self)
        frame.setObjectName("gatesStrip")
        frame.setStyleSheet("QFrame#gatesStrip{border:1px solid #334455;border-radius:6px;}")
        box = QVBoxLayout(frame)
        box.setContentsMargins(10, 6, 10, 6)
        box.setSpacing(2)
        heading = QLabel("FairBench gates")
        heading.setObjectName("gatesHeading")
        heading.setStyleSheet(f"color:{self._colors['muted']};font-weight:bold")
        box.addWidget(heading)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.gate_labels = {}
        for key, caption in GATE_FIELDS:
            cell = QVBoxLayout()
            cell.setContentsMargins(0, 0, 0, 0)
            cell.setSpacing(0)
            value = QLabel("—")
            value.setObjectName(f"gateValue-{key}")
            value_font = QFont("SansSerif", 12)
            value_font.setBold(True)
            value.setFont(value_font)
            value.setProperty("gateRole", "value")
            value.setProperty("verdict", "—")
            cell.addWidget(value)
            caption_label = QLabel(caption)
            caption_label.setObjectName(f"gateCaption-{key}")
            caption_font = QFont("SansSerif", 8)
            caption_label.setFont(caption_font)
            caption_label.setStyleSheet(f"color:{self._colors['muted']}")
            cell.addWidget(caption_label)
            row.addLayout(cell, 1)
            self.gate_labels[key] = value
        box.addLayout(row)
        self.gates_frame = frame
        return frame

    def _build_screen_panel(self):
        frame = QFrame(self)
        frame.setObjectName("resultsScreenPanel")
        frame.setStyleSheet(
            f"QFrame#resultsScreenPanel{{background-color:{SCREEN_BG};"
            f"border:1px solid {SCREEN_BORDER};border-radius:6px;}}"
        )
        box = QVBoxLayout(frame)
        box.setContentsMargins(10, 8, 10, 8)
        box.setSpacing(4)
        self.screen_heading = QLabel(SCREEN_HEADING)
        self.screen_heading.setObjectName("resultsScreenHeading")
        heading_font = QFont("Monospace", 11)
        heading_font.setBold(True)
        self.screen_heading.setFont(heading_font)
        self.screen_heading.setStyleSheet(
            f"color:{SCREEN_FG};background-color:{SCREEN_BG};font-weight:bold"
        )
        box.addWidget(self.screen_heading)
        self.results_screen = QPlainTextEdit()
        self.results_screen_text = self.results_screen
        self.results_screen.setObjectName("resultsScreen")
        self.results_screen.setReadOnly(True)
        self.results_screen.setFixedHeight(132)
        mono = QFont("Monospace", 9)
        self.results_screen.setFont(mono)
        self.results_screen.setStyleSheet(
            f"QPlainTextEdit{{background-color:{SCREEN_BG};color:{SCREEN_FG};"
            f"border:1px solid {SCREEN_BORDER};font-family:monospace;}}"
        )
        box.addWidget(self.results_screen)
        self.screen_frame = frame
        return frame

    def _build_empty_panel(self):
        panel = QFrame(self)
        panel.setObjectName("emptyPanel")
        panel.setMinimumHeight(168)
        grid = QGridLayout(panel)
        grid.setContentsMargins(10, 6, 10, 6)
        grid.setSpacing(0)
        self.empty_art_label = QLabel()
        self.empty_art_label.setObjectName("emptyArt")
        self.empty_art_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # Keep a large faded source so the art can fill the panel on
        # resize (benchdesk paints the nebula across the whole empty area).
        self._empty_art_source = _faded_pixmap(_orbit_path(), height=720,
                                               max_width=1920)
        self._empty_art_size = None
        pixmap = _faded_pixmap(_orbit_path())
        if not pixmap.isNull():
            self.empty_art_label.setPixmap(pixmap)
        grid.addWidget(self.empty_art_label, 0, 0)
        texts = QWidget()
        texts.setStyleSheet("background: transparent;")
        text_box = QVBoxLayout(texts)
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(2)
        self.empty_label = QLabel(EMPTY_TITLE)
        self.empty_label.setObjectName("emptyLabel")
        self.empty_label.setStyleSheet("background: transparent;")
        title_font = QFont("SansSerif", 15)
        title_font.setBold(True)
        self.empty_label.setFont(title_font)
        self.empty_label.setMinimumWidth(340)
        self.empty_label.setWordWrap(True)
        text_box.addWidget(self.empty_label)
        self.empty_subtitle = QLabel(EMPTY_SUBTITLE)
        self.empty_subtitle.setObjectName("emptySubtitle")
        self.empty_subtitle.setStyleSheet(
            f"background: transparent;color:{self._colors['muted']}"
        )
        self.empty_subtitle.setMinimumWidth(340)
        self.empty_subtitle.setWordWrap(True)
        text_box.addWidget(self.empty_subtitle)
        grid.addWidget(texts, 0, 0)
        grid.setAlignment(texts, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.empty_panel = panel
        return panel

    def _build_filter_row(self):
        row = QHBoxLayout()
        row.setSpacing(6)
        self.scope_combo = self._make_combo("scopeFilter", "Scope", row)
        metric_label = QLabel("Metric:")
        row.addWidget(metric_label)
        self.metric_combo = QComboBox()
        self.metric_combo.setObjectName("metricFilter")
        self.metric_combo.setMaximumWidth(190)
        self.metric_combo.blockSignals(True)
        self.metric_combo.addItems(metric_options())
        self.metric_combo.blockSignals(False)
        self.metric_combo.currentTextChanged.connect(self._on_metric_changed)
        row.addWidget(self.metric_combo)
        # No self.metric alias: QWidget.metric() is a virtual method.
        self.pass_combo = self._make_combo("passFilter", "Pass", row)
        self.status_combo = self._make_combo("statusFilter", "Status", row)
        row.addStretch(1)
        self.failed_button = QPushButton("Failed runs")
        self.failed_button.setProperty("shortText", "Failed")
        self.failed_button.setObjectName("failedRunsButton")
        self.failed_button.setCheckable(True)
        self.failed_button.clicked.connect(self.toggle_failed_runs)
        row.addWidget(self.failed_button)
        self.export_button = QPushButton("Export CSV")
        self.export_button.setProperty("shortText", "Export")
        self.export_button.setObjectName("exportCsvButton")
        self.export_button.clicked.connect(self.export_results)
        row.addWidget(self.export_button)
        self.import_button = QPushButton("Import ZIP")
        self.import_button.setProperty("shortText", "Import")
        self.import_button.setObjectName("importZipButton")
        self.import_button.clicked.connect(self.import_result)
        row.addWidget(self.import_button)
        self._filter_buttons = [self.failed_button, self.export_button, self.import_button]
        self._filter_row = row
        return row

    def _update_empty_art(self):
        """Scale the empty-panel art to the panel so it fills like Tk's."""
        source = getattr(self, "_empty_art_source", None)
        label = getattr(self, "empty_art_label", None)
        panel = getattr(self, "empty_panel", None)
        if source is None or label is None or panel is None or source.isNull():
            return
        size = panel.size()
        if size.width() <= 1 or size.height() <= 1:
            return
        if self._empty_art_size == size:
            return
        self._empty_art_size = size
        label.setPixmap(source.scaled(
            size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):  # noqa: N802 - Qt override name
        super().resizeEvent(event)
        try:
            from studio_qt.widgets import elide_buttons

            buttons = getattr(self, "_filter_buttons", [])
            row = getattr(self, "_filter_row", None)
            chrome = 48
            if row is not None:
                for index in range(row.count()):
                    item = row.itemAt(index)
                    widget = item.widget() if item else None
                    if widget is not None and widget not in buttons:
                        width = widget.sizeHint().width()
                        if widget.maximumWidth() < 16777215:
                            width = min(width, widget.maximumWidth())
                        chrome += width + 6
            elide_buttons(buttons, self.width() - chrome)
        except Exception:  # noqa: BLE001 - cosmetic only
            pass
        try:
            self._update_empty_art()
        except Exception:  # noqa: BLE001 - cosmetic only
            pass

    def _make_combo(self, object_name, caption, row):
        label = QLabel(f"{caption}:")
        row.addWidget(label)
        combo = QComboBox()
        combo.setObjectName(object_name)
        combo.setMaximumWidth(190 if object_name == "metricFilter" else 140)
        combo.blockSignals(True)
        combo.addItem("All")
        combo.blockSignals(False)
        combo.currentTextChanged.connect(self._apply_filters)
        row.addWidget(combo)
        return combo

    # -- window contract -------------------------------------------------
    def _project(self):
        try:
            project = getattr(self.window, "project", None)
        except Exception:
            return None
        return project

    def _notify_status(self, text):
        try:
            notify = getattr(self.window, "set_status", None)
        except Exception:
            return
        if callable(notify):
            try:
                notify(text)
            except Exception:
                pass

    def _save_window(self):
        try:
            save = getattr(self.window, "save", None)
        except Exception:
            return
        if callable(save):
            try:
                save()
            except Exception:
                pass

    def _refresh_project_label(self):
        project = self._project()
        name = ""
        if isinstance(project, dict):
            name = str(project.get("name") or "")
            if not name and project.get("root"):
                name = Path(str(project["root"])).name
        self.project_label.setText(name)

    def _palette_color(self, *names):
        """window.palette color (dict or attrs), guarded; None if absent."""
        try:
            palette = getattr(self.window, "palette", None)
        except Exception:
            return None
        if palette is None:
            return None
        for name in names:
            value = palette.get(name) if isinstance(palette, dict) else getattr(palette, name, None)
            if isinstance(value, str) and value:
                return value
        return None

    def _verdict_color(self, text):
        role = verdict_role(text)
        if role == "pass":
            return self._palette_color("success") or self._colors["pass"]
        if role in ("fail", "reject"):
            return self._palette_color("danger") or self._colors["fail"]
        if role == "hold":
            return self._palette_color("warning") or self._colors["hold"]
        return self._palette_color("muted") or self._colors["muted"]

    # -- data loading ------------------------------------------------------
    def _load_records(self, project):
        """Records via core.results(project), benchdesk's data flow.

        Falls back to a direct ``core.result_records(project)`` call
        (attaching gate extras via ``read_fairbench_gates``) so a
        one-argument patched ``result_records`` also works. Never
        raises: any failure yields an empty list.
        """
        if project is None or core is None:
            return []
        records = None
        results_fn = getattr(core, "results", None)
        if callable(results_fn):
            try:
                candidate = results_fn(project)
            except Exception:
                candidate = None
            if isinstance(candidate, list):
                records = candidate
        if records is None:
            record_fn = getattr(core, "result_records", None)
            if callable(record_fn):
                try:
                    candidate = record_fn(project)
                except Exception:
                    candidate = None
                if isinstance(candidate, list):
                    records = candidate
                    self._ensure_gate_extras(records, project)
        if not isinstance(records, list):
            return []
        return [record for record in records if isinstance(record, dict)]

    def _ensure_gate_extras(self, records, project):
        """Mirror bench_core._attach_gate_extras for direct records."""
        if not records or core is None:
            return
        if all("gates" in record or "kit_warning" in record for record in records):
            return
        reader = getattr(core, "read_fairbench_gates", None)
        if not callable(reader):
            return
        source = project.get("root") or "" if isinstance(project, dict) else ""
        extras = None
        for args in ((source,), (), ("",)):
            try:
                extras = reader(*args)
                break
            except TypeError:
                continue
            except Exception:
                extras = None
                break
        if not isinstance(extras, dict) or not extras:
            return
        for record in records:
            if "gates" not in record:
                record["gates"] = dict(extras.get("gates") or {})
            if "gate_overall" not in record:
                record["gate_overall"] = extras.get("gate_overall", "")
            if "console_values_held" not in record:
                record["console_values_held"] = extras.get("console_values_held")
            if "fair" not in record:
                record["fair"] = dict(extras.get("fair_merged") or extras.get("fair") or {})
            if "kit_version" not in record:
                record["kit_version"] = extras.get("kit_version", "")
            if "schema" not in record:
                record["schema"] = extras.get("schema", "")
            if "kit_warning" not in record:
                record["kit_warning"] = extras.get("kit_warning", "")
            if "fairbench" not in record:
                record["fairbench"] = {
                    "gate_receipt": extras.get("gate_receipt", {}),
                    "fair": extras.get("fair", {}),
                    "results_screen": extras.get("results_screen", {}),
                    "manifest": extras.get("manifest", {}),
                    "run_summary": extras.get("run_summary", {}),
                }

    # -- refresh / filtering ----------------------------------------------
    def refresh(self, *_args):
        """Reload records for the active project and repaint."""
        self.records = self._load_records(self._project())
        for combo, key in (
            (self.scope_combo, "scope"),
            (self.pass_combo, "pass"),
            (self.status_combo, "status"),
        ):
            self._populate_combo(combo, self._distinct(key))
        self._select_default_metric()
        self._refresh_project_label()
        self._apply_filters()
        has_records = bool(self.records)
        self.empty_panel.setVisible(not has_records)
        self.chart.setVisible(has_records)
        # benchdesk's result page shows only the empty art panel when
        # there are no records; the table/details splitter would
        # otherwise squeeze it and clip its own empty message.
        self.splitter.setVisible(has_records)
        if has_records:
            self._notify_status(self._status_text())

    def _status_text(self):
        if not self.records:
            return EMPTY_TEXT
        if self._failed_only:
            return f"Failed runs: {len(self._visible)} of {len(self.records)} shown"
        return f"Results: {len(self._visible)} of {len(self.records)} shown"

    def _select_default_metric(self):
        """First metric with data, like benchdesk result_page."""
        if core is None or not self.records:
            return
        metrics = getattr(core, "METRICS", None)
        if not isinstance(metrics, dict) or not metrics:
            return
        combos = getattr(self, "metric_combo", None)
        if combos is None:
            return
        current_key = metrics.get(combos.currentText(), (None, None))[0]
        if current_key and any(r.get(current_key) is not None for r in self.records):
            return
        for label, (key, _unit) in metrics.items():
            if any(r.get(key) is not None for r in self.records):
                combos.setCurrentText(label)
                return

    def _distinct(self, key):
        values = []
        for record in self.records:
            value = record.get(key)
            if value is None:
                continue
            text = str(value)
            if text not in values:
                values.append(text)
        return values

    @staticmethod
    def _populate_combo(combo, values):
        current = combo.currentText()
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("All")
            combo.addItems(values)
            combo.setCurrentText(current if current in ("All", *values) else "All")
        finally:
            combo.blockSignals(False)

    @staticmethod
    def _matches(record, key, selected):
        return selected == "All" or str(record.get(key) or "") == selected

    def _combo_text(self, name):
        combo = getattr(self, name, None)
        return combo.currentText() if combo is not None else "All"

    def _apply_filters(self, *_args):
        if not hasattr(self, "scope_combo"):
            return
        scope = self._combo_text("scope_combo")
        pass_name = self._combo_text("pass_combo")
        status = self._combo_text("status_combo")
        self._visible = [
            record
            for record in self.records
            if self._matches(record, "scope", scope)
            and self._matches(record, "pass", pass_name)
            and self._matches(record, "status", status)
            and (not self._failed_only or is_failed_record(record))
        ]
        self._fill_table()
        self.chart.set_records(self._visible, self._combo_text("metric_combo"))
        self._show_current_details()

    def _on_metric_changed(self, *_args):
        combo = getattr(self, "metric_combo", None)
        if combo is not None:
            self.chart.set_metric(combo.currentText())
        self.chart.set_records(self._visible)

    def filtered_records(self):
        """Records currently shown in the table (after filters)."""
        return list(self._visible)

    def _fill_table(self):
        self.table.setRowCount(len(self._visible))
        for row, record in enumerate(self._visible):
            values = (
                _build_text(record),
                str(record.get("pass") or "—"),
                format_number(_avg_fps(record)),
                format_number(_low_value(record)),
                format_number(record.get("ram")),
                str(record.get("status") or "—"),
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))

    # -- current record: gates strip, screen panel, details pane ------------
    def _current_record(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._visible):
            return self._visible[row]
        # benchdesk render_gate_summary falls back to the latest record.
        return self._visible[-1] if self._visible else None

    def current_record(self):
        return self._current_record()

    def _on_selection_changed(self):
        self._show_current_details()

    def _show_current_details(self):
        record = self._current_record()
        self._update_gates(record)
        self._update_screen(record)
        self.details.setHtml(self._details_html(record))

    def _gate_values(self, record):
        """Gate strip values, mirroring benchdesk.render_gate_summary."""
        gates = _gates_dict(record) if record else {}
        fair = _fair_dict(record) if record else {}
        if record is not None and record.get("console_values_held") is True:
            held = "true"
        elif record is not None and record.get("console_values_held") is False:
            held = "false"
        elif "consoleValuesHeld" in fair:
            held = _bool_text(fair.get("consoleValuesHeld"))
        else:
            held = "—"
        return {
            "gate_overall": str(record.get("gate_overall") or "—") if record else "—",
            "G1": _gate_value(gates, "G1"),
            "G2": _gate_value(gates, "G2"),
            "G3": _gate_value(gates, "G3"),
            "G4": _gate_value(gates, "G4"),
            "Item5": _gate_value(gates, "Item5"),
            "consoleValuesHeld": held,
        }

    def _update_gates(self, record=None):
        labels = getattr(self, "gate_labels", None)
        if not labels:
            return
        if record is None and self._visible:
            record = self._current_record()
        values = self._gate_values(record)
        for key, label in labels.items():
            text = str(values.get(key, "—"))
            role = verdict_role(text)
            color = self._verdict_color(text)
            label.setText(text)
            label.setProperty("gateRole", role)
            label.setProperty("verdict", text)
            label.setStyleSheet(f"color:{color};font-weight:bold")

    def _screen_plain_text(self, record):
        """Cyberpunk screen text, simplified from benchdesk's renderer."""
        screen = _screen_dict(record)
        if not screen:
            return NO_SCREEN_TEXT + "\n"
        results = screen.get("results") or {}
        if not isinstance(results, dict):
            results = {}
        lines = [f"RUN {screen.get('runId', '')}", "", "// RESULTS"]
        lines.append(
            f"Average FPS: {results.get('Average FPS', '—')}    "
            f"Min FPS: {results.get('Min FPS', '—')}    "
            f"Max FPS: {results.get('Max FPS', '—')}"
        )
        lines.append(
            f"1% Low FPS: {results.get('1% Low FPS', '—')}    "
            f"0.1% Low FPS: {results.get('0.1% Low FPS', '—')}"
        )
        lines.append(
            f"Time: {results.get('Time', '—')} s    "
            f"Number of Frames: {results.get('Number of Frames', '—')}"
        )
        for row in results.get("Per-Pass Breakdown") or []:
            if isinstance(row, dict):
                lines.append(
                    f"  {row.get('pass', ''):<16} avg {row.get('avgFps', '—')} FPS | "
                    f"low1 {row.get('low1Fps', '—')} | frames {row.get('frames', '—')} | "
                    f"{row.get('status', '')}"
                )
        for title, group_keys in (
            ("SYSTEM SPECIFICATION", ("systemSpecification",)),
            ("SETTINGS (PARITY LOCKED)", ("settings",)),
            ("FRAME GENERATION / RESOLUTION SCALING", ("frameGeneration", "resolutionScaling")),
            ("RAY TRACING", ("rayTracing",)),
        ):
            lines.append("")
            lines.append(f"// {title}")
            for group_key in group_keys:
                group = screen.get(group_key) or {}
                if isinstance(group, dict):
                    for key, value in group.items():
                        lines.append(f"{key}: {_as_text(value)}")
        strip = screen.get("integrityGateStrip") or {}
        if not isinstance(strip, dict):
            strip = {}
        lines.append("")
        lines.append("// INTEGRITY GATE STRIP")
        badges = [f"{key}={strip.get(key, '—')}"
                  for key in ("G1", "G2", "G3", "G4", "Item 5", "consoleValuesHeld")]
        lines.append("    ".join(badges))
        lines.append(f"fairbench_director.dll SHA-256: {strip.get('fairbench_director.dll SHA-256', '—')}")
        lines.append(f"Active Timeline SHA-256: {strip.get('Active Timeline SHA-256', '—')}")
        lines.append(
            f"Director Mode: {strip.get('directorMode', '—')}    "
            f"Active Timeline: {strip.get('Active Timeline JSON', '—')}"
        )
        return "\n".join(str(line) for line in lines) + "\n"

    def _update_screen(self, record=None):
        view = getattr(self, "results_screen", None)
        if view is None:
            return
        if record is None and self._visible:
            record = self._current_record()
        view.setPlainText(self._screen_plain_text(record))

    def _verdict_span(self, text):
        role = verdict_role(text)
        colors = self._colors
        if role == "pass":
            style = f"color:{colors['pass']};font-weight:bold"
        elif role == "fail":
            style = f"color:{colors['fail']};font-weight:bold"
        elif role == "hold":
            style = f"color:{colors['hold']};font-weight:bold"
        elif role == "reject":
            style = (
                f"color:{colors['reject_fg']};background-color:{colors['reject_bg']};"
                "font-weight:bold"
            )
        else:
            style = f"color:{colors['muted']}"
        return f'<span style="{style}">{html.escape(str(text))}</span>'

    # -- Failed runs / Export CSV / Import ZIP --------------------------------
    def toggle_failed_runs(self, *_args):
        """Toggle the failed-only filter (Failed runs button).

        benchdesk opens a dialog listing cancelled FairBench folders
        (``core.fairbench_failed_runs``); the Qt page instead filters
        the records table to failed/crashed/cancelled runs and reports
        the count through the window status, per the P3 scope.
        """
        self._failed_only = not self._failed_only
        button = getattr(self, "failed_button", None)
        if button is not None:
            button.setChecked(self._failed_only)
        self._apply_filters()
        self._notify_status(self._status_text())
        return self._failed_only

    def export_results(self):
        """Export visible records to CSV, benchdesk export_results columns."""
        records = list(self._visible)
        if not records:
            QMessageBox.warning(self, "Export CSV", "There are no results to export.")
            self._notify_status("No results to export")
            return False
        path, _selected = QFileDialog.getSaveFileName(
            self, "Export CSV", "benchmark-results.csv", "CSV (*.csv)")
        if not path:
            return False
        if Path(path).suffix.lower() != ".csv":
            path = f"{path}.csv"
        keys = ("label", "scope", "pass", "capture", "game", "p99", "ram", "status")

        def spreadsheet_safe(value):
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                return "'" + value
            return value

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(("Run", "Session", "Pass", "Capture average FPS",
                                 "Game average FPS", "P99 frame time (ms)",
                                 "Peak process RAM (MiB)", "Status"))
                writer.writerows(
                    [spreadsheet_safe(record.get(key)) for key in keys]
                    for record in records)
        except OSError as exc:
            QMessageBox.critical(self, "Export CSV", f"Export failed: {exc}")
            self._notify_status(f"Export failed: {exc}")
            return False
        self._notify_status("Results exported")
        return True

    def import_result(self):
        """Import a result ZIP via core.zip_results, benchdesk import_result."""
        path, _selected = QFileDialog.getOpenFileName(
            self, "Import ZIP", "", "Benchmark result ZIP (*.zip)")
        if not path:
            return False
        try:
            if core is None:
                raise ValueError("No supported result summaries were found in this ZIP.")
            if not core.zip_results(Path(path)):
                raise ValueError("No supported result summaries were found in this ZIP.")
        except Exception as exc:
            QMessageBox.warning(self, "Import ZIP", str(exc))
            self._notify_status(f"Import failed: {exc}")
            return False
        project = self._project()
        if isinstance(project, dict):
            imports = list(dict.fromkeys([*(project.get("imports") or []), path]))
            project["imports"] = imports
        self._save_window()
        self.refresh()
        QMessageBox.information(self, "Import ZIP", "Result ZIP imported.")
        self._notify_status("Result ZIP imported")
        return True

    # -- details pane HTML (kept from W3) --------------------------------------
    def _details_html(self, record):
        if record is None:
            text = NO_MATCH_TEXT if self.records else EMPTY_TEXT
            return f"<p>{html.escape(text)}</p>"
        esc = html.escape
        parts = [f"<h3>{esc(str(record.get('label') or '—'))}</h3>"]
        parts.append(
            f"<p>Scope: {esc(str(record.get('scope') or '—'))}"
            f"<br>Pass: {esc(str(record.get('pass') or '—'))}"
            f"<br>Status: {esc(str(record.get('status') or '—'))}</p>"
        )
        parts.append(
            f"<p>Capture avg FPS: {esc(format_number(record.get('capture')))} FPS"
            f"<br>Game avg FPS: {esc(format_number(record.get('game')))} FPS"
            f"<br>P99 frame time: {esc(format_number(record.get('p99')))} ms"
            f"<br>Peak process memory: {esc(format_number(record.get('ram')))} MiB</p>"
        )
        if "watched_pid" in record or "last_title" in record:
            proc = record.get("watched_proc") or "unknown"
            parts.append(
                f"<p>Watched pid {esc(str(record.get('watched_pid', '—')))} "
                f"({esc(str(proc))}) — {esc(str(record.get('last_title', '')))}</p>"
            )
        warning = str(record.get("kit_warning") or "")
        if warning:
            fail = self._colors["fail"]
            parts.append(
                f'<p><span style="color:{fail};font-weight:bold">'
                f"Kit warning: {esc(warning)}</span></p>"
            )
        parts.append(self._gates_html(record))
        parts.append(self._fair_html(record))
        kit_version = str(record.get("kit_version") or "")
        schema = str(record.get("schema") or "")
        if kit_version or schema:
            parts.append(
                f"<p>Kit version: {esc(kit_version or '—')}"
                f"<br>Schema: {esc(schema or '—')}</p>"
            )
        parts.append(self._screen_html(record))
        return "".join(parts)

    def _gates_html(self, record):
        gates = _gates_dict(record)
        fair = _fair_dict(record)
        if "console_values_held" in record:
            held = _bool_text(record.get("console_values_held"))
        else:
            held = _bool_text(fair.get("consoleValuesHeld"))
        lines = ["<h4>FairBench gates</h4><p>"]
        for key, caption in GATE_FIELDS:
            if key == "gate_overall":
                value = str(record.get("gate_overall") or "—")
            elif key == "consoleValuesHeld":
                value = held
            else:
                value = _gate_value(gates, key)
            lines.append(
                f"{html.escape(caption)}: {self._verdict_span(value)}<br>"
            )
        lines.append("</p>")
        return "".join(lines)

    def _fair_html(self, record):
        fair = _fair_dict(record)
        present = [key for key in FAIR_FIELDS if key in fair]
        held = record.get("console_values_held")
        if not present and held is None:
            return ""
        lines = ["<h4>Fair</h4><p>"]
        if "consoleValuesHeld" not in fair and held is not None:
            lines.append(
                f"consoleValuesHeld: {self._verdict_span(_bool_text(held))}<br>"
            )
        for key in present:
            value = fair.get(key)
            if key == "consoleValuesHeld":
                rendered = self._verdict_span(_bool_text(value))
            elif isinstance(value, bool):
                rendered = self._verdict_span(_bool_text(value))
            else:
                rendered = html.escape(_as_text(value))
            lines.append(f"{html.escape(key)}: {rendered}<br>")
        lines.append("</p>")
        return "".join(lines)

    def _screen_html(self, record):
        screen = _screen_dict(record)
        if not screen:
            muted = self._colors["muted"]
            return f'<p><span style="color:{muted}">{html.escape(NO_SCREEN_TEXT)}</span></p>'
        esc = html.escape
        screen_results = screen.get("results") or {}
        if not isinstance(screen_results, dict):
            screen_results = {}
        parts = [f"<h4>FairBench results screen — RUN {esc(str(screen.get('runId', '')))}</h4>"]
        parts.append("<h5>Results</h5><p>")
        parts.append(
            f"Average FPS: {esc(str(screen_results.get('Average FPS', '—')))}"
            f" &nbsp; Min FPS: {esc(str(screen_results.get('Min FPS', '—')))}"
            f" &nbsp; Max FPS: {esc(str(screen_results.get('Max FPS', '—')))}<br>"
        )
        parts.append(
            f"1% Low FPS: {esc(str(screen_results.get('1% Low FPS', '—')))}"
            f" &nbsp; 0.1% Low FPS: {esc(str(screen_results.get('0.1% Low FPS', '—')))}<br>"
        )
        parts.append(
            f"Time: {esc(str(screen_results.get('Time', '—')))} s"
            f" &nbsp; Number of Frames: {esc(str(screen_results.get('Number of Frames', '—')))}<br>"
        )
        for row in screen_results.get("Per-Pass Breakdown") or []:
            if not isinstance(row, dict):
                continue
            status = str(row.get("status", ""))
            parts.append(
                f"{esc(str(row.get('pass', '')))} avg {esc(str(row.get('avgFps', '—')))} FPS"
                f" | low1 {esc(str(row.get('low1Fps', '—')))}"
                f" | frames {esc(str(row.get('frames', '—')))}"
                f" | {self._verdict_span(status)}<br>"
            )
        parts.append("</p>")
        for heading, group_key in (
            ("System specification", "systemSpecification"),
            ("Settings (parity locked)", "settings"),
            ("Frame generation / resolution scaling", ("frameGeneration", "resolutionScaling")),
            ("Ray tracing", "rayTracing"),
        ):
            group_keys = group_key if isinstance(group_key, tuple) else (group_key,)
            entries = []
            for one_key in group_keys:
                group = screen.get(one_key)
                if isinstance(group, dict):
                    entries.extend(group.items())
            if not entries:
                continue
            parts.append(f"<h5>{esc(heading)}</h5><p>")
            for key, value in entries:
                parts.append(f"{esc(str(key))}: {esc(_as_text(value))}<br>")
            parts.append("</p>")
        strip = screen.get("integrityGateStrip") or {}
        if isinstance(strip, dict) and strip:
            badges = []
            for key in ("G1", "G2", "G3", "G4", "Item 5", "consoleValuesHeld"):
                badges.append(f"{key}={self._verdict_span(str(strip.get(key, '—')))}")
            muted = self._colors["muted"]
            parts.append("<h5>Integrity gate strip</h5><p>")
            parts.append(" &nbsp; ".join(badges) + "<br>")
            parts.append(
                f'<span style="color:{muted}">'
                f"fairbench_director.dll SHA-256: {esc(str(strip.get('fairbench_director.dll SHA-256', '—')))}<br>"
                f"Active Timeline SHA-256: {esc(str(strip.get('Active Timeline SHA-256', '—')))}<br>"
                f"Director Mode: {esc(str(strip.get('directorMode', '—')))}"
                f" &nbsp; Active Timeline: {esc(str(strip.get('Active Timeline JSON', '—')))}"
                "</span></p>"
            )
        return "".join(parts)
