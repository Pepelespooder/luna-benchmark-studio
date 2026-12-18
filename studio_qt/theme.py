"""Qt theme resolution for Benchmark Studio (Qt-free data layer).

Built-in palettes/layouts are copied exactly from ``benchdesk.THEMES``
(the Tk ``Palette``/``Layout`` dataclass values); importing this module
never imports Tk or PySide6 (``render_background`` imports PySide6
lazily, inside the function), so it stays importable headless.
Custom themes follow the ``bench_theme`` file schema: a partial
palette/layout merged over an ``extends`` base, with unknown slugs
falling back to Lunar Dark (mirroring ``benchdesk.discover_custom_themes``
in simplified single-chain form).
"""
import copy
import math
from pathlib import Path

import bench_theme

DEFAULT_THEME = "Lunar Dark"
BUILTIN_NAMES = ["Lunar Dark", "Vice City Nights", "Lunar Studio", "Crimson Macabre"]
CUSTOM_PREFIX = bench_theme.CUSTOM_PREFIX
MAX_EXTENDS_DEPTH = 10


def _builtin_tokens():
    """Default font/button/background token dicts (all built-ins share)."""
    defaults = bench_theme.lunar_dark_defaults()
    keys = ("fonts", "buttons", "background", "borders", "scrollbars", "logo")
    tokens = {key: copy.deepcopy(defaults[key]) for key in keys}
    tokens["background_layers"] = copy.deepcopy(defaults.get("layers", []))
    return tokens


# Palette/Layout values copied exactly from benchdesk.THEMES (lines
# ~102-150). Hex case is preserved verbatim from the Tk definitions.
BUILTINS = {
    "Lunar Dark": {
        "palette": {
            "bg": "#101820", "side": "#141e28", "panel": "#1a2632", "line": "#334455",
            "text": "#edf3f8", "muted": "#acbed0", "accent": "#83d6f4", "field": "#111c26",
            "alt": "#192733", "select": "#244153", "button": "#263847", "danger": "#ffc2b9",
            "chart": ("#83d6f4", "#a9a0ff", "#6fdfb3", "#ffc585", "#fd8fb2"),
            "action_text": "#10212a", "action_hover": "#abe9fa", "action_solid": "#83d6f4",
            "action_pressed": "#abe9fa", "disabled": "#658095",
            "success": "#83dbc5", "warning": "#e6ba87",
        },
        "layout": {
            "sidebar_width": 194, "sidebar_padding": 15, "logo_size": 140,
            "hero_height": 144, "font_delta": 0, "card_padding": (15, 11),
            "row_height": 33, "field_gap": 3, "home_layout": "split",
        },
        "tokens": _builtin_tokens(),
    },
    "Vice City Nights": {
        "palette": {
            "bg": "#150A2E", "side": "#100820", "panel": "#221142", "line": "#664D91",
            "text": "#FFF3E0", "muted": "#C9B8E8", "accent": "#35E0FF", "field": "#150A2E",
            "alt": "#1B1035", "select": "#442D69", "button": "#301B50", "danger": "#FFACC5",
            "chart": ("#35E0FF", "#FF3E9A", "#FF8A3D", "#C9B8E8", "#FFD166"),
            "action_text": "#150A2E", "action_hover": "#9AEEFF", "action_solid": "#FF3E9A",
            "action_pressed": "#FF8A3D", "disabled": "#A391BE",
            "success": "#8CE6C2", "warning": "#FFD166",
        },
        "layout": {
            "sidebar_width": 272, "sidebar_padding": 22, "logo_size": 176,
            "hero_height": 188, "font_delta": 2, "card_padding": (22, 16),
            "row_height": 39, "field_gap": 5, "home_layout": "stacked",
        },
        "tokens": _builtin_tokens(),
    },
    "Lunar Studio": {
        "palette": {
            "bg": "#070512", "side": "#100C24", "panel": "#14102E", "line": "#65588A",
            "text": "#EDEAFF", "muted": "#C9D6E8", "accent": "#7DD3FC", "field": "#0D0A20",
            "alt": "#191531", "select": "#382D67", "button": "#252049", "danger": "#FFB2CA",
            "chart": ("#7DD3FC", "#A99AFF", "#2DD4BF", "#FFC88D", "#F5A9DD"),
            "action_text": "#070512", "action_hover": "#B6A9FF", "action_solid": "#8B7CF6",
            "action_pressed": "#A99AFF", "disabled": "#9187AB",
            "success": "#2DD4BF", "warning": "#FFD28F",
        },
        "layout": {
            "sidebar_width": 272, "sidebar_padding": 22, "logo_size": 176,
            "hero_height": 188, "font_delta": 2, "card_padding": (22, 16),
            "row_height": 39, "field_gap": 5, "home_layout": "stacked",
        },
        "tokens": _builtin_tokens(),
    },
    "Crimson Macabre": {
        "palette": {
            "bg": "#151311", "side": "#1B1815", "panel": "#241F1B", "line": "#584735",
            "text": "#F5E8D2", "muted": "#C9BBA7", "accent": "#D8B784", "field": "#1A1614",
            "alt": "#211B18", "select": "#482823", "button": "#312722", "danger": "#FFB3A8",
            "chart": ("#E08675", "#D8B784", "#ACC4AA", "#ADBBD6", "#DCB0BD"),
            "action_text": "#FFF2DF", "action_hover": "#A2493D", "action_solid": "#86372E",
            "action_pressed": "#6F2A23", "disabled": "#A09282", "success": "#BCCBB0",
            "warning": "#EAC18A",
        },
        "layout": {
            "sidebar_width": 230, "sidebar_padding": 18, "logo_size": 151,
            "hero_height": 220, "font_delta": 0, "card_padding": (22, 15),
            "row_height": 35, "field_gap": 4, "home_layout": "split",
        },
        "tokens": _builtin_tokens(),
    },
}


