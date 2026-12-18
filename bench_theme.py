"""File-based custom themes for Benchmark Studio (Tk-free schema layer).

A custom theme is one JSON file in ``<data dir>/themes/<slug>.json``.
Missing palette/layout values inherit from the Lunar Dark defaults:
callers pass the built-in defaults in, or this module falls back to its
own Lunar Dark copy (:func:`lunar_dark_defaults`), kept in sync with
``benchdesk.THEMES`` by hand. ``benchdesk`` converts its built-in
``THEMES`` at runtime and passes them in, so the studio stays the
source of truth; the copy here only serves standalone callers/tests.

Schema (version 2; version 1 files stay valid)::

    {
      "version": 2,
      "name": "My Theme",            // display name in the picker
      "slug": "my-theme",            // optional; derived from name
      "description": "Warm dark theme",   // optional metadata
      "author": "Studio user",            // optional metadata
      "extends": "Vice City Nights",      // optional: built-in name or
                                          // custom:<slug> / <slug>
      "palette": {"bg": "#101820", ...},   // partial, hex colors
      "layout": {"sidebar_width": 220, ...},      // partial overrides
      "fonts": {"family": "Georgia", "mono_family": "Consolas",
                "heading_family": null, "size_delta": 1,
                "heading_size_delta": 0},
      "buttons": {"padx": 16, "pady": 9, "relief": "raised",
                  "border_width": 2, "fg": null, "bg": null,
                  "active_fg": null, "active_bg": null,
                  "cursor": "hand2", "font_size_delta": 0,
                  "disabled_fg": null, "highlight_width": null,
                  "primary_bg": null, "primary_fg": null,
                  "danger_bg": null, "danger_fg": null},
      "background": {"image": "wallpaper.png", "x": 0, "y": 0,
                     "anchor": "center", "mode": "cover",
                     "opacity": 0.85, "blur": 0, "brightness": 1.0,
                     "contrast": 1.0, "saturation": 1.0, "scale": 100,
                     "flip": "none", "rotation": 0,
                     "gradient": null},
      "background_layers": [ ...background objects, bottom first... ],
      "borders": {"width": null, "color": null, "relief": null},
      "scrollbars": {"width": null, "arrow_color": null},
      "logo": {"image": null, "opacity": 1.0}
    }

`background.image` is relative to the themes directory, or absolute.
A layer may carry a `gradient` (`{"colors": [...], "angle": degrees}`)
instead of an image, never both. `background_layers` (up to 6) replaces
the single `background` as the full stack; a lone `background`
overrides the first inherited layer. With `extends`, every section
merges over the base theme: absent fields inherit, explicit null
color/image fields reset to the built-in behavior. Button color
fields may be null (keep the built-in button colors).
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 2
SUPPORTED_VERSIONS = (1, 2)
THEMES_DIRNAME = "themes"
CUSTOM_PREFIX = "custom:"
MAX_BACKGROUND_LAYERS = 6

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
SHORT_HEX_RE = re.compile(r"^#[0-9a-fA-F]{3}$")

PALETTE_FIELDS = (
    "bg", "side", "panel", "line", "text", "muted", "accent", "field",
    "alt", "select", "button", "danger", "chart", "action_text",
    "action_hover", "action_solid", "action_pressed", "disabled",
    "success", "warning",
)
LAYOUT_FIELDS = (
    "sidebar_width", "sidebar_padding", "logo_size", "hero_height",
    "font_delta", "card_padding", "row_height", "field_gap", "home_layout",
)
# Integer layout fields and their accepted ranges.
LAYOUT_RANGES = {
    "sidebar_width": (120, 400),
    "sidebar_padding": (0, 40),
    "logo_size": (32, 320),
    "hero_height": (60, 400),
    "font_delta": (-4, 6),
    "row_height": (20, 60),
    "field_gap": (0, 16),
}
HOME_LAYOUTS = ("split", "stacked")
RELIEFS = ("flat", "raised", "sunken", "groove", "ridge", "solid")
ANCHORS = ("nw", "n", "ne", "e", "se", "s", "sw", "w", "center")
BACKGROUND_MODES = ("stretch", "tile", "cover", "native")
FLIPS = ("none", "horizontal", "vertical", "both")
ROTATIONS = (0, 90, 180, 270)
CURSORS = ("arrow", "hand2", "watch", "xterm", "left_ptr", "right_ptr",
           "center_ptr", "sizing", "fleur", "crosshair", "dotbox",
           "exchange", "pirate", "box_spiral", "question_arrow", "top_left_arrow")
TOP_LEVEL_KEYS = ("version", "name", "slug", "description", "author", "extends",
                  "palette", "layout", "fonts", "buttons", "background",
                  "background_layers", "borders", "scrollbars", "logo")


@dataclass(frozen=True)
class FontTokens:
    family: str | None = None
    mono_family: str | None = None
    size_delta: int = 0
    heading_family: str | None = None
    heading_size_delta: int = 0


@dataclass(frozen=True)
class ButtonTokens:
    padx: int | None = None
    pady: int | None = None
    relief: str | None = None
    border_width: int | None = None
    fg: str | None = None
    bg: str | None = None
    active_fg: str | None = None
    active_bg: str | None = None
    cursor: str | None = None
    font_size_delta: int = 0
    disabled_fg: str | None = None
    highlight_width: int | None = None
    primary_bg: str | None = None
    primary_fg: str | None = None
    danger_bg: str | None = None
    danger_fg: str | None = None


@dataclass(frozen=True)
class GradientTokens:
    colors: tuple = ()
    angle: float = 0.0


@dataclass(frozen=True)
class BackgroundTokens:
    image: str | None = None
    x: int = 0
    y: int = 0
    anchor: str = "center"
    mode: str = "stretch"
    opacity: float = 1.0
    blur: float = 0.0
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    scale: int = 100
    flip: str = "none"
    rotation: int = 0
    gradient: GradientTokens | None = None


@dataclass(frozen=True)
class BorderTokens:
    width: int | None = None
    color: str | None = None
    relief: str | None = None


@dataclass(frozen=True)
class ScrollbarTokens:
    width: int | None = None
    arrow_color: str | None = None


@dataclass(frozen=True)
class LogoTokens:
    image: str | None = None
    opacity: float = 1.0


@dataclass(frozen=True)
class ThemeSpec:
    """A validated custom theme: palette/layout fully merged over the
    base defaults; every other section merged token-by-token."""
    name: str
    slug: str
    palette: dict = field(default_factory=dict)
    layout: dict = field(default_factory=dict)
    fonts: FontTokens = FontTokens()
    buttons: ButtonTokens = ButtonTokens()
    background: BackgroundTokens = BackgroundTokens()
    description: str = ""
    author: str = ""
    extends: str | None = None
    borders: BorderTokens = BorderTokens()
    scrollbars: ScrollbarTokens = ScrollbarTokens()
    logo: LogoTokens = LogoTokens()
    layers: tuple = ()
    version: int = SCHEMA_VERSION


def lunar_dark_defaults():
    """Lunar Dark token dicts (Tk-free copy of benchdesk's built-in).

    benchdesk passes its own converted THEMES entry instead; this copy
    exists so standalone callers and tests need no Tk import. Chart and
    card_padding are lists here (JSON-shaped), tuples in benchdesk.
    """
    return {
        "palette": {
            "bg": "#101820", "side": "#141e28", "panel": "#1a2632",
            "line": "#334455", "text": "#edf3f8", "muted": "#acbed0",
            "accent": "#83d6f4", "field": "#111c26", "alt": "#192733",
            "select": "#244153", "button": "#263847", "danger": "#ffc2b9",
            "chart": ["#83d6f4", "#a9a0ff", "#6fdfb3", "#ffc585", "#fd8fb2"],
            "action_text": "#10212a", "action_hover": "#abe9fa",
            "action_solid": "#83d6f4", "action_pressed": "#abe9fa",
            "disabled": "#658095", "success": "#83dbc5", "warning": "#e6ba87",
        },
        "layout": {
            "sidebar_width": 194, "sidebar_padding": 15, "logo_size": 140,
            "hero_height": 144, "font_delta": 0, "card_padding": [15, 11],
            "row_height": 33, "field_gap": 3, "home_layout": "split",
        },
        "fonts": {"family": None, "mono_family": None, "size_delta": 0,
                  "heading_family": None, "heading_size_delta": 0},
        "buttons": {"padx": None, "pady": None, "relief": None,
                    "border_width": None, "fg": None, "bg": None,
                    "active_fg": None, "active_bg": None, "cursor": None,
                    "font_size_delta": 0, "disabled_fg": None,
                    "highlight_width": None, "primary_bg": None,
                    "primary_fg": None, "danger_bg": None, "danger_fg": None},
        "background": {"image": None, "x": 0, "y": 0, "anchor": "center",
                       "mode": "stretch", "opacity": 1.0, "blur": 0.0,
                       "brightness": 1.0, "contrast": 1.0, "saturation": 1.0,
                       "scale": 100, "flip": "none", "rotation": 0, "gradient": None},
        "layers": [],
        "borders": {"width": None, "color": None, "relief": None},
        "scrollbars": {"width": None, "arrow_color": None},
        "logo": {"image": None, "opacity": 1.0},
    }


def normalize_hex(value, where):
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected a hex color string, got {value!r}")
    if SHORT_HEX_RE.match(value):
        value = "#" + "".join(char * 2 for char in value[1:])
    if not HEX_RE.match(value):
        raise ValueError(f"{where}: expected a #rrggbb color, got {value!r}")
    return value.lower()


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug[:40].strip("-")


def _check_int(value, where, low, high):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where}: expected an integer, got {value!r}")
    if not low <= value <= high:
        raise ValueError(f"{where}: {value} is outside the range {low}..{high}")
    return value


def _check_number(value, where, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    if not low <= value <= high:
        raise ValueError(f"{where}: {value} is outside the range {low}..{high}")
    return value


def _optional_section(data, key):
    section = data.get(key)
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise ValueError(f"{key}: expected an object, got {section!r}")
    return section


def _merge_palette(raw, base):
    merged = dict(base)
    unknown = sorted(set(raw) - set(PALETTE_FIELDS))
    if unknown:
        raise ValueError(f"palette: unknown color(s): {', '.join(unknown)}")
    for key, value in raw.items():
        if key == "chart":
            if not isinstance(value, list) or len(value) != 5:
                raise ValueError("palette.chart: expected a list of 5 hex colors")
            merged[key] = [normalize_hex(c, f"palette.chart[{i}]") for i, c in enumerate(value)]
        else:
            merged[key] = normalize_hex(value, f"palette.{key}")
    return merged


def _merge_layout(raw, base):
    merged = dict(base)
    unknown = sorted(set(raw) - set(LAYOUT_FIELDS))
    if unknown:
        raise ValueError(f"layout: unknown field(s): {', '.join(unknown)}")
    for key, value in raw.items():
        if key in LAYOUT_RANGES:
            low, high = LAYOUT_RANGES[key]
            merged[key] = _check_int(value, f"layout.{key}", low, high)
        elif key == "card_padding":
            if not isinstance(value, list) or len(value) != 2:
                raise ValueError("layout.card_padding: expected [padx, pady]")
            merged[key] = [_check_int(v, f"layout.card_padding[{i}]", 0, 40)
                           for i, v in enumerate(value)]
        elif key == "home_layout":
            if value not in HOME_LAYOUTS:
                raise ValueError(f"layout.home_layout: expected one of {HOME_LAYOUTS}, got {value!r}")
            merged[key] = value
    return merged


def _pick(raw, base, key, default=None):
    """Raw value when present (explicit null counts), else the base value."""
    return raw[key] if key in raw else base.get(key, default)


def _check_name(value, where):
    if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 60):
        raise ValueError(f"{where}: expected a non-empty name up to 60 chars, got {value!r}")
    return value.strip() if value else None


def _check_path(value, where):
    if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 500):
        raise ValueError(f"{where}: expected a path string, got {value!r}")
    return value.strip() if value else None


def _optional_color(value, where):
    return normalize_hex(value, where) if value is not None else None


def _optional_int(value, where, low, high):
    return _check_int(value, where, low, high) if value is not None else None


def _parse_fonts(raw, base):
    fields = ("family", "mono_family", "heading_family", "size_delta", "heading_size_delta")
    unknown = sorted(set(raw) - set(fields))
    if unknown:
        raise ValueError(f"fonts: unknown field(s): {', '.join(unknown)}")
    return FontTokens(
        family=_check_name(_pick(raw, base, "family"), "fonts.family"),
        mono_family=_check_name(_pick(raw, base, "mono_family"), "fonts.mono_family"),
        heading_family=_check_name(_pick(raw, base, "heading_family"), "fonts.heading_family"),
        size_delta=_check_int(_pick(raw, base, "size_delta", 0), "fonts.size_delta", -4, 6),
        heading_size_delta=_check_int(_pick(raw, base, "heading_size_delta", 0),
                                      "fonts.heading_size_delta", -4, 6),
    )


def _parse_buttons(raw, base):
    fields = ("padx", "pady", "relief", "border_width", "fg", "bg", "active_fg",
              "active_bg", "cursor", "font_size_delta", "disabled_fg",
              "highlight_width", "primary_bg", "primary_fg", "danger_bg", "danger_fg")
    unknown = sorted(set(raw) - set(fields))
    if unknown:
        raise ValueError(f"buttons: unknown field(s): {', '.join(unknown)}")
    relief = _pick(raw, base, "relief")
    if relief is not None and relief not in RELIEFS:
        raise ValueError(f"buttons.relief: expected one of {RELIEFS}, got {relief!r}")
    cursor = _pick(raw, base, "cursor")
    if cursor is not None and cursor not in CURSORS:
        raise ValueError(f"buttons.cursor: expected one of {CURSORS}, got {cursor!r}")
    color_fields = ("fg", "bg", "active_fg", "active_bg", "disabled_fg",
                    "primary_bg", "primary_fg", "danger_bg", "danger_fg")
    colors = {key: _optional_color(_pick(raw, base, key), f"buttons.{key}") for key in color_fields}
    return ButtonTokens(
        padx=_optional_int(_pick(raw, base, "padx"), "buttons.padx", 0, 40),
        pady=_optional_int(_pick(raw, base, "pady"), "buttons.pady", 0, 24),
        relief=relief,
        border_width=_optional_int(_pick(raw, base, "border_width"), "buttons.border_width", 0, 8),
        cursor=cursor,
        font_size_delta=_check_int(_pick(raw, base, "font_size_delta", 0),
                                   "buttons.font_size_delta", -2, 4),
        highlight_width=_optional_int(_pick(raw, base, "highlight_width"),
                                      "buttons.highlight_width", 0, 6),
        **colors,
    )


def _parse_gradient(raw, where):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: expected an object with colors and angle, got {raw!r}")
    unknown = sorted(set(raw) - {"colors", "angle"})
    if unknown:
        raise ValueError(f"{where}: unknown field(s): {', '.join(unknown)}")
    colors = raw.get("colors")
    if not isinstance(colors, list) or not 2 <= len(colors) <= 5:
        raise ValueError(f"{where}.colors: expected a list of 2 to 5 hex colors")
    normalized = tuple(normalize_hex(c, f"{where}.colors[{i}]") for i, c in enumerate(colors))
    angle = float(_check_number(raw.get("angle", 0), f"{where}.angle", 0.0, 360.0))
    return GradientTokens(colors=normalized, angle=angle)


def _parse_background(raw, base, where="background"):
    fields = ("image", "x", "y", "anchor", "mode", "opacity", "blur", "brightness",
              "contrast", "saturation", "scale", "flip", "rotation", "gradient")
    unknown = sorted(set(raw) - set(fields))
    if unknown:
        raise ValueError(f"{where}: unknown field(s): {', '.join(unknown)}")
    # An explicit image or gradient in this layer replaces the inherited
    # content kind; otherwise both inherit from the base layer.
    if raw.get("gradient") is not None:
        gradient = _parse_gradient(raw["gradient"], f"{where}.gradient")
        image = _check_path(raw.get("image"), f"{where}.image")
    elif raw.get("image") is not None:
        image = _check_path(raw["image"], f"{where}.image")
        gradient = _parse_gradient(raw["gradient"], f"{where}.gradient") if "gradient" in raw else None
    else:
        image = _check_path(_pick(raw, base, "image"), f"{where}.image")
        base_gradient = base.get("gradient")
        gradient = (_parse_gradient(raw["gradient"], f"{where}.gradient") if "gradient" in raw
                    else _parse_gradient(base_gradient, f"{where}.gradient") if base_gradient else None)
    if image is not None and gradient is not None:
        raise ValueError(f"{where}: set either image or gradient, not both")
    anchor = _pick(raw, base, "anchor", "center")
    if anchor not in ANCHORS:
        raise ValueError(f"{where}.anchor: expected one of {ANCHORS}, got {anchor!r}")
    mode = _pick(raw, base, "mode", "stretch")
    if mode not in BACKGROUND_MODES:
        raise ValueError(f"{where}.mode: expected one of {BACKGROUND_MODES}, got {mode!r}")
    flip = _pick(raw, base, "flip", "none")
    if flip not in FLIPS:
        raise ValueError(f"{where}.flip: expected one of {FLIPS}, got {flip!r}")
    rotation = _check_int(_pick(raw, base, "rotation", 0), f"{where}.rotation", 0, 270)
    if rotation not in ROTATIONS:
        raise ValueError(f"{where}.rotation: expected one of {ROTATIONS}, got {rotation!r}")
    return BackgroundTokens(
        image=image,
        x=_check_int(_pick(raw, base, "x", 0), f"{where}.x", -10000, 10000),
        y=_check_int(_pick(raw, base, "y", 0), f"{where}.y", -10000, 10000),
        anchor=anchor,
        mode=mode,
        opacity=float(_check_number(_pick(raw, base, "opacity", 1.0), f"{where}.opacity", 0.0, 1.0)),
        blur=float(_check_number(_pick(raw, base, "blur", 0), f"{where}.blur", 0.0, 20.0)),
        brightness=float(_check_number(_pick(raw, base, "brightness", 1.0), f"{where}.brightness", 0.0, 2.0)),
        contrast=float(_check_number(_pick(raw, base, "contrast", 1.0), f"{where}.contrast", 0.0, 2.0)),
        saturation=float(_check_number(_pick(raw, base, "saturation", 1.0), f"{where}.saturation", 0.0, 2.0)),
        scale=_check_int(_pick(raw, base, "scale", 100), f"{where}.scale", 10, 400),
        flip=flip,
        rotation=rotation,
        gradient=gradient,
    )


def _parse_borders(raw, base):
    unknown = sorted(set(raw) - {"width", "color", "relief"})
    if unknown:
        raise ValueError(f"borders: unknown field(s): {', '.join(unknown)}")
    relief = _pick(raw, base, "relief")
    if relief is not None and relief not in RELIEFS:
        raise ValueError(f"borders.relief: expected one of {RELIEFS}, got {relief!r}")
    return BorderTokens(
        width=_optional_int(_pick(raw, base, "width"), "borders.width", 0, 6),
        color=_optional_color(_pick(raw, base, "color"), "borders.color"),
        relief=relief,
    )


def _parse_scrollbars(raw, base):
    unknown = sorted(set(raw) - {"width", "arrow_color"})
    if unknown:
        raise ValueError(f"scrollbars: unknown field(s): {', '.join(unknown)}")
    return ScrollbarTokens(
        width=_optional_int(_pick(raw, base, "width"), "scrollbars.width", 0, 40),
        arrow_color=_optional_color(_pick(raw, base, "arrow_color"), "scrollbars.arrow_color"),
    )


def _parse_logo(raw, base):
    unknown = sorted(set(raw) - {"image", "opacity"})
    if unknown:
        raise ValueError(f"logo: unknown field(s): {', '.join(unknown)}")
    return LogoTokens(
        image=_check_path(_pick(raw, base, "image"), "logo.image"),
        opacity=float(_check_number(_pick(raw, base, "opacity", 1.0), "logo.opacity", 0.0, 1.0)),
    )


def _base_layers(base):
    layers = base.get("layers") or []
    if layers:
        return list(layers)
    background = base.get("background") or {}
    return [background] if background.get("image") or background.get("gradient") else []


def _effective_layers(data, base):
    """Layer stack: explicit background_layers replaces it wholesale, a
    lone background overrides the first inherited layer, else inherit."""
    raw_layers = data.get("background_layers")
    if raw_layers is not None:
        if not isinstance(raw_layers, list) or len(raw_layers) > MAX_BACKGROUND_LAYERS:
            raise ValueError(
                f"background_layers: expected a list of at most {MAX_BACKGROUND_LAYERS} layers")
        layers = []
        for index, entry in enumerate(raw_layers):
            if not isinstance(entry, dict):
                raise ValueError(f"background_layers[{index}]: expected an object, got {entry!r}")
            layers.append(_parse_background(entry, {}, f"background_layers[{index}]"))
        return tuple(layers)
    inherited = _base_layers(base)
    if "background" not in data:
        return tuple(_parse_background(layer, {}, "background") for layer in inherited)
    first_base = inherited[0] if inherited else (base.get("background") or {})
    first = _parse_background(_optional_section(data, "background"), first_base)
    rest = tuple(_parse_background(layer, {}, "background") for layer in inherited[1:])
    return (first,) + rest


def _check_metadata(data):
    description = data.get("description") or ""
    author = data.get("author") or ""
    if not isinstance(description, str) or len(description) > 200:
        raise ValueError(f"description: expected text up to 200 chars, got {description!r}")
    if not isinstance(author, str) or len(author) > 60:
        raise ValueError(f"author: expected text up to 60 chars, got {author!r}")
    extends = data.get("extends")
    if extends is not None and (not isinstance(extends, str) or not extends.strip() or len(extends) > 60):
        raise ValueError(f"extends: expected a theme name or slug up to 60 chars, got {extends!r}")
    return description.strip(), author.strip(), extends.strip() if extends else None


def validate_theme_data(data, defaults=None):
    """Validate parsed theme JSON and merge it over `defaults`.

    `defaults` is a token dict like :func:`lunar_dark_defaults` returns
    (palette/layout required; for `extends`, pass the resolved base
    theme's tokens); None uses the Lunar Dark copy. Returns a
    ThemeSpec; raises ValueError with a field-tagged message on problems.
    """
    if not isinstance(data, dict):
        raise ValueError(f"theme: expected a JSON object, got {data!r}")
    unknown = sorted(set(data) - set(TOP_LEVEL_KEYS))
    if unknown:
        raise ValueError(f"theme: unknown field(s): {', '.join(unknown)}")
    version = data.get("version", SCHEMA_VERSION)
    if isinstance(version, bool) or version not in SUPPORTED_VERSIONS:
        raise ValueError(f"version: unsupported theme schema version {version!r} (expected 1 or {SCHEMA_VERSION})")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
        raise ValueError(f"name: expected a non-empty name up to 60 chars, got {name!r}")
    name = name.strip()
    slug = data.get("slug")
    if slug is None:
        slug = slugify(name)
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise ValueError(f"slug: expected lowercase letters, digits and '-', got {slug!r}")
    description, author, extends = _check_metadata(data)
    base = defaults if defaults is not None else lunar_dark_defaults()
    layers = _effective_layers(data, base)
    return ThemeSpec(
        name=name,
        slug=slug,
        palette=_merge_palette(_optional_section(data, "palette"), base["palette"]),
        layout=_merge_layout(_optional_section(data, "layout"), base["layout"]),
        fonts=_parse_fonts(_optional_section(data, "fonts"), base.get("fonts") or {}),
        buttons=_parse_buttons(_optional_section(data, "buttons"), base.get("buttons") or {}),
        background=layers[0] if layers else _parse_background({}, {}),
        description=description,
        author=author,
        extends=extends,
        borders=_parse_borders(_optional_section(data, "borders"), base.get("borders") or {}),
        scrollbars=_parse_scrollbars(_optional_section(data, "scrollbars"), base.get("scrollbars") or {}),
        logo=_parse_logo(_optional_section(data, "logo"), base.get("logo") or {}),
        layers=layers,
        version=SCHEMA_VERSION,
    )


def read_theme_data(path):
    """Parsed JSON object of one theme file (unvalidated)."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.name}: invalid JSON ({error})") from error
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: expected a JSON object, got {data!r}")
    return data


def load_theme_file(path, defaults=None):
    """Load and validate one theme JSON file. Raises ValueError/OSError."""
    return validate_theme_data(read_theme_data(path), defaults)


def _background_to_data(background):
    gradient = None
    if background.gradient is not None:
        gradient = {"colors": list(background.gradient.colors), "angle": background.gradient.angle}
    return {"image": background.image, "x": background.x, "y": background.y,
            "anchor": background.anchor, "mode": background.mode,
            "opacity": background.opacity, "blur": background.blur,
            "brightness": background.brightness, "contrast": background.contrast,
            "saturation": background.saturation, "scale": background.scale,
            "flip": background.flip, "rotation": background.rotation,
            "gradient": gradient}


def spec_to_data(spec):
    """Plain-dict form of a ThemeSpec, for writing theme files."""
    data = {
        "version": spec.version,
        "name": spec.name,
        "slug": spec.slug,
        "description": spec.description,
        "author": spec.author,
        "palette": dict(spec.palette),
        "layout": {**spec.layout, "card_padding": list(spec.layout["card_padding"])},
        "fonts": {"family": spec.fonts.family, "mono_family": spec.fonts.mono_family,
                  "size_delta": spec.fonts.size_delta,
                  "heading_family": spec.fonts.heading_family,
                  "heading_size_delta": spec.fonts.heading_size_delta},
        "buttons": {"padx": spec.buttons.padx, "pady": spec.buttons.pady,
                    "relief": spec.buttons.relief, "border_width": spec.buttons.border_width,
                    "fg": spec.buttons.fg, "bg": spec.buttons.bg,
                    "active_fg": spec.buttons.active_fg, "active_bg": spec.buttons.active_bg,
                    "cursor": spec.buttons.cursor,
                    "font_size_delta": spec.buttons.font_size_delta,
                    "disabled_fg": spec.buttons.disabled_fg,
                    "highlight_width": spec.buttons.highlight_width,
                    "primary_bg": spec.buttons.primary_bg,
                    "primary_fg": spec.buttons.primary_fg,
                    "danger_bg": spec.buttons.danger_bg,
                    "danger_fg": spec.buttons.danger_fg},
        "background": _background_to_data(spec.background),
        "background_layers": [_background_to_data(layer) for layer in spec.layers],
        "borders": {"width": spec.borders.width, "color": spec.borders.color,
                    "relief": spec.borders.relief},
        "scrollbars": {"width": spec.scrollbars.width,
                       "arrow_color": spec.scrollbars.arrow_color},
        "logo": {"image": spec.logo.image, "opacity": spec.logo.opacity},
    }
    if spec.extends is not None:
        data["extends"] = spec.extends
    return data


def save_theme_file(path, spec):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(spec_to_data(spec), indent=2) + "\n", encoding="utf-8")


