"""Tests for studio_qt.pages_results.ResultsPage (Qt bitelets W3 + P3).

Constructs the page with a stub window exposing exactly the shell
contract (``.state``, ``.project``, ``.save()``, ``.show_page(name)``,
``.set_status(text)``) plus a synthetic activity project whose run
folder is gathered by the real ``bench_core.results`` while
``bench_core.result_records`` and ``bench_core.read_fairbench_gates``
are monkeypatched to fixture data (REJECT overall gate + kit warning).

Skips cleanly when PySide6 is not installed. Run offscreen, e.g.:
``QT_QPA_PLATFORM=offscreen python -m unittest tests.test_qt_results``.
"""

import copy
import csv
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from PySide6.QtWidgets import QApplication

    from studio_qt import pages_results as results_module
    from studio_qt.pages_results import FpsChart, ResultsPage

    HAS_QT = True
except ImportError:
    HAS_QT = False
    QApplication = None
    ResultsPage = None
    FpsChart = None
    results_module = None

import bench_core as core

KIT_WARNING = (
    "FairBench results screen schema 'bogus_v0' does not match expected "
    "'fairbench_results_screen_v1'."
)


def fixture_records(file_names, read, group, run):
    """Fake core.result_records: keys mirror the real function's output."""
    base = [
        {
            "label": "2026-run-a / openworld",
            "scope": "Current",
            "pass": "openworld",
            "capture": 58.5,
            "game": 60.0,
            "p99": 22.4,
            "ram": 5120.0,
            "game_trace": [],
            "ram_trace": [],
            "status": "Recorded",
        },
        {
            "label": "2026-run-b / prologue",
            "scope": "Current",
            "pass": "prologue",
            "capture": None,
            "game": 45.25,
            "p99": 31.0,
            "ram": 4096.5,
            "game_trace": [],
            "ram_trace": [],
            "status": "Recorded",
            "watched_pid": 4242,
            "watched_proc": "game.exe",
            "last_title": "City",
        },
    ]
    return copy.deepcopy(base)


def fixture_gates(source=None):
    """Fake core.read_fairbench_gates: shape mirrors the real return."""
    fair = {
        "consoleValuesHeld": True,
        "ranOnOwnSettings": False,
        "restored": True,
        "findings": ["Frame generation toggled mid-run"],
    }
    screen = {
        "schema": "bogus_v0",
        "runId": "run-1",
        "results": {
            "Average FPS": 61.5,
            "Min FPS": 40,
            "Max FPS": 90,
            "1% Low FPS": 48.2,
            "Time": 120,
            "Number of Frames": 7380,
        },
        "integrityGateStrip": {
            "G1": "PASS",
            "G2": "FAIL",
            "G3": "HOLD",
            "G4": "PASS",
            "Item 5": "PASS",
            "consoleValuesHeld": "true",
        },
    }
    return {
        "gate_overall": "REJECT",
        "run_status": "",
        "gates": {"G1": "PASS", "G2": "FAIL", "G3": "HOLD", "G4": "PASS", "Item5": "PASS"},
        "console_values_held": True,
        "gate_receipt": {"overall": "REJECT"},
        "fair": fair,
        "fair_merged": dict(fair),
        "results_screen": screen,
        "manifest": {"runId": "run-1"},
        "run_summary": {"overallStatus": "REJECT"},
        "kit_version": "bogus_v0",
        "schema": "bogus_v0",
        "kit_warning": KIT_WARNING,
    }


class StubWindow:
    """Exactly the shell contract ResultsPage may rely on, plus call logs."""

    def __init__(self, project):
        self.state = {"projects": [project] if project else [], "active": 0}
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


class RaisingProjectWindow:
    """Stub whose .project property raises, like benchdesk with no projects."""

    def __init__(self):
        self.state = {"projects": [], "active": 0}
        self.statuses = []

    @property
    def project(self):
        raise KeyError("active")

    def save(self):
        pass

    def show_page(self, name):
        pass

    def set_status(self, text):
        self.statuses.append(text)


def combo_texts(combo):
    return [combo.itemText(index) for index in range(combo.count())]


