"""Shared Qt widgets for Benchmark Studio pages.

Buttons are styled by object name from ``studio_qt.theme.stylesheet``:
``PrimaryButton`` (solid action colors) and ``DangerButton`` (danger
foreground on the normal button surface). Page code should build its
controls with these helpers so every page follows the active theme.
"""
import bench_core as core
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

# Glyph boxes in assets/luna-asset-sheet.png, copied from bench_art.REGIONS
# so Qt nav buttons and page headers use the same artwork as the Tk studio
# (the sheet glyphs are opaque light marks on a dark background).
GLYPH_REGIONS = {
    "home": (121, 974, 136, 989),
    "builds": (166, 974, 181, 989),
    "results_icon": (190, 974, 205, 989),
    "settings": (143, 974, 158, 989),
}
_SHEET = None


def _sheet_image():
    """The full asset sheet as QImage (None when missing)."""
    global _SHEET
    if _SHEET is None:
        try:
            image = QImage(str(core.APP / "assets" / "luna-asset-sheet.png"))
        except Exception:
            image = QImage()
        _SHEET = image if not image.isNull() else False
    return _SHEET or None


def glyph_pixmap(name, size, color):
    """Tint one sheet glyph to ``color`` (bench_art ``photo(recolor=True)``).

    The sheet marks are bright shapes on a dark square, so the alpha
    comes from the brightest channel exactly like the Tk recolor path;
    a missing sheet or unknown name returns a null pixmap.
    """
    sheet = _sheet_image()
    region = GLYPH_REGIONS.get(str(name))
    if sheet is None or region is None:
        return QPixmap()
    left, top, right, bottom = region
    crop = sheet.copy(left, top, right - left, bottom - top)
    size = max(1, int(size))
    crop = crop.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    tint = QColor(str(color))
    tinted = QImage(crop.size(), QImage.Format.Format_ARGB32)
    tinted.fill(Qt.GlobalColor.transparent)
    for y in range(crop.height()):
        for x in range(crop.width()):
            pixel = QColor(crop.pixel(x, y))
            peak = max(pixel.red(), pixel.green(), pixel.blue())
            alpha = max(0, min(255, (peak - 35) * 255 // 185))
            if not alpha:
                continue
            tinted.setPixelColor(x, y, QColor(tint.red(), tint.green(), tint.blue(), alpha))
    return QPixmap.fromImage(tinted)


def glyph_icon(name, size, color):
    """QIcon for one sheet glyph (empty QIcon when the sheet is missing)."""
    pixmap = glyph_pixmap(name, size, color)
    return QIcon() if pixmap.isNull() else QIcon(pixmap)


def glyph_label(name, size, color, parent=None):
    """QLabel showing one tinted sheet glyph (hidden when unavailable)."""
    label = QLabel(parent)
    pixmap = glyph_pixmap(name, size, color)
    if pixmap.isNull():
        label.hide()
    else:
        label.setPixmap(pixmap)
    return label


def labeled_combo(parent, label, values, on_change=None):
    """Caption label above a combo box; returns the QComboBox.

    The caption+combo container is added to ``parent`` when it is a
    layout, its layout, or (after installing a vertical layout) the
    widget itself. ``on_change``, when given, is connected to
    ``currentTextChanged`` and receives the new text.
    """
    if isinstance(parent, QWidget):
        container = QWidget(parent)
    else:
        container = QWidget()
    box = QVBoxLayout(container)
    box.setContentsMargins(0, 0, 0, 0)
    if label:
        caption = QLabel(str(label), container)
        caption.setObjectName("Muted")
        box.addWidget(caption)
    combo = QComboBox(container)
    combo.setProperty("fieldLabel", str(label or ""))
    combo.addItems([str(value) for value in (values or [])])
    if on_change is not None:
        combo.currentTextChanged.connect(on_change)
    box.addWidget(combo)
    if isinstance(parent, QVBoxLayout) or hasattr(parent, "addWidget"):
        parent.addWidget(container)
    elif isinstance(parent, QWidget):
        if parent.layout() is not None:
            parent.layout().addWidget(container)
        else:
            outer = QVBoxLayout(parent)
            outer.addWidget(container)
    return combo


def _styled_button(text, on_click, object_name, parent=None):
    button = QPushButton(str(text), parent)
    button.setObjectName(object_name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if on_click is not None:
        button.clicked.connect(on_click)
    return button


def primary_button(text, on_click=None, parent=None):
    """Solid action button (theme ``#PrimaryButton`` styling)."""
    return _styled_button(text, on_click, "PrimaryButton", parent)


def danger_button(text, on_click=None, parent=None):
    """Destructive-action button (theme ``#DangerButton`` styling)."""
    return _styled_button(text, on_click, "DangerButton", parent)


def set_combo_value(combo, value):
    """Select ``value`` in ``combo``, adding it first when missing."""
    if combo is None:
        return
    text = "" if value is None else str(value)
    index = combo.findText(text)
    if index >= 0:
        combo.setCurrentIndex(index)
    elif combo.isEditable():
        combo.setCurrentText(text)
    else:
        combo.addItem(text)
        combo.setCurrentIndex(combo.count() - 1)


def combo_value(combo):
    """Current combo text (empty string for a missing combo/box)."""
    return combo.currentText() if combo is not None else ""


def page_header(window, title, icon_name=""):
    """Page header row: optional icon, title, active project name.

    Mirrors the Tk ``page_header`` (benchdesk): a glyph at left, the
    page heading, then the active project kit name right-aligned in
    muted text. ``window`` is the MainWindow; its ``project`` dict
    supplies the name and its ``palette`` dict the glyph colors.
    ``icon_name`` is a sheet glyph (``home``/``builds``/``results_icon``/
    ``settings``); a freedesktop icon name is tried when the sheet has
    no such glyph, and the icon is skipped when nothing resolves, so a
    missing icon theme never breaks a page. The title label uses object
    name ``PageTitle`` and the kit label ``Muted`` so ``studio_qt.theme``
    styles them.
    """
    header = QWidget()
    box = QHBoxLayout(header)
    box.setContentsMargins(0, 0, 0, 0)
    palette = getattr(window, "palette", None)
    palette = palette if isinstance(palette, dict) else {}
    accent = str(palette.get("accent") or "#83d6f4")
    if icon_name:
        pixmap = glyph_pixmap(icon_name, 24, accent)
        if pixmap.isNull():
            try:
                pixmap = QIcon.fromTheme(str(icon_name)).pixmap(24, 24)
            except Exception:  # a broken icon theme must never break a page
                pixmap = QPixmap()
        if not pixmap.isNull():
            icon_label = QLabel(header)
            icon_label.setPixmap(pixmap)
            box.addWidget(icon_label)
    heading = QLabel(str(title), header)
    heading.setObjectName("PageTitle")
    box.addWidget(heading)
    box.addStretch(1)
    project = getattr(window, "project", None) or {}
    name = str(project.get("name") or "") if isinstance(project, dict) else ""
    kit_label = QLabel(name, header)
    kit_label.setObjectName("Muted")
    kit_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    box.addWidget(kit_label)
    return header


def elide_buttons(buttons, available_width):
    """Shrink button labels with elision so a row fits ``available_width``.

    Full texts are remembered in a ``fullText`` property (and as the
    tooltip); labels restore when the row fits again. Called from page
    ``resizeEvent`` handlers for dense button rows (Tk fits these rows
    by default; Qt layouts would otherwise clip buttons mid-glyph).
    """
    buttons = [button for button in (buttons or []) if button is not None]
    if not buttons or available_width <= 0:
        return
    naturals = []
    for button in buttons:
        full = button.property("fullText") or button.text()
        button.setProperty("fullText", full)
        button.setToolTip(full)
        button.setText(full)
        button.setMaximumWidth(16777215)
        text_width = button.fontMetrics().horizontalAdvance(full)
        hint = max(button.sizeHint().width(), text_width + 8)
        naturals.append((hint, max(hint - text_width, 8)))
    total = sum(hint for hint, _pad in naturals) + 6 * (len(buttons) - 1)
    if total <= available_width:
        for button in buttons:
            button.setText(button.property("fullText"))
        return
    scale = available_width / total
    for button, (hint, pad) in zip(buttons, naturals):
        full = button.property("fullText")
        short = button.property("shortText") or ""
        floor = button.fontMetrics().horizontalAdvance(short) + pad if short else 48
        max_width = max(int(hint * scale), min(floor, hint))
        button.setMaximumWidth(max_width)
        target = max_width - pad
        short = button.property("shortText") or ""
        metrics = button.fontMetrics()
        if short and metrics.horizontalAdvance(short) <= target < metrics.horizontalAdvance(full):
            button.setText(short)
        elif target >= 40:
            button.setText(metrics.elidedText(full, Qt.TextElideMode.ElideRight, target))
        elif short:
            button.setText(short)
        else:
            button.setText("...")
