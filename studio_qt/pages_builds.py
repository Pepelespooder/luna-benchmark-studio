"""Builds page (custom build) for the Qt shell.

Mirrors the non-activity branch of ``benchdesk.builds``:

- Header row: "Builds" title plus the active project name (local
  layout; no dependency on any shared page-header helper).
- "Custom build" card: "Build command" caption and the project's
  custom build command as read-only mono text. The command comes from
  ``benchkit.json`` via ``core.custom_fields`` +
  ``core.platform_option`` exactly as benchdesk renders it
  (``json.dumps(command)``); when no command is configured the card
  shows "Choose a build folder on Home." plus the build destination.
- "Recent build logs for this kit" one-column table, populated from
  ``<kit>/studio-logs/*build*.log`` (benchdesk's listing).
- Buttons: Build project (runs ``core.custom_operation`` for the
  "build" operation in a ``QThread``, mirroring
  ``benchdesk.custom_job("build")``; falls back to a direct subprocess
  of the configured command in the build dir), Open build folder and
  Open job log (``QDesktopServices.openUrl``, guarded), Verify SHA
  (``core.verify_project_shas`` in a ``QThread``, result summary in a
  ``QMessageBox``), Import local .exe / Import local folder
  (``QFileDialog`` -> ``core.register_local_build`` +
  ``core.refresh_local_builds``, benchdesk ``import_local_build``
  parity; ``QMessageBox.critical`` on error).

The run queue UI and runner live on HomePage (``pages_home``); this
page is only the custom-build surface. Contract: ``__init__(window)``
plus ``refresh()`` against a stub window exposing ``state``/
``project``/``save()``/``show_page(name)``/``set_status(text)``; every
action is guarded when there is no active project.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

import bench_core as core
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QDesktopServices

_NO_COMMAND_TEXT = "Choose a build folder on Home."
_NO_PROJECT_TEXT = "Choose a project first."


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


def _mono_font(widget):
    for family in ("monospace", "DejaVu Sans Mono", "Courier New"):
        try:
            font = QFont(family)
            font.setStyleHint(QFont.StyleHint.TypeWriter)
            return font
        except Exception:
            continue
    return widget.font()


def _custom_build_command(project):
    """Configured build command list, mirroring benchdesk.builds().

    Returns ``[]`` when there is no usable benchkit.json build command.
    """
    if not project or not str(project.get("root") or "").strip():
        return []
    try:
        _root, manifest = core.custom_fields(project)
    except Exception:
        return []
    try:
        build = manifest.get("build", {}) if isinstance(manifest, dict) else {}
        if not isinstance(build, dict):
            return []
        command = core.platform_option(
            build, "platform_commands", build.get("command", [])
        )
    except Exception:
        return []
    if isinstance(command, str):
        return [command] if command.strip() else []
    if isinstance(command, (list, tuple)):
        return [str(arg) for arg in command]
    return []


def _run_command_fallback(project, command, log_handle):
    """Direct subprocess fallback: run the command in the build dir."""
    work = Path(str(project.get("build_dir") or "."))
    env = {}
    env_getter = getattr(core, "native_environment", None)
    if callable(env_getter):
        try:
            env = env_getter()
        except Exception:
            env = {}
    completed = subprocess.run(
        [str(arg) for arg in command],
        cwd=str(work),
        env=env or None,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(
            f"{Path(str(command[0])).name} exited with code "
            f"{completed.returncode}. See the job log."
        )


class _BuildWorker(QThread):
    """Run the custom build off the UI thread (benchdesk custom_job)."""

    done = Signal(bool, str, str)

    def __init__(self, project, command, log_path, runner, parent=None):
        super().__init__(parent)
        self._project = project
        self._command = command
        self._log_path = Path(log_path)
        self._runner = runner

    def run(self):
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_path.open("wb", buffering=0) as log:
                operation = getattr(core, "custom_operation", None)
                if callable(operation):
                    operation(
                        dict(self._project), self._runner, "build", log
                    )
                elif self._command:
                    _run_command_fallback(self._project, self._command, log)
                else:
                    raise ValueError("Configure a build command first.")
        except Exception as error:
            self.done.emit(False, str(error), str(self._log_path))
            return
        self.done.emit(True, "Custom build finished", str(self._log_path))


class _ShaWorker(QThread):
    """Run ``core.verify_project_shas`` off the UI thread."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self._project = project

    def run(self):
        try:
            checks = core.verify_project_shas(self._project)
        except Exception as error:
            self.failed.emit(str(error))
            return
        self.done.emit(list(checks or []))