@unittest.skipUnless(HAS_QT, "PySide6 not installed; Qt results tests skipped")
class ResultsPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAS_QT:
            raise unittest.SkipTest("PySide6 not installed")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name) / "kit"
        run_dir = root / "results" / "run1"
        run_dir.mkdir(parents=True)
        (run_dir / "openworld.json").write_text("{}", encoding="utf-8")
        (run_dir / "prologue.json").write_text("{}", encoding="utf-8")
        self.project = {
            "root": str(root),
            "mode": "activity",
            "build_dir": "",
            "imports": [],
        }
        patchers = [
            mock.patch.object(core, "result_records", fixture_records),
            mock.patch.object(core, "read_fairbench_gates", fixture_gates),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def make_page(self, window):
        page = ResultsPage(window)
        self.addCleanup(page.close)
        return page

    def test_table_and_filters_populated(self):
        page = self.make_page(StubWindow(self.project))
        self.assertEqual(page.table.rowCount(), 2)
        self.assertEqual(page.table.horizontalHeaderItem(0).text(), "Build")
        self.assertEqual(page.table.horizontalHeaderItem(5).text(), "Status")
        self.assertEqual(combo_texts(page.scope_combo), ["All", "Current"])
        self.assertEqual(combo_texts(page.pass_combo), ["All", "openworld", "prologue"])
        self.assertEqual(combo_texts(page.status_combo), ["All", "Recorded"])
        self.assertEqual(page.table.item(1, 0).text(), "2026-run-b")
        self.assertEqual(page.table.item(1, 1).text(), "prologue")

    def test_details_show_reject_and_kit_warning(self):
        page = self.make_page(StubWindow(self.project))
        page.table.selectRow(1)
        self.app.processEvents()
        text = page.details.toPlainText()
        self.assertIn("REJECT", text)
        self.assertIn(KIT_WARNING, text)
        self.assertIn("FAIL", text)
        self.assertIn("HOLD", text)
        self.assertIn("PASS", text)
        self.assertIn("consoleValuesHeld", text)
        self.assertIn("restored", text)
        self.assertIn("ranOnOwnSettings", text)
        self.assertIn("Frame generation toggled mid-run", text)
        self.assertIn("2026-run-b / prologue", text)

    def test_details_default_shows_latest_record(self):
        page = self.make_page(StubWindow(self.project))
        self.assertEqual(page.table.currentRow(), -1)
        text = page.details.toPlainText()
        self.assertIn("2026-run-b / prologue", text)

    def test_pass_filter_limits_rows(self):
        page = self.make_page(StubWindow(self.project))
        page.pass_combo.setCurrentText("prologue")
        self.app.processEvents()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 1).text(), "prologue")
        page.pass_combo.setCurrentText("All")
        self.app.processEvents()
        self.assertEqual(page.table.rowCount(), 2)

    def test_refresh_button_and_status(self):
        stub = StubWindow(self.project)
        page = self.make_page(stub)
        page.refresh_button.click()
        self.app.processEvents()
        self.assertEqual(page.table.rowCount(), 2)
        self.assertTrue(stub.statuses)
        self.assertIn("2 of 2", stub.statuses[-1])

    def test_empty_project_is_friendly(self):
        for project in ({}, None):
            with self.subTest(project=project):
                page = self.make_page(StubWindow(project))
                self.assertEqual(page.table.rowCount(), 0)
                self.assertFalse(page.empty_label.isHidden())
                self.assertIn("No benchmark results yet", page.empty_label.text())
                self.assertIn("No benchmark results yet", page.details.toPlainText())

    def test_raising_project_property_is_friendly(self):
        page = self.make_page(RaisingProjectWindow())
        self.assertEqual(page.table.rowCount(), 0)
        self.assertFalse(page.empty_label.isHidden())

    # -- P3 parity: header, gates strip, screen panel -------------------------
    def test_header_project_label(self):
        self.project["name"] = "Alpha Kit"
        page = self.make_page(StubWindow(self.project))
        self.assertEqual(page.project_label.text(), "Alpha Kit")

    def test_gates_strip_values_and_reject_color(self):
        page = self.make_page(StubWindow(self.project))
        overall = page.gate_labels["gate_overall"]
        self.assertEqual(overall.text(), "REJECT")
        self.assertEqual(overall.property("verdict"), "REJECT")
        self.assertEqual(overall.property("gateRole"), "reject")
        self.assertIn("#c62828", overall.styleSheet().lower())
        self.assertEqual(page.gate_labels["G1"].text(), "PASS")
        self.assertEqual(page.gate_labels["G1"].property("gateRole"), "pass")
        self.assertEqual(page.gate_labels["G2"].text(), "FAIL")
        self.assertEqual(page.gate_labels["G2"].property("gateRole"), "fail")
        self.assertEqual(page.gate_labels["G3"].text(), "HOLD")
        self.assertEqual(page.gate_labels["G3"].property("gateRole"), "hold")
        self.assertEqual(page.gate_labels["G4"].text(), "PASS")
        self.assertEqual(page.gate_labels["Item5"].text(), "PASS")
        self.assertEqual(page.gate_labels["consoleValuesHeld"].text(), "true")

    def test_gates_strip_follows_selection(self):
        page = self.make_page(StubWindow(self.project))
        page.records[0]["gate_overall"] = "PASS"
        page.records[0]["gates"]["G1"] = "FAIL"
        page.table.selectRow(0)
        self.app.processEvents()
        overall = page.gate_labels["gate_overall"]
        self.assertEqual(overall.text(), "PASS")
        self.assertEqual(overall.property("gateRole"), "pass")
        self.assertEqual(page.gate_labels["G1"].text(), "FAIL")

    def test_gates_strip_missing_values_are_dashes(self):
        page = self.make_page(StubWindow({}))
        for label in page.gate_labels.values():
            self.assertEqual(label.text(), "—")

    def test_screen_panel_text_and_style(self):
        page = self.make_page(StubWindow(self.project))
        self.assertEqual(page.screen_heading.text(), "FAIRBENCH // CYBERPUNK RESULTS SCREEN")
        text = page.results_screen.toPlainText()
        self.assertIn("RUN run-1", text)
        self.assertIn("Average FPS: 61.5", text)
        self.assertIn("// RESULTS", text)
        self.assertIn("G1=PASS", text)
        sheet = page.results_screen.styleSheet().lower()
        self.assertIn("#05060f", sheet)
        self.assertIn("#19d3da", sheet)
        self.assertTrue(page.results_screen.isReadOnly())

    def test_screen_panel_no_screen_sentence(self):
        page = self.make_page(StubWindow(self.project))
        page.records = [{
            "label": "x / prologue", "scope": "Current", "pass": "prologue",
            "status": "Recorded", "capture": 1.0, "game": 2.0,
        }]
        page._apply_filters()
        self.assertIn(
            "No FairBench results screen in this result.",
            page.results_screen.toPlainText(),
        )

    # -- P3 parity: metric combo, chart, empty state ---------------------------
    def test_metric_combo_options_and_chart_values(self):
        page = self.make_page(StubWindow(self.project))
        self.assertEqual(
            combo_texts(page.metric_combo),
            [*core.METRICS, "Game FPS over time", "Process memory over time"],
        )
        self.assertEqual(page.metric_combo.currentText(), "Frame capture average FPS")
        self.assertEqual(page.chart.values(), [58.5])
        page.metric_combo.setCurrentText("Game-reported average FPS")
        self.app.processEvents()
        self.assertEqual(page.chart.values(), [60.0, 45.25])

    def test_chart_renders_grab(self):
        page = self.make_page(StubWindow(self.project))
        self.assertIsInstance(page.chart, FpsChart)
        page.resize(900, 700)
        page.show()
        self.app.processEvents()
        self.assertFalse(page.chart.grab().isNull())
        page.chart.set_records([])
        self.app.processEvents()
        self.assertFalse(page.chart.grab().isNull())
        page.chart.set_records(page.records)
        self.app.processEvents()
        self.assertFalse(page.chart.grab().isNull())

    def test_empty_state_art_panel_visible(self):
        page = self.make_page(StubWindow(None))
        self.assertFalse(page.empty_panel.isHidden())
        self.assertTrue(page.chart.isHidden())
        self.assertFalse(page.empty_label.isHidden())
        self.assertEqual(page.empty_label.text(), "No benchmark results yet")
        self.assertEqual(page.empty_subtitle.text(), "Run a benchmark or import a result ZIP.")
        pixmap = page.empty_art_label.pixmap()
        self.assertIsNotNone(pixmap)
        self.assertFalse(pixmap.isNull())
        page_with_rows = self.make_page(StubWindow(self.project))
        self.assertTrue(page_with_rows.empty_panel.isHidden())
        self.assertFalse(page_with_rows.chart.isHidden())

    # -- P3 parity: failed toggle, export CSV, import ZIP -----------------------
    def test_failed_toggle_filters(self):
        stub = StubWindow(self.project)
        page = self.make_page(stub)
        page.records.append({
            "label": "bad-run / prologue", "scope": "Current", "pass": "prologue",
            "capture": 10.0, "game": 11.0, "p99": 90.0, "ram": 100.0,
            "status": "Crashed",
        })
        page._apply_filters()
        self.assertEqual(page.table.rowCount(), 3)
        page.failed_button.click()
        self.app.processEvents()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 5).text(), "Crashed")
        self.assertTrue(page.failed_button.isChecked())
        self.assertIn("Failed runs", stub.statuses[-1])
        page.failed_button.click()
        self.app.processEvents()
        self.assertEqual(page.table.rowCount(), 3)
        self.assertFalse(page.failed_button.isChecked())

    def test_export_csv_writes_visible_rows(self):
        page = self.make_page(StubWindow(self.project))
        out = Path(self._tmp.name) / "benchmark-results.csv"
        with (
            mock.patch.object(
                results_module.QFileDialog, "getSaveFileName",
                return_value=(str(out), "CSV (*.csv)")),
            mock.patch.object(results_module, "QMessageBox"),
        ):
            self.assertTrue(page.export_results())
        with open(out, newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[0], [
            "Run", "Session", "Pass", "Capture average FPS", "Game average FPS",
            "P99 frame time (ms)", "Peak process RAM (MiB)", "Status",
        ])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][0], "2026-run-a / openworld")
        self.assertEqual(rows[1][3], "58.5")

    def test_export_csv_no_records_warns(self):
        page = self.make_page(StubWindow(None))
        with mock.patch.object(results_module, "QMessageBox") as boxes:
            self.assertFalse(page.export_results())
        boxes.warning.assert_called_once()

    def test_import_zip_success_mocked_core(self):
        stub = StubWindow(self.project)
        page = self.make_page(stub)
        zip_path = str(Path(self._tmp.name) / "result.zip")
        imported = [{
            "label": "imported / prologue", "scope": "Imported", "pass": "prologue",
            "capture": 50.0, "game": 51.0, "p99": 20.0, "ram": 100.0,
            "status": "Recorded",
        }]
        with (
            mock.patch.object(
                results_module.QFileDialog, "getOpenFileName",
                return_value=(zip_path, "Benchmark result ZIP (*.zip)")),
            mock.patch.object(core, "zip_results", return_value=imported),
            mock.patch.object(results_module, "QMessageBox") as boxes,
        ):
            self.assertTrue(page.import_result())
        boxes.information.assert_called_once()
        self.assertEqual(self.project.get("imports"), [zip_path])
        self.assertGreaterEqual(stub.saved, 1)
        # Refresh inside import re-read the mocked ZIP: 2 fixture + 1 imported.
        self.assertEqual(page.table.rowCount(), 3)

    def test_import_zip_failure_warns_and_keeps_imports(self):
        page = self.make_page(StubWindow(self.project))
        zip_path = str(Path(self._tmp.name) / "empty.zip")
        with (
            mock.patch.object(
                results_module.QFileDialog, "getOpenFileName",
                return_value=(zip_path, "Benchmark result ZIP (*.zip)")),
            mock.patch.object(core, "zip_results", return_value=[]),
            mock.patch.object(results_module, "QMessageBox") as boxes,
        ):
            self.assertFalse(page.import_result())
        boxes.warning.assert_called_once()
        self.assertEqual(self.project.get("imports", []), [])
        self.assertEqual(page.table.rowCount(), 2)


if __name__ == "__main__":
    unittest.main()