# Built-in artwork layers (Tk grades ``assets/lunar-orbit.png`` for
# these two built-ins at runtime; NebulaSurfaces/ThemeOverlay are the
# Tk counterparts). Only direct built-in resolves get them (see
# ``_builtin_result``); custom themes extending a built-in keep the
# schema-layer inheritance, exactly as before.
BUILTIN_BACKGROUND_IMAGE = "lunar-orbit.png"
BUILTIN_BACKGROUND_OPACITY = {"Lunar Studio": 0.35, "Vice City Nights": 0.5}


def _background_layer_dict(image=None, opacity=1.0, gradient=None,
                           mode="stretch", anchor="center", x=0, y=0):
    """One background layer as a plain dict (``bench_theme`` shape)."""
    return {
        "image": image, "x": x, "y": y, "anchor": anchor, "mode": mode,
        "opacity": opacity, "blur": 0.0, "brightness": 1.0, "contrast": 1.0,
        "saturation": 1.0, "scale": 100, "flip": "none", "rotation": 0,
        "gradient": gradient,
    }


def builtin_background_assets(name):
    """Background layers for a built-in name ([] for the other built-ins).

    Lunar Studio and Vice City Nights get one ``cover`` layer pointing
    at the shipped ``assets/lunar-orbit.png`` (absolute path under
    ``bench_core.APP``, so ``bench_theme.resolve_background_image``
    returns it verbatim instead of looking under the themes folder),
    dimmed to 0.35 / 0.5 opacity so QT text stays readable over it.
    """
    opacity = BUILTIN_BACKGROUND_OPACITY.get(name) if isinstance(name, str) else None
    if opacity is None:
        return []
    try:
        import bench_core as core

        root = core.APP
    except Exception:  # pragma: no cover - core always sits beside us
        root = Path(__file__).resolve().parent.parent
    image = str(Path(root) / "assets" / BUILTIN_BACKGROUND_IMAGE)
    return [_background_layer_dict(image=image, opacity=opacity, mode="cover")]


def _data_root(data_dir):
    if data_dir is not None:
        return Path(data_dir)
    import bench_core as core

    return core.DATA


def _builtin_defaults(name=DEFAULT_THEME):
    """bench_theme validation defaults for one built-in (JSON-shaped)."""
    defaults = bench_theme.lunar_dark_defaults()
    entry = BUILTINS[name] if isinstance(name, str) and name in BUILTINS else BUILTINS[DEFAULT_THEME]
    defaults["palette"] = {**entry["palette"], "chart": list(entry["palette"]["chart"])}
    defaults["layout"] = {**entry["layout"], "card_padding": list(entry["layout"]["card_padding"])}
    return defaults