def themes_dir(data_dir):
    return Path(data_dir) / THEMES_DIRNAME


def list_theme_files(data_dir):
    """Sorted *.json paths in <data_dir>/themes (empty when absent)."""
    folder = themes_dir(data_dir)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.json") if p.is_file())


def list_custom_themes(data_dir, defaults=None):
    """Discover valid custom themes under <data_dir>/themes.

    Returns [(slug, name, path), ...] sorted by slug. Files that fail
    to parse or validate are skipped (the studio keeps running).
    """
    found = []
    for path in list_theme_files(data_dir):
        try:
            spec = load_theme_file(path, defaults)
        except (OSError, ValueError):
            continue
        found.append((spec.slug, spec.name, path))
    return sorted(found)


def resolve_background_image(image, data_dir):
    """Resolve a background image value to a path (need not exist).

    Absolute paths stay absolute; relative paths are under the themes
    directory. Returns None when no image is set.
    """
    if not image:
        return None
    path = Path(image)
    return path if path.is_absolute() else themes_dir(data_dir) / path


def clamp_overlay_origin(container_w, container_h, image_w, image_h, x, y, anchor="nw"):
    """Top-left origin for an overlay image placed at (x, y).

    `anchor` says which image point (x, y) refers to, as in Tk canvas
    anchors (``nw`` = the image's top-left corner). The result is
    clamped so the image stays inside the container when it fits, or
    covers the container edge-to-edge when it is larger.
    """
    if anchor not in ANCHORS:
        raise ValueError(f"anchor: expected one of {ANCHORS}, got {anchor!r}")
    container_w, container_h = max(1, int(container_w)), max(1, int(container_h))
    image_w, image_h = max(1, int(image_w)), max(1, int(image_h))
    x, y = int(x), int(y)
    if anchor in ("n", "center", "s"):
        x -= image_w // 2
    elif anchor in ("ne", "e", "se"):
        x -= image_w
    if anchor in ("w", "center", "e"):
        y -= image_h // 2
    elif anchor in ("sw", "s", "se"):
        y -= image_h
    left = min(max(x, min(0, container_w - image_w)), max(0, container_w - image_w))
    top = min(max(y, min(0, container_h - image_h)), max(0, container_h - image_h))
    return left, top