class BuildsPage(QWidget):
    """Custom-build page: build command, recent logs, and build actions."""

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self._window = window
        self._build_worker = None
        self._sha_worker = None
        self._build_log_path = None
        self.last_build_log = None
        self._building = False
        self._verifying = False
        self._build_ui()
        _apply_theme(self)
        self.refresh()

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

    def _kit_dir(self):
        root = str(self._project().get("root") or "").strip()
        return Path(root) if root else None

    def _has_project(self):
        return bool(str(self._project().get("root") or "").strip())

    def _critical(self, title, message):
        QMessageBox.critical(self, title, str(message))

    # -- construction -----------------------------------------------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header_frame = QFrame(self)
        header_frame.setObjectName("PageHeader")
        header = QHBoxLayout(header_frame)
        header.setContentsMargins(12, 8, 12, 8)
        try:
            from studio_qt.widgets import glyph_label

            palette = getattr(self._window, "palette", None)
            accent = str((palette or {}).get("accent") or "#83d6f4") if isinstance(palette, dict) else "#83d6f4"
            header.addWidget(glyph_label("builds", 23, accent, header_frame))
        except Exception:  # noqa: BLE001 - icon is cosmetic only
            pass
        title = QLabel("Builds", header_frame)
        title.setObjectName("PageTitle")
        self.title_label = title
        header.addWidget(title)
        header.addStretch(1)
        self.project_name_label = QLabel("", header_frame)
        self.project_name_label.setObjectName("Muted")
        header.addWidget(self.project_name_label)
        layout.addWidget(header_frame)

        card = QFrame(self)
        card.setObjectName("Card")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        heading = QLabel("Custom build", card)
        heading.setObjectName("CardTitle")
        card_layout.addWidget(heading)

        caption = QLabel("Build command", card)
        caption.setObjectName("Muted")
        card_layout.addWidget(caption)

        self.build_command_edit = QPlainTextEdit(card)
        self.build_command_edit.setObjectName("buildCommand")
        self.build_command_edit.setReadOnly(True)
        self.build_command_edit.setFont(_mono_font(self.build_command_edit))
        self.build_command_edit.setMaximumHeight(72)
        self.build_command_edit.setPlainText(_NO_COMMAND_TEXT)
        card_layout.addWidget(self.build_command_edit)
        self.build_command_label = self.build_command_edit

        self.build_dir_label = QLabel("", card)
        self.build_dir_label.setWordWrap(True)
        card_layout.addWidget(self.build_dir_label)

        self.logs_table = QTableWidget(0, 1, card)
        self.logs_table.setObjectName("recentBuildLogs")
        self.logs_table.setHorizontalHeaderLabels(
            ["Recent build logs for this kit"]
        )
        self.logs_table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.logs_table.verticalHeader().setVisible(False)
        self.logs_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.logs_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.logs_table.setMinimumHeight(170)
        self.logs_table.horizontalHeader().setSectionResizeMode(
            0, self.logs_table.horizontalHeader().ResizeMode.Stretch
        )
        card_layout.addWidget(self.logs_table, 1)
        self.recent_logs_table = self.logs_table
        self.table = self.logs_table
        layout.addWidget(card, 1)
        self.custom_build_card = card

        buttons = QHBoxLayout()
        self.build_project_button = _make_button(
            "Build project", self.build_project, self, primary=True
        )
        self.open_build_folder_button = _make_button(
            "Open build folder", self.open_build_folder, self
        )
        self.open_job_log_button = _make_button(
            "Open job log", self.open_job_log, self
        )
        self.verify_sha_button = _make_button(
            "Verify SHA", self.verify_sha, self
        )
        self.import_exe_button = _make_button(
            "Import local .exe", lambda: self.import_local_build(False), self
        )
        self.import_folder_button = _make_button(
            "Import local folder", lambda: self.import_local_build(True), self
        )
        for button in (
            self.build_project_button,
            self.open_build_folder_button,
            self.open_job_log_button,
            self.verify_sha_button,
            self.import_exe_button,
            self.import_folder_button,
        ):
            buttons.addWidget(button)
        # Compact labels used when the row is too narrow for the full text
        # (studio_qt.widgets.elide_buttons reads shortText).
        for button, short in (
            (self.build_project_button, "Build"),
            (self.open_build_folder_button, "Folder"),
            (self.open_job_log_button, "Log"),
            (self.verify_sha_button, "SHA"),
            (self.import_exe_button, "Import .exe"),
            (self.import_folder_button, "Import folder"),
        ):
            button.setProperty("shortText", short)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._bottom_buttons = [
            self.build_project_button,
            self.open_build_folder_button,
            self.open_job_log_button,
            self.verify_sha_button,
            self.import_exe_button,
            self.import_folder_button,
        ]

        self.open_log_button = self.open_job_log_button
        self.import_local_exe_button = self.import_exe_button
        self.import_local_folder_button = self.import_folder_button

    def resizeEvent(self, event):  # noqa: N802 - Qt override name
        super().resizeEvent(event)
        try:
            from studio_qt.widgets import elide_buttons

            elide_buttons(getattr(self, "_bottom_buttons", []), self.width() - 48)
        except Exception:  # noqa: BLE001 - cosmetic only
            pass

    # -- refresh ----------------------------------------------------------

    def refresh(self):
        """Re-read ``window.project``: header, command, and log list."""
        project = self._project()
        self.project_name_label.setText(str(project.get("name") or ""))

        command = _custom_build_command(project)
        # Tk builds() always renders json.dumps(command), so an empty
        # command is "[]" and the "Choose a build folder" hint belongs
        # only to the build destination line below it.
        self.build_command_edit.setPlainText(json.dumps(command))
        self.build_dir_label.setText(
            str(project.get("build_dir") or "") or _NO_COMMAND_TEXT
        )
        self._refresh_logs()
        self._sync_enabled()

    def _recent_log_paths(self):
        """Recent build-log paths (benchdesk studio-logs listing)."""
        kit = self._kit_dir()
        if kit is None:
            return []
        logs_dir = kit / "studio-logs"
        try:
            return sorted(logs_dir.glob("*build*.log"), reverse=True)
        except OSError:
            return []

    def _refresh_logs(self):
        paths = self._recent_log_paths()
        self.logs_table.setRowCount(len(paths))
        for row, path in enumerate(paths):
            cell = QTableWidgetItem(path.name)
            cell.setData(Qt.ItemDataRole.UserRole, str(path))
            cell.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.logs_table.setItem(row, 0, cell)

    def _sync_enabled(self):
        busy = self._building or self._verifying
        for button in (
            self.build_project_button,
            self.import_exe_button,
            self.import_folder_button,
            self.verify_sha_button,
        ):
            button.setEnabled(not busy)

    def _latest_log(self):
        """Latest job log, mirroring benchdesk.open_log path gathering."""
        project = self._project()
        kit = self._kit_dir()
        paths = []
        if kit is not None:
            try:
                paths.extend((kit / "studio-logs").glob("*.log"))
            except OSError:
                pass
            if str(project.get("mode") or "") == "activity":
                try:
                    paths.extend((kit / "results").glob("*.log"))
                except OSError:
                    pass
                build_dir = str(project.get("build_dir") or "").strip()
                if build_dir:
                    try:
                        paths.extend(
                            path
                            for path in (Path(build_dir) / "logs").glob("*.log*")
                            if path.is_file() and path.stat().st_size
                        )
                    except OSError:
                        pass
        usable = [path for path in paths if path.is_file()]
        if not usable:
            return None
        return max(usable, key=lambda path: path.stat().st_mtime)

    @staticmethod
    def _open_url(path):
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # -- Build project ------------------------------------------------------

    def build_project(self):
        """Run the custom build command (benchdesk custom_job build)."""
        if self._building or self._verifying:
            self._set_status("Wait for the current build to finish.")
            return
        project = self._project()
        if not self._has_project():
            self._critical("Build project", _NO_PROJECT_TEXT)
            return
        command = _custom_build_command(project)
        if not command and not callable(getattr(core, "custom_operation", None)):
            self._critical("Build project", "Configure a build command first.")
            return
        self._save()
        kit = self._kit_dir() or Path(".")
        logs_dir = kit / "studio-logs"
        try:
            logs_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._critical("Build project", str(error))
            return
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
        log_path = logs_dir / f"{stamp}-build.log"
        self._build_log_path = log_path
        runner = None
        bundled = getattr(core, "bundled_runner", None)
        if callable(bundled):
            try:
                state = getattr(self._window, "state", None)
                runner = bundled(state if isinstance(state, dict) else {})
            except Exception:
                runner = None
        worker = _BuildWorker(dict(project), list(command), log_path, runner, self)
        self._build_worker = worker
        self._building = True
        self._sync_enabled()
        self._set_status("Custom build running")
        worker.done.connect(self._on_build_done)
        worker.finished.connect(lambda worker=worker: self._on_worker_finished(worker))
        worker.start()

    def _on_worker_finished(self, worker):
        if self._build_worker is worker:
            self._build_worker = None
        if self._sha_worker is worker:
            self._sha_worker = None
        worker.deleteLater()

    def _on_build_done(self, ok, message, log_path):
        self._building = False
        if log_path:
            self.last_build_log = Path(log_path)
            self._build_log_path = Path(log_path)
        if ok:
            self._set_status(str(message or "Custom build finished"))
        else:
            self._set_status(f"Custom build failed · {message}")
            self._critical("Build project", str(message))
        self.refresh()
        self._sync_enabled()

    # -- Open folder / log ----------------------------------------------------

    def open_build_folder(self):
        project = self._project()
        if not self._has_project():
            self._critical("Open build folder", _NO_PROJECT_TEXT)
            return
        self._save()
        path = Path(str(project.get("build_dir") or ""))
        if not path.is_absolute() or not path.is_dir():
            self._critical(
                "Open build folder",
                "Choose an existing build destination first.",
            )
            return
        try:
            self._open_url(path)
        except Exception as error:
            self._critical("Open build folder", str(error))

    def open_job_log(self):
        if not self._has_project():
            self._critical("Open job log", _NO_PROJECT_TEXT)
            return
        path = self._latest_log()
        if path is None:
            self._set_status("No build or benchmark logs were found.")
            self._critical("Open job log", "No build or benchmark logs were found.")
            return
        try:
            self._open_url(path)
        except Exception as error:
            self._critical("Open job log", str(error))

    open_log = open_job_log

    # -- Verify SHA -----------------------------------------------------------

    def verify_sha(self):
        """Verify project SHA-256 hashes in a worker; summarize result."""
        if self._building or self._verifying:
            self._set_status("Wait for the current build to finish.")
            return
        if not self._has_project():
            self._critical("Verify SHA", _NO_PROJECT_TEXT)
            return
        self._verifying = True
        self._sync_enabled()
        self._set_status("Verifying SHA-256 hashes…")
        worker = _ShaWorker(dict(self._project()), self)
        self._sha_worker = worker
        worker.done.connect(self._on_sha_done)
        worker.failed.connect(self._on_sha_failed)
        worker.finished.connect(lambda worker=worker: self._on_worker_finished(worker))
        worker.start()

    def _on_sha_failed(self, message):
        self._verifying = False
        self._set_status(f"SHA verification failed · {message}")
        self._critical("Verify SHA", str(message))
        self._sync_enabled()

    def _on_sha_done(self, checks):
        self._verifying = False
        records = [c for c in (checks or []) if isinstance(c, dict)]
        issues = [
            c for c in records
            if str(c.get("status") or "") in ("mismatch", "modified", "threat", "error")
        ]
        lines = [
            f"Checked {len(records)} file(s): "
            f"{len(records) - len(issues)} ok, {len(issues)} with issues."
        ]
        for check in issues[:12]:
            lines.append(f"• {check.get('name')}: {check.get('detail')}")
        if len(issues) > 12:
            lines.append(f"…and {len(issues) - 12} more.")
        if not issues:
            lines.append("All SHA-256 checks passed.")
        text = "\n".join(lines)
        self._set_status("SHA verification finished")
        QMessageBox.information(self, "SHA-256 verification", text)
        self._sync_enabled()

    # -- Import local build ---------------------------------------------------

    def import_local_build(self, folder=False):
        """Register a local .exe/folder (benchdesk import_local_build)."""
        if self._building or self._verifying:
            self._set_status("Wait for the current build to finish.")
            return
        if not self._has_project():
            self._critical("Import local build", _NO_PROJECT_TEXT)
            return
        self._save()
        if folder:
            path, _accepted = QFileDialog.getExistingDirectory(
                self, "Import local folder"
            )
        else:
            path, _accepted = QFileDialog.getOpenFileName(
                self,
                "Import local .exe",
                "",
                "Executable (*.exe);;All files (*)",
            )
        path = str(path or "").strip()
        if not path:
            return
        project = self._project()
        try:
            slug = core.register_local_build(project, path)
            refresh = getattr(core, "refresh_local_builds", None)
            if callable(refresh):
                refresh(project)
        except Exception as error:
            self._critical("Import local build", str(error))
            return
        self._save()
        self._set_status(f"Local build registered · {slug}")
        self.refresh()

    def closeEvent(self, event):
        super().closeEvent(event)