def _spec_defaults(spec):
    """Token dicts of a validated custom spec, for use as an extends base."""
    data = bench_theme.spec_to_data(spec)
    keys = ("palette", "layout", "fonts", "buttons", "background",
            "background_layers", "borders", "scrollbars", "logo")
    return {key: data[key] for key in keys}


def _spec_tokens(spec):
    data = bench_theme.spec_to_data(spec)
    tokens = {key: data[key] for key in ("fonts", "buttons", "background", "borders",
                                         "scrollbars", "logo")}
    tokens["background_layers"] = data.get("background_layers", [])
    return tokens


def _builtin_result(name):
    entry = BUILTINS[name]
    palette = {**entry["palette"], "chart": list(entry["palette"]["chart"])}
    layout = {**entry["layout"], "card_padding": list(entry["layout"]["card_padding"])}
    tokens = copy.deepcopy(entry["tokens"])
    assets = builtin_background_assets(name)
    if assets:
        tokens["background_layers"] = copy.deepcopy(assets)
        tokens["background"] = copy.deepcopy(assets[0])
    return {
        "display_name": name,
        "palette": palette,
        "layout": layout,
        "tokens": tokens,
    }


def custom_theme_names(data_dir=None):
    """Valid custom themes under <data_dir>/themes as (slug, display_name)."""
    root = _data_root(data_dir)
    found = bench_theme.list_custom_themes(
        root, defaults=_builtin_defaults(DEFAULT_THEME), builtin_names=BUILTIN_NAMES)
    return [(slug, name) for slug, name, _path in found]


def picker_entries(data_dir=None):
    """(display_name, stored_value) pairs for the theme picker, in order."""
    entries = [(name, name) for name in BUILTIN_NAMES]
    entries += [(display, CUSTOM_PREFIX + slug) for slug, display in custom_theme_names(data_dir)]
    return entries


def _raw_customs(root):
    """slug -> raw theme JSON, first valid file per slug/name (discovery order)."""
    raws = {}
    seen_names = {}
    builtin_folded = {name.casefold() for name in BUILTIN_NAMES}
    for path in bench_theme.list_theme_files(root):
        try:
            data = bench_theme.read_theme_data(path)
            probe = bench_theme.validate_theme_data(data, _builtin_defaults(DEFAULT_THEME))
        except (OSError, ValueError, RecursionError):
            continue
        if probe.slug in raws or probe.name.casefold() in builtin_folded:
            continue
        if probe.name.casefold() in seen_names:
            continue
        raws[probe.slug] = data
        seen_names[probe.name.casefold()] = probe.slug
    return raws


def _extends_base(extends, raws):
    """(base_defaults, parent_slug-or-None) for one raw `extends` value."""
    if not extends or not isinstance(extends, str):
        return _builtin_defaults(DEFAULT_THEME), None
    if extends in BUILTINS:
        return _builtin_defaults(extends), None
    if extends.startswith(CUSTOM_PREFIX):
        parent = extends[len(CUSTOM_PREFIX):]
    else:
        parent = extends
    if parent in raws:
        return None, parent
    return _builtin_defaults(DEFAULT_THEME), None


def _resolve_custom(slug, root):
    """Resolved dict for one custom slug, or the Lunar Dark fallback."""
    raws = _raw_customs(root)
    if slug not in raws:
        return _builtin_result(DEFAULT_THEME)
    chain = []
    seen = set()
    current = slug
    base = None
    while True:
        if current in seen or len(chain) > MAX_EXTENDS_DEPTH:
            return _builtin_result(DEFAULT_THEME)
        seen.add(current)
        chain.append(current)
        raw = raws.get(current)
        if raw is None:
            base = _builtin_defaults(DEFAULT_THEME)
            break
        base, parent = _extends_base(raw.get("extends"), raws)
        if parent is None:
            break
        current = parent
    try:
        spec = None
        for member in reversed(chain):
            spec, _warnings = bench_theme.validate_theme_data_with_warnings(raws[member], base)
            base = _spec_defaults(spec)
    except (OSError, ValueError, RecursionError):
        return _builtin_result(DEFAULT_THEME)
    return {
        "display_name": spec.name,
        "palette": dict(spec.palette),
        "layout": dict(spec.layout),
        "tokens": _spec_tokens(spec),
    }


def resolve_theme(name, data_dir=None):
    """Theme dict for a stored value, display name, or slug.

    Accepts a built-in name, ``custom:<slug>``, a custom display name,
    or a bare custom slug. Unknown or invalid values fall back to
    Lunar Dark. Palette ``chart`` and layout ``card_padding`` are
    lists in the result (JSON-shaped, as in ``bench_theme``).
    """
    root = _data_root(data_dir)
    if isinstance(name, str) and name in BUILTINS:
        return _builtin_result(name)
    if isinstance(name, str) and name.startswith(CUSTOM_PREFIX):
        return _resolve_custom(name[len(CUSTOM_PREFIX):], root)
    if isinstance(name, str):
        for slug, display in custom_theme_names(root):
            if display == name or slug == name:
                return _resolve_custom(slug, root)
    return _builtin_result(DEFAULT_THEME)


def normalize_theme_value(value, data_dir=None):
    """Stored theme value for any accepted input (fallback: Lunar Dark)."""
    if isinstance(value, str) and value in BUILTINS:
        return value
    if isinstance(value, str) and value.startswith(CUSTOM_PREFIX):
        slug = value[len(CUSTOM_PREFIX):]
        if slug in {item for item, _display in custom_theme_names(data_dir)}:
            return value
        return DEFAULT_THEME
    if isinstance(value, str):
        for slug, display in custom_theme_names(data_dir):
            if display == value or slug == value:
                return CUSTOM_PREFIX + slug
    return DEFAULT_THEME


def stylesheet(palette, layout):
    """QSS for the whole studio from one resolved palette/layout dict."""
    p = palette or {}
    lay = layout or {}
    row = int(lay.get("row_height", 33) or 33)
    base_size = max(8, 10 + int(lay.get("font_delta", 0) or 0))
    gap = int(lay.get("field_gap", 3) or 3)
    pad_y = max(2, gap + 3)
    return f"""
QWidget {{ color: {p['text']}; font-size: {base_size}pt; background: transparent; }}
QMainWindow, QWidget#CentralHost {{ background-color: {p['bg']}; }}
QGroupBox, QFrame {{ background-color: {p['panel']}; }}
QScrollArea {{ background: transparent; border: none; }}
QCheckBox {{ background: transparent; }}
QFrame#StatusPanel {{ background-color: {p['panel']}; border: 1px solid {p['line']}; border-radius: 6px; }}
QFrame#PageHeader {{ background-color: {p['panel']}; border: 1px solid {p['line']}; border-radius: 6px; }}
QFrame#Card {{ background-color: {p['panel']}; border: 1px solid {p['line']}; border-radius: 6px; }}
QFrame#heroBanner {{ border: 1px solid {p['line']}; border-radius: 6px; }}
#ThemeBackground {{ background: transparent; }}
#Sidebar {{ background-color: {p['side']}; border-right: 1px solid {p['line']}; }}
#Sidebar QLabel {{ background-color: {p['side']}; }}
#AppTitle {{ font-size: {base_size + 4}pt; font-weight: bold; color: {p['text']}; }}
QLabel {{ color: {p['text']}; background: transparent; }}
QLabel#Heading {{ font-size: {base_size + 8}pt; font-weight: bold; color: {p['text']}; }}
QLabel#CardTitle {{ font-size: {base_size + 2}pt; font-weight: bold; color: {p['text']}; }}
QLabel#PageTitle {{ font-size: {base_size + 3}pt; font-weight: bold; color: {p['text']}; }}
QLabel#Muted {{ color: {p['muted']}; }}
QPushButton {{ background-color: {p['button']}; color: {p['text']}; border: 1px solid {p['line']};
  border-radius: 6px; padding: {pad_y}px 12px; }}
QPushButton:hover {{ background-color: {p['select']}; border-color: {p['accent']}; }}
QPushButton:pressed {{ background-color: {p['select']}; color: {p['accent']}; }}
QPushButton:disabled {{ background-color: {p['alt']}; color: {p['disabled']}; border-color: {p['line']}; }}
QPushButton#NavButton {{ text-align: left; padding: {pad_y + 1}px 12px; }}
QPushButton#NavButton:checked {{ background-color: {p['select']}; color: {p['text']};
  border: 1px solid {p['accent']}; border-left: 3px solid {p['accent']}; font-weight: bold; }}
QPushButton#PrimaryButton {{ background-color: {p['action_solid']}; color: {p['action_text']};
  border-color: {p['action_solid']}; font-weight: bold; }}
QPushButton#PrimaryButton:hover {{ background-color: {p['action_hover']}; }}
QPushButton#PrimaryButton:pressed {{ background-color: {p['action_pressed']}; }}
QPushButton#PrimaryButton:disabled {{ background-color: {p['alt']}; color: {p['disabled']};
  border-color: {p['line']}; }}
QPushButton#DangerButton {{ background-color: {p['button']}; color: {p['danger']};
  border: 1px solid {p['danger']}; }}
QPushButton#DangerButton:hover {{ background-color: {p['select']}; }}
QPushButton#DangerButton:pressed {{ background-color: {p['select']}; color: {p['danger']}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{ background-color: {p['field']}; color: {p['text']};
  border: 1px solid {p['line']}; border-radius: 6px; padding: {pad_y}px 8px;
  selection-background-color: {p['select']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {p['accent']}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QPlainTextEdit:disabled, QTextEdit:disabled {{ color: {p['disabled']}; background-color: {p['alt']}; }}
QComboBox::drop-down {{ width: 22px; border: none; }}
QComboBox::down-arrow {{ width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background-color: {p['panel']}; color: {p['text']};
  border: 1px solid {p['line']}; selection-background-color: {p['select']}; selection-color: {p['text']};
  outline: none; padding: 4px; }}
QTreeWidget, QTableWidget {{ background-color: {p['panel']}; alternate-background-color: {p['alt']};
  color: {p['text']}; border: 1px solid {p['line']}; gridline-color: {p['line']}; }}
QTreeWidget::item, QTableWidget::item {{ min-height: {row}px; height: {row}px; padding: 2px 6px; }}
QTreeWidget::item:selected, QTableWidget::item:selected {{ background-color: {p['select']}; color: {p['text']}; }}
QHeaderView::section {{ background-color: {p['side']}; color: {p['muted']}; border: none;
  border-bottom: 1px solid {p['line']}; padding: 6px 8px; font-weight: bold; }}
QScrollBar:vertical {{ background: {p['bg']}; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: {p['bg']}; height: 12px; margin: 0; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {p['button']};
  border: 1px solid {p['line']}; border-radius: 5px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {p['select']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ height: 0; width: 0; }}
QGroupBox {{ border: 1px solid {p['line']}; border-radius: 8px; margin-top: 10px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {p['muted']}; }}
QFrame#Separator {{ background-color: {p['line']}; max-height: 1px; }}
"""


def _get(obj, key, default=None):
    """Dict-key or attribute lookup, so layers may be dicts or tokens."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _clamp01(value, default=1.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return min(1.0, max(0.0, number))


def _layer_int(layer, key, default=0):
    try:
        return int(_get(layer, key, default))
    except (TypeError, ValueError):
        return default


def _resolved_layers(resolved):
    """Background layer dicts for a resolved theme ([] when none set).

    Prefers ``tokens.background_layers``; falls back to the lone
    ``tokens.background`` when it carries an image or a gradient.
    A resolved dict may also be a bare ``spec_to_data`` mapping (the
    same keys at top level), which is used as its own tokens.
    """
    if not isinstance(resolved, dict):
        return []
    tokens = resolved.get("tokens")
    if not isinstance(tokens, dict):
        tokens = resolved if ("background_layers" in resolved or "background" in resolved) else {}
    layers = tokens.get("background_layers")
    if layers:
        return [layer for layer in layers if layer is not None]
    if layers is not None and "background_layers" in tokens:
        return []
    background = tokens.get("background")
    if background is not None and (_get(background, "image") or _get(background, "gradient")):
        return [background]
    return []


def _size_pair(size):
    """(width, height) from a QSize-like object or a (w, h) pair."""
    width = height = 0
    if size is None:
        return (0, 0)
    raw_w = getattr(size, "width", None)
    raw_h = getattr(size, "height", None)
    if raw_w is not None and raw_h is not None:
        width = raw_w() if callable(raw_w) else raw_w
        height = raw_h() if callable(raw_h) else raw_h
    else:
        try:
            width, height = size[0], size[1]
        except (TypeError, IndexError, KeyError):
            return (0, 0)
    try:
        return (max(0, int(width)), max(0, int(height)))
    except (TypeError, ValueError):
        return (0, 0)


# Cap decoded image work, mirroring MAX_OVERLAY_SIZE in benchdesk.
_MAX_LAYER_PIXELS = 1920 * 1200


def _soften(pixmap, blur):
    """Cheap blur approximation: shrink hard, then smooth-scale back."""
    from PySide6.QtCore import Qt

    factor = max(2, min(16, int(round(float(blur) * 2)) or 2))
    small_w = max(1, pixmap.width() // factor)
    small_h = max(1, pixmap.height() // factor)
    if (small_w, small_h) == (pixmap.width(), pixmap.height()):
        return pixmap
    small = pixmap.scaled(small_w, small_h, Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    return small.scaled(pixmap.width(), pixmap.height(),
                        Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def _prepare_image(pixmap, layer):
    """Rotation, flip and blur for one image layer (Tk order)."""
    from PySide6.QtGui import QTransform

    image = pixmap
    if image.width() * image.height() > _MAX_LAYER_PIXELS:
        from PySide6.QtCore import Qt

        image = image.scaled(1920, 1200, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    rotation = _layer_int(layer, "rotation", 0)
    if rotation in (90, 180, 270):
        image = image.transformed(QTransform().rotate(float(rotation)))
    flip = str(_get(layer, "flip", "none") or "none")
    if flip in ("horizontal", "vertical", "both"):
        scale_x = -1 if flip in ("horizontal", "both") else 1
        scale_y = -1 if flip in ("vertical", "both") else 1
        mirrored = image.toImage().transformed(QTransform().scale(scale_x, scale_y))
        from PySide6.QtGui import QPixmap

        image = QPixmap.fromImage(mirrored)
    blur = _get(layer, "blur", 0) or 0
    try:
        if float(blur) > 0:
            image = _soften(image, blur)
    except (TypeError, ValueError):
        pass
    return image


def _draw_gradient(painter, gradient, opacity, width, height):
    """Fill the rect with a QLinearGradient; True when drawn."""
    from PySide6.QtGui import QColor, QLinearGradient

    colors = [c for c in (_get(gradient, "colors") or ()) if QColor(str(c)).isValid()]
    if len(colors) < 2:
        return False
    try:
        angle = math.radians(float(_get(gradient, "angle", 0) or 0))
    except (TypeError, ValueError):
        angle = 0.0
    dx, dy = math.cos(angle), math.sin(angle)
    cx, cy = width / 2.0, height / 2.0
    half = (width * abs(dx) + height * abs(dy)) / 2.0 or 1.0
    linear = QLinearGradient(cx - dx * half, cy - dy * half,
                             cx + dx * half, cy + dy * half)
    for index, color in enumerate(colors):
        linear.setColorAt(index / (len(colors) - 1), QColor(str(color)))
    previous = painter.opacity()
    painter.setOpacity(_clamp01(opacity))
    painter.fillRect(0, 0, width, height, linear)
    painter.setOpacity(previous)
    return True


def _anchor_origin(anchor, x, y, image_w, image_h):
    """Top-left origin for native placement (anchor = the x/y point)."""
    left, top = int(x), int(y)
    if anchor in ("n", "center", "s"):
        left -= image_w // 2
    elif anchor in ("ne", "e", "se"):
        left -= image_w
    if anchor in ("w", "center", "e"):
        top -= image_h // 2
    elif anchor in ("sw", "s", "se"):
        top -= image_h
    return left, top


def _draw_image(painter, image, layer, width, height):
    """Draw one prepared image layer; True when drawn."""
    from PySide6.QtCore import Qt

    mode = str(_get(layer, "mode", "stretch") or "stretch")
    scale_pct = _layer_int(layer, "scale", 100)
    if mode in ("native", "tile") and scale_pct > 0 and scale_pct != 100:
        image = image.scaled(max(1, round(image.width() * scale_pct / 100)),
                             max(1, round(image.height() * scale_pct / 100)),
                             Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    previous = painter.opacity()
    painter.setOpacity(_clamp01(_get(layer, "opacity", 1.0)))
    try:
        if mode == "stretch":
            painter.drawPixmap(0, 0, width, height, image)
        elif mode == "cover":
            factor = max(width / image.width(), height / image.height())
            scaled_w = max(1, round(image.width() * factor))
            scaled_h = max(1, round(image.height() * factor))
            scaled = image.scaled(scaled_w, scaled_h,
                                  Qt.AspectRatioMode.IgnoreAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap((width - scaled_w) // 2, (height - scaled_h) // 2, scaled)
        elif mode == "tile":
            tile_w, tile_h = max(1, image.width()), max(1, image.height())
            offset_x = _layer_int(layer, "x", 0) % tile_w
            offset_y = _layer_int(layer, "y", 0) % tile_h
            top = offset_y - tile_h
            while top < height:
                left = offset_x - tile_w
                while left < width:
                    painter.drawPixmap(left, top, image)
                    left += tile_w
                top += tile_h
        else:  # native (and unknown modes): 1:1 at the anchored x/y
            left, top = _anchor_origin(str(_get(layer, "anchor", "center") or "center"),
                                       _layer_int(layer, "x", 0), _layer_int(layer, "y", 0),
                                       image.width(), image.height())
            painter.drawPixmap(left, top, image)
    finally:
        painter.setOpacity(previous)
    return True


def render_background(resolved, size, data_dir=None):
    """Composite a resolved theme's background layers onto a QPixmap.

    Returns a transparent ``size``-exact QPixmap with every layer
    drawn bottom-first, or None when the theme sets no layer, the
    size is empty, or every layer failed (e.g. an unreadable image);
    failures skip silently, mirroring the Tk ThemeOverlay. Image
    paths resolve through ``bench_theme.resolve_background_image``
    (relative to ``<data_dir>/themes``, absolute paths verbatim, so
    built-in asset layers work). PySide6 is imported here, lazily,
    so importing this module stays Qt-free.

    Simplified vs Tk (``benchdesk._render_layer_onto``): ``stretch``
    and ``cover`` always fill the whole window (cover is centered
    then cropped; x/y/anchor apply only to ``native`` — anchored at
    x/y — and as the tile phase offset); ``brightness`` /
    ``contrast`` / ``saturation`` are omitted; ``blur`` is a
    downscale/upscale smoothing approximation, not a Gaussian blur.
    """
    layers = _resolved_layers(resolved)
    if not layers:
        return None
    width, height = _size_pair(size)
    if width <= 0 or height <= 0:
        return None
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainter, QPixmap

    try:
        root = _data_root(data_dir)
    except Exception:
        root = Path(".")
    canvas = QPixmap(width, height)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    drawn = False
    try:
        for layer in layers:
            try:
                gradient = _get(layer, "gradient")
                if gradient is not None:
                    drawn = _draw_gradient(painter, gradient,
                                           _get(layer, "opacity", 1.0),
                                           width, height) or drawn
                    continue
                path = bench_theme.resolve_background_image(_get(layer, "image"), root)
                if path is None:
                    continue
                pixmap = QPixmap(str(path))
                if pixmap.isNull():
                    continue
                drawn = _draw_image(painter, _prepare_image(pixmap, layer),
                                    layer, width, height) or drawn
            except Exception:  # a broken layer must never break the window
                continue
    finally:
        painter.end()
    return canvas if drawn else None


def apply_to_app(app, name=None, data_dir=None):
    """Apply one theme to a QApplication; return the resolved theme dict."""
    resolved = resolve_theme(name, data_dir)
    app.setStyleSheet(stylesheet(resolved["palette"], resolved["layout"]))
    return resolved
