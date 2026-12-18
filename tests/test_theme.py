"""Focused tests for the file-based custom theme system.

Covers the Tk-free schema layer in `bench_theme` (inheritance,
validation, overlay coordinate clamping) and the `benchdesk`
integration points that need no window: custom-theme discovery,
stored/display name resolution, and unknown-slug fallback.
"""
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_theme
import benchdesk as desk
from benchdesk import DEFAULT_THEME, THEMES


def valid_data(**overrides):
    data = {
        "version": 1,
        "name": "My Theme",
        "slug": "my-theme",
        "palette": {"bg": "#0A1B2C", "accent": "#FF8800"},
        "layout": {"sidebar_width": 220, "home_layout": "stacked"},
        "fonts": {"family": "Georgia", "mono_family": "Consolas", "size_delta": 1},
        "buttons": {"padx": 16, "pady": 9, "relief": "raised", "border_width": 2,
                    "fg": None, "bg": "#112233", "active_fg": None, "active_bg": "#445566"},
        "background": {"image": "wallpaper.png", "x": 12, "y": -4, "anchor": "se",
                       "mode": "cover", "opacity": 0.85, "blur": 2},
    }
    data.update(overrides)
    return data


class ThemeSchemaTests(unittest.TestCase):
    def test_valid_theme_inherits_missing_tokens(self):
        spec = bench_theme.validate_theme_data(valid_data())
        self.assertEqual((spec.name, spec.slug), ("My Theme", "my-theme"))
        self.assertEqual(spec.palette["bg"], "#0a1b2c")
        self.assertEqual(spec.palette["accent"], "#ff8800")
        # Untouched palette/layout values come from Lunar Dark defaults.
        self.assertEqual(spec.palette["side"], "#141e28")
        self.assertEqual(spec.palette["chart"], desk.builtin_defaults()["palette"]["chart"])
        self.assertEqual(spec.layout["sidebar_width"], 220)
        self.assertEqual(spec.layout["row_height"], desk.builtin_defaults()["layout"]["row_height"])
        self.assertEqual(spec.layout["home_layout"], "stacked")
        self.assertEqual(spec.fonts.family, "Georgia")
        self.assertEqual(spec.fonts.size_delta, 1)
        self.assertEqual(spec.buttons.relief, "raised")
        self.assertEqual(spec.buttons.bg, "#112233")
        self.assertIsNone(spec.buttons.fg)
        self.assertEqual(spec.background.mode, "cover")
        self.assertEqual(spec.background.x, 12)

    def test_minimal_theme_uses_all_defaults(self):
        spec = bench_theme.validate_theme_data({"name": "Bare"})
        self.assertEqual(spec.slug, "bare")
        self.assertEqual(spec.palette, desk.builtin_defaults()["palette"])
        self.assertEqual(spec.layout, desk.builtin_defaults()["layout"])
        self.assertEqual(spec.fonts, bench_theme.FontTokens())
        self.assertEqual(spec.buttons, bench_theme.ButtonTokens())
        self.assertEqual(spec.background, bench_theme.BackgroundTokens())
        self.assertEqual(spec.borders, bench_theme.BorderTokens())
        self.assertEqual(spec.scrollbars, bench_theme.ScrollbarTokens())
        self.assertEqual(spec.logo, bench_theme.LogoTokens())
        self.assertEqual((spec.description, spec.author, spec.extends, spec.layers), ("", "", None, ()))

    def test_slug_derived_and_validated(self):
        spec = bench_theme.validate_theme_data({"name": "Vice Nights! 2"})
        self.assertEqual(spec.slug, "vice-nights-2")
        for bad in ("Bad Slug", "-leading", "under_score", "", "a" * 41, 7):
            with self.subTest(slug=bad):
                with self.assertRaisesRegex(ValueError, "slug"):
                    bench_theme.validate_theme_data({"name": "X", "slug": bad})

    def test_invalid_colors_and_unknown_keys_raise(self):
        cases = [
            ({"palette": {"bg": "red"}}, "palette.bg"),
            ({"palette": {"bg": "#12345"}}, "palette.bg"),
            ({"palette": {"bg": 12}}, "palette.bg"),
            ({"palette": {"nope": "#101820"}}, "palette: unknown"),
            ({"palette": {"chart": ["#101820"]}}, "palette.chart"),
            ({"layout": {"nope": 1}}, "layout: unknown"),
            ({"surprise": True}, "theme: unknown"),
            ({"buttons": {"bg": "blue"}}, "buttons.bg"),
        ]
        for override, message in cases:
            with self.subTest(override=override):
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.validate_theme_data(valid_data(**override))

    def test_enums_ranges_and_bool_rejection(self):
        cases = [
            ({"layout": {"sidebar_width": True}}, "layout.sidebar_width"),
            ({"layout": {"sidebar_width": 9999}}, "layout.sidebar_width"),
            ({"layout": {"font_delta": 99}}, "layout.font_delta"),
            ({"layout": {"card_padding": [10]}}, "layout.card_padding"),
            ({"layout": {"card_padding": [10, -1]}}, "layout.card_padding"),
            ({"layout": {"home_layout": "wide"}}, "layout.home_layout"),
            ({"buttons": {"relief": "chunky"}}, "buttons.relief"),
            ({"buttons": {"padx": -1}}, "buttons.padx"),
            ({"background": {"anchor": "middle"}}, "background.anchor"),
            ({"background": {"mode": "zoom"}}, "background.mode"),
            ({"background": {"opacity": 1.5}}, "background.opacity"),
            ({"background": {"opacity": True}}, "background.opacity"),
            ({"fonts": {"size_delta": 2.5}}, "fonts.size_delta"),
        ]
        for override, message in cases:
            with self.subTest(override=override):
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.validate_theme_data(valid_data(**override))

    def test_version_and_shape_errors_raise(self):
        with self.assertRaisesRegex(ValueError, "version"):
            bench_theme.validate_theme_data(valid_data(version=3))
        with self.assertRaisesRegex(ValueError, "name"):
            bench_theme.validate_theme_data({"palette": {}})
        with self.assertRaisesRegex(ValueError, "expected a JSON object"):
            bench_theme.validate_theme_data(["not", "a", "theme"])
        with self.assertRaisesRegex(ValueError, "palette: expected an object"):
            bench_theme.validate_theme_data(valid_data(palette="#101820"))

    def test_short_hex_is_normalized(self):
        # Accent (not bg): light text on a light bg now fails contrast.
        spec = bench_theme.validate_theme_data({"name": "Short", "palette": {"accent": "#AbC"}})
        self.assertEqual(spec.palette["accent"], "#aabbcc")

    def test_save_load_round_trip(self):
        spec = bench_theme.validate_theme_data(valid_data())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "themes" / "my-theme.json"
            bench_theme.save_theme_file(path, spec)
            loaded = bench_theme.load_theme_file(path, desk.builtin_defaults())
        self.assertEqual(loaded, spec)

    def test_load_rejects_broken_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{ not json", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid JSON"):
                bench_theme.load_theme_file(path)

    def test_list_custom_themes_skips_invalid_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "themes"
            folder.mkdir()
            (folder / "good.json").write_text(json.dumps(valid_data()), encoding="utf-8")
            (folder / "broken.json").write_text("{oops", encoding="utf-8")
            (folder / "invalid.json").write_text(json.dumps({"name": "Bad", "slug": "Bad Slug"}), encoding="utf-8")
            (folder / "notes.txt").write_text("not a theme", encoding="utf-8")
            found = bench_theme.list_custom_themes(root, desk.builtin_defaults())
        self.assertEqual([(slug, name) for slug, name, _ in found], [("my-theme", "My Theme")])

    def test_resolve_background_image(self):
        self.assertIsNone(bench_theme.resolve_background_image(None, "/data"))
        self.assertEqual(bench_theme.resolve_background_image("wall.png", "/data"),
                         Path("/data/themes/wall.png"))
        absolute = str(Path("/elsewhere/wall.png"))
        self.assertEqual(bench_theme.resolve_background_image(absolute, "/data"), Path(absolute))

    def test_schema_module_is_tk_free(self):
        import ast
        tree = ast.parse((ROOT / "bench_theme.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("tkinter", imported)
        self.assertNotIn("benchdesk", imported)


class OverlayClampTests(unittest.TestCase):
    def test_origin_inside_container(self):
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 40, 30, 10, 12, "nw"), (10, 12))

    def test_origin_clamped_to_container_edges(self):
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 40, 30, 95, 75, "nw"), (60, 50))
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 40, 30, -20, -5, "nw"), (0, 0))

    def test_anchors_shift_the_reference_point(self):
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 40, 30, 50, 40, "center"), (30, 25))
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 40, 30, 100, 80, "se"), (60, 50))
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 40, 30, 10, 10, "se"), (0, 0))

    def test_oversized_image_stays_covering(self):
        self.assertEqual(bench_theme.clamp_overlay_origin(100, 80, 200, 30, 0, 0, "nw"), (0, 0))
        left, top = bench_theme.clamp_overlay_origin(100, 80, 200, 30, 500, 500, "nw")
        self.assertEqual((left, top), (0, 50))
        self.assertLessEqual(left, 0)
        self.assertGreaterEqual(left + 200, 100)

    def test_bad_anchor_raises(self):
        with self.assertRaisesRegex(ValueError, "anchor"):
            bench_theme.clamp_overlay_origin(100, 80, 40, 30, 0, 0, "middle")


class DeskIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.saved_themes = dict(desk.CUSTOM_THEMES)
        self.saved_names = dict(desk.CUSTOM_NAMES)
        self.saved_warnings = dict(desk.CUSTOM_THEME_WARNINGS)
        desk.CUSTOM_THEMES.clear()
        desk.CUSTOM_NAMES.clear()
        desk.CUSTOM_THEME_WARNINGS.clear()

    def tearDown(self):
        desk.CUSTOM_THEMES.clear()
        desk.CUSTOM_THEMES.update(self.saved_themes)
        desk.CUSTOM_NAMES.clear()
        desk.CUSTOM_NAMES.update(self.saved_names)
        desk.CUSTOM_THEME_WARNINGS.clear()
        desk.CUSTOM_THEME_WARNINGS.update(self.saved_warnings)

    def write_theme(self, root, payload, filename="mine.json"):
        folder = root / "themes"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_text(json.dumps(payload), encoding="utf-8")

    def test_unknown_custom_slug_falls_back_to_lunar_dark(self):
        self.assertEqual(desk.theme_name("custom:missing"), DEFAULT_THEME)
        self.assertIs(desk.resolve_theme("custom:missing"), THEMES[DEFAULT_THEME])
        self.assertEqual(desk.theme_display("custom:missing"), DEFAULT_THEME)

    def test_discovered_custom_theme_resolves(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, valid_data())
            self.write_theme(root, {"name": "Broken", "slug": "Bad Slug"}, "broken.json")
            desk.discover_custom_themes(root)
            self.assertEqual(list(desk.CUSTOM_THEMES), ["my-theme"])
            theme = desk.resolve_theme("custom:my-theme")
            self.assertIs(theme, desk.CUSTOM_THEMES["my-theme"])
            self.assertEqual(theme.palette.bg, "#0a1b2c")
            self.assertEqual(theme.palette.side, THEMES[DEFAULT_THEME].palette.side)
            self.assertEqual(theme.layout.sidebar_width, 220)
            self.assertEqual(theme.buttons.padx, 16)
            self.assertEqual(theme.fonts.family, "Georgia")
            self.assertEqual(theme.background.image, "wallpaper.png")
            self.assertEqual(theme.label, "My Theme")
            self.assertEqual(desk.theme_display("custom:my-theme"), "My Theme")
            self.assertEqual(desk.theme_stored("My Theme"), "custom:my-theme")
            self.assertEqual(desk.theme_picker_values(), list(THEMES) + ["My Theme"])

    def test_builtin_registry_and_tokens_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            desk.discover_custom_themes(Path(directory))
        self.assertEqual(list(THEMES), ["Lunar Dark", "Vice City Nights", "Lunar Studio", "Crimson Macabre"])
        for theme in THEMES.values():
            self.assertEqual(theme.fonts, bench_theme.FontTokens())
            self.assertEqual(theme.buttons, bench_theme.ButtonTokens())
            self.assertEqual(theme.background, bench_theme.BackgroundTokens())
            self.assertEqual(theme.borders, bench_theme.BorderTokens())
            self.assertEqual(theme.scrollbars, bench_theme.ScrollbarTokens())
            self.assertEqual(theme.logo, bench_theme.LogoTokens())
            self.assertEqual((theme.description, theme.author, theme.background_layers), ("", "", ()))
            self.assertEqual(theme.label, "")

    def test_discovery_resolves_extends_chains_and_cycles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, {"name": "Base", "slug": "base", "palette": {"accent": "#FF8800"},
                                    "buttons": {"padx": 20, "bg": "#112233"},
                                    "borders": {"width": 3}, "scrollbars": {"width": 17},
                                    "logo": {"image": "logo.png", "opacity": 0.5}}, "base.json")
            self.write_theme(root, {"name": "Child", "slug": "child", "extends": "custom:base",
                                    "palette": {"bg": "#010203"}, "buttons": {"pady": 3}}, "child.json")
            self.write_theme(root, {"name": "Vice Kid", "slug": "vice-kid",
                                    "extends": "Vice City Nights", "palette": {"text": "#EEEEEE"}}, "vice.json")
            self.write_theme(root, {"name": "Cycle A", "slug": "cyc-a", "extends": "custom:cyc-b"}, "a.json")
            self.write_theme(root, {"name": "Cycle B", "slug": "cyc-b", "extends": "custom:cyc-a"}, "b.json")
            self.write_theme(root, {"name": "Orphan", "slug": "orphan", "extends": "custom:missing",
                                    "palette": {"bg": "#0B0B0B"}}, "orphan.json")
            desk.discover_custom_themes(root)
            self.assertEqual(sorted(desk.CUSTOM_THEMES), ["base", "child", "orphan", "vice-kid"])
            child = desk.resolve_theme("custom:child")
            self.assertEqual(child.palette.accent, "#ff8800")
            self.assertEqual(child.palette.bg, "#010203")
            self.assertEqual((child.buttons.padx, child.buttons.bg, child.buttons.pady), (20, "#112233", 3))
            self.assertEqual(child.borders.width, 3)
            self.assertEqual(child.scrollbars.width, 17)
            self.assertEqual(child.logo.opacity, 0.5)
            vice = desk.resolve_theme("custom:vice-kid")
            self.assertEqual(vice.palette.bg, THEMES["Vice City Nights"].palette.bg)
            self.assertEqual(vice.layout.home_layout, "stacked")
            self.assertEqual(desk.resolve_theme("custom:orphan").palette.bg, "#0b0b0b")
            self.assertEqual(desk.resolve_theme("custom:orphan").palette.side,
                             THEMES[DEFAULT_THEME].palette.side)

    def test_heading_font_uses_custom_heading_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, {"name": "Headed", "slug": "headed", "layout": {"font_delta": 1},
                                    "fonts": {"family": "Verdana", "size_delta": 1,
                                              "heading_family": "Georgia", "heading_size_delta": 2}})
            desk.discover_custom_themes(root)
            studio = object.__new__(desk.Studio)
            studio.theme = desk.resolve_theme("custom:headed")
            # 10 (base) + 2 (heading delta) + 1 (layout) + 1 (font delta), bold.
            self.assertEqual(studio.heading_font(10), ("Georgia", 14, "bold"))

    def test_builtin_defaults_match_lunar_dark_copy(self):
        converted = desk.builtin_defaults()
        copy = bench_theme.lunar_dark_defaults()
        self.assertEqual(converted["palette"], copy["palette"])
        self.assertEqual(converted["layout"], copy["layout"])

    def test_create_delete_reload_custom_theme_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            slug, path = desk.create_custom_theme(root, "Vice Kid", "", "Vice City Nights")
            self.assertEqual(slug, "vice-kid")
            self.assertEqual(path, root / "themes" / "vice-kid.json")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual((raw["name"], raw["slug"], raw["extends"]),
                             ("Vice Kid", "vice-kid", "Vice City Nights"))
            theme = desk.resolve_theme("custom:vice-kid")
            # Reloaded from disk, hex colors normalize to lowercase.
            self.assertEqual(theme.palette.bg, THEMES["Vice City Nights"].palette.bg.lower())
            self.assertEqual(desk.theme_picker_values(), list(THEMES) + ["Vice Kid"])
            with self.assertRaisesRegex(ValueError, "already exists"):
                desk.create_custom_theme(root, "Vice Kid", "", "Vice City Nights")
            with self.assertRaisesRegex(ValueError, "base theme"):
                desk.create_custom_theme(root, "X", "", "No Such Theme")
            # A hand edit is picked up by reload, including a rename.
            raw["name"] = "Renamed Kid"
            path.write_text(json.dumps(raw), encoding="utf-8")
            desk.reload_custom_themes(root)
            self.assertEqual(desk.CUSTOM_NAMES["vice-kid"], "Renamed Kid")
            self.assertEqual(desk.theme_picker_values(), list(THEMES) + ["Renamed Kid"])
            desk.delete_custom_theme(root, "vice-kid")
            self.assertFalse(path.exists())
            self.assertEqual(desk.theme_picker_values(), list(THEMES))
            self.assertEqual(desk.theme_name("custom:vice-kid"), DEFAULT_THEME)
            self.assertIs(desk.resolve_theme("custom:vice-kid"), THEMES[DEFAULT_THEME])
            self.assertEqual(desk.theme_display("custom:vice-kid"), DEFAULT_THEME)

    def test_save_custom_theme_background_updates_registry_and_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            slug, path = desk.create_custom_theme(root, "Bg Kid", "bg-kid", "Lunar Dark")
            desk.save_custom_theme_background(root, slug, "wall.png", "12", "-4", "se", "cover", "0.85")
            background = desk.CUSTOM_THEMES[slug].background
            self.assertEqual(
                (background.image, background.x, background.y,
                 background.anchor, background.mode, background.opacity),
                ("wall.png", 12, -4, "se", "cover", 0.85))
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["background"]["image"], "wall.png")
            self.assertEqual(raw["background"]["x"], 12)
            with self.assertRaisesRegex(ValueError, "background.opacity"):
                desk.save_custom_theme_background(root, slug, "wall.png", "0", "0", "nw", "native", "2")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["background"]["opacity"], 0.85)

    def test_picker_refresh_and_overlay_field_loading(self):
        class FakeVar:
            def __init__(self, value=""):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        class FakePicker:
            def __init__(self):
                self.values = None
                self.text = None

            def configure(self, **kwargs):
                self.values = kwargs.get("values")

            def set(self, value):
                self.text = value

            def get(self):
                return self.text

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, valid_data())
            desk.discover_custom_themes(root)
            studio = object.__new__(desk.Studio)
            studio.state = {"theme": "custom:my-theme"}
            studio.theme_picker = FakePicker()
            studio._refresh_theme_picker()
            self.assertEqual(studio.theme_picker.values, list(THEMES) + ["My Theme"])
            self.assertEqual(studio.theme_picker.text, "My Theme")
            studio._custom_theme_choice = FakeVar("My Theme")
            self.assertEqual(studio._selected_custom_slug(), "my-theme")
            studio._overlay_image = FakeVar()
            studio._overlay_x = FakeVar()
            studio._overlay_y = FakeVar()
            studio._overlay_anchor = FakeVar()
            studio._overlay_mode = FakeVar()
            studio._overlay_opacity = FakeVar()
            studio._load_overlay_fields("my-theme")
            self.assertEqual(
                (studio._overlay_image.get(), studio._overlay_x.get(), studio._overlay_y.get(),
                 studio._overlay_anchor.get(), studio._overlay_mode.get(),
                 studio._overlay_opacity.get()),
                ("wallpaper.png", "12", "-4", "se", "cover", "0.85"))
            studio._load_overlay_fields(None)
            self.assertEqual(
                (studio._overlay_image.get(), studio._overlay_x.get(),
                 studio._overlay_anchor.get(), studio._overlay_opacity.get()),
                ("", "0", "center", "1.0"))
            # Deleting the active custom theme refreshes the picker to Lunar Dark.
            desk.delete_custom_theme(root, "my-theme")
            studio._refresh_theme_picker()
            self.assertEqual(studio.theme_picker.values, list(THEMES))
            self.assertEqual(studio.theme_picker.text, DEFAULT_THEME)
            studio._custom_theme_choice.set("")
            self.assertIsNone(studio._selected_custom_slug())

    def test_discovery_skips_unreadable_theme_and_records_warnings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, {"name": "Warn", "slug": "warn",
                                    "palette": {"muted": "#6d7f92"}}, "warn.json")
            self.write_theme(root, {"name": "Clean", "slug": "clean"}, "clean.json")
            # Text equals the default bg: unreadable, skipped like invalid files.
            self.write_theme(root, {"name": "Flat", "slug": "flat",
                                    "palette": {"text": "#101820"}}, "flat.json")
            desk.discover_custom_themes(root)
            self.assertEqual(sorted(desk.CUSTOM_THEMES), ["clean", "warn"])
            self.assertEqual(desk.theme_name("custom:flat"), DEFAULT_THEME)
            warnings = desk.custom_theme_warnings("warn")
            self.assertTrue(warnings)
            self.assertTrue(any("palette.muted on palette.bg" in text for text in warnings))
            self.assertEqual(desk.custom_theme_warnings("clean"), ())
            self.assertEqual(desk.custom_theme_warnings("missing"), ())

    def test_settings_warning_label_follows_selected_theme(self):
        class FakeVar:
            def __init__(self, value=""):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, {"name": "Warn", "slug": "warn",
                                    "palette": {"muted": "#6d7f92"}}, "warn.json")
            self.write_theme(root, {"name": "Clean", "slug": "clean"}, "clean.json")
            desk.discover_custom_themes(root)
            studio = object.__new__(desk.Studio)
            studio.state = {"theme": "custom:warn"}
            studio._custom_theme_combo = None
            studio._overlay_widgets = []
            studio._custom_theme_choice = FakeVar("Warn")
            studio._custom_theme_warning_text = FakeVar()
            for name in ("_overlay_image", "_overlay_x", "_overlay_y",
                         "_overlay_anchor", "_overlay_mode", "_overlay_opacity"):
                setattr(studio, name, FakeVar())
            studio._refresh_custom_theme_controls()
            text = studio._custom_theme_warning_text.get()
            self.assertTrue(text.startswith("Contrast warnings:"))
            self.assertIn("palette.muted on palette.bg", text)
            studio._custom_theme_choice.set("Clean")
            studio._refresh_custom_theme_controls()
            self.assertEqual(studio._custom_theme_warning_text.get(), "")


class OverlayRenderTests(unittest.TestCase):
    def test_native_overlay_lands_at_clamped_coordinate(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wall.png"
            image = desk.PilImage.new("RGBA", (40, 30), (255, 0, 0, 255))
            image.save(path)
            background = bench_theme.BackgroundTokens(
                image="wall.png", x=90, y=70, anchor="nw", mode="native")
            rendered = desk._overlay_pil_image(background, path, (100, 80), "#000000")
            self.assertEqual(rendered.size, (100, 80))
            # Clamped origin is (60, 50); the corner stays palette black.
            self.assertEqual(rendered.getpixel((65, 55)), (255, 0, 0))
            self.assertEqual(rendered.getpixel((5, 5)), (0, 0, 0))

    def test_stretch_overlay_fills_container(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wall.png"
            desk.PilImage.new("RGBA", (10, 10), (0, 255, 0, 255)).save(path)
            background = bench_theme.BackgroundTokens(image="wall.png", mode="stretch")
            rendered = desk._overlay_pil_image(background, path, (50, 40), "#000000")
            self.assertEqual(rendered.getpixel((49, 39)), (0, 255, 0))

    def test_missing_image_renders_none(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        background = bench_theme.BackgroundTokens(image="missing.png", mode="native")
        self.assertIsNone(desk._overlay_pil_image(background, Path("missing.png"), (10, 10), "#000000"))

    def test_flip_and_brightness_adjustments(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pair.png"
            image = desk.PilImage.new("RGBA", (2, 1))
            image.putdata([(255, 0, 0, 255), (0, 255, 0, 255)])
            image.save(path)
            flipped = desk._overlay_pil_image(
                bench_theme.BackgroundTokens(image="pair.png", mode="native", flip="horizontal", anchor="nw"),
                path, (4, 2), "#000000")
            self.assertEqual(flipped.getpixel((0, 0)), (0, 255, 0))
            dark = desk._overlay_pil_image(
                bench_theme.BackgroundTokens(image="pair.png", mode="native", brightness=0.0, anchor="nw"),
                path, (4, 2), "#000000")
            self.assertEqual(dark.getpixel((0, 0)), (0, 0, 0))

    def test_gradient_layer_and_layer_stack(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        gradient = bench_theme.BackgroundTokens(
            gradient=bench_theme.GradientTokens(colors=("#000000", "#ffffff"), angle=0.0))
        rendered = desk._overlay_pil_image(gradient, None, (20, 10), "#101820")
        self.assertEqual(rendered.getpixel((0, 5))[0], 0)
        self.assertGreater(rendered.getpixel((19, 5))[0], 200)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "themes").mkdir()
            desk.PilImage.new("RGBA", (4, 2), (200, 100, 50, 255)).save(root / "themes" / "dot.png")
            layers = (gradient, bench_theme.BackgroundTokens(
                image="dot.png", mode="native", anchor="nw"))
            stacked = desk._overlay_layers_image(layers, str(root), (20, 10), "#101820")
            self.assertEqual(stacked.getpixel((1, 1)), (200, 100, 50))
            self.assertGreater(stacked.getpixel((19, 9))[0], 200)


class ThemeV2Tests(unittest.TestCase):
    def test_version1_files_stay_valid(self):
        spec = bench_theme.validate_theme_data(
            {"name": "Legacy", "version": 1, "palette": {"bg": "#010203"},
             "buttons": {"padx": 7}, "background": {"image": "a.png", "mode": "tile"}})
        self.assertEqual(spec.version, 2)
        self.assertEqual(spec.palette["bg"], "#010203")
        self.assertEqual(spec.buttons.padx, 7)
        self.assertEqual(len(spec.layers), 1)

    def test_metadata_and_extends_validation(self):
        spec = bench_theme.validate_theme_data(
            {"name": "Meta", "description": "  Warm dark  ", "author": "Tester",
             "extends": "Vice City Nights"})
        self.assertEqual((spec.description, spec.author, spec.extends),
                         ("Warm dark", "Tester", "Vice City Nights"))
        for override, message in (
                ({"description": "x" * 201}, "description"),
                ({"author": 9}, "author"),
                ({"extends": ""}, "extends"),
                ({"extends": 3}, "extends")):
            with self.subTest(override=override):
                data = {"name": "Meta"}
                data.update(override)
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.validate_theme_data(data)

    def test_extends_builtin_merges_palette_and_layout(self):
        spec = bench_theme.validate_theme_data(
            {"name": "Kid", "extends": "Vice City Nights", "palette": {"text": "#EEEEEE"}},
            desk.builtin_defaults("Vice City Nights"))
        vice = THEMES["Vice City Nights"]
        self.assertEqual(spec.palette["bg"], vice.palette.bg)
        self.assertEqual(spec.palette["text"], "#eeeeee")
        self.assertEqual(spec.layout["home_layout"], "stacked")
        self.assertEqual(spec.layout["sidebar_width"], vice.layout.sidebar_width)

    def test_extends_custom_merges_sparse_sections(self):
        base = bench_theme.validate_theme_data({
            "name": "Base", "slug": "base", "buttons": {"padx": 20, "bg": "#112233"},
            "fonts": {"family": "Georgia"}, "background": {"image": "a.png", "x": 3}})
        child = bench_theme.validate_theme_data(
            {"name": "Child", "extends": "custom:base", "buttons": {"pady": 4, "bg": None},
             "background": {"y": 9}}, desk._spec_defaults(base))
        self.assertEqual(child.buttons.padx, 20)
        self.assertEqual(child.buttons.pady, 4)
        self.assertIsNone(child.buttons.bg)
        self.assertEqual(child.fonts.family, "Georgia")
        self.assertEqual((child.background.image, child.background.x, child.background.y), ("a.png", 3, 9))

    def test_heading_font_tokens(self):
        spec = bench_theme.validate_theme_data(
            {"name": "Head", "fonts": {"heading_family": "Georgia", "heading_size_delta": 2}})
        self.assertEqual(spec.fonts.heading_family, "Georgia")
        self.assertEqual(spec.fonts.heading_size_delta, 2)
        with self.assertRaisesRegex(ValueError, "fonts.heading_size_delta"):
            bench_theme.validate_theme_data({"name": "Head", "fonts": {"heading_size_delta": 9}})

    def test_button_token_extensions(self):
        spec = bench_theme.validate_theme_data({"name": "Btn", "buttons": {
            "cursor": "watch", "font_size_delta": 1, "disabled_fg": "#999999",
            "highlight_width": 3, "primary_bg": "#111111", "primary_fg": "#222222",
            "danger_bg": "#333333", "danger_fg": "#444444"}})
        self.assertEqual(spec.buttons.cursor, "watch")
        self.assertEqual(spec.buttons.primary_bg, "#111111")
        self.assertEqual(spec.buttons.danger_fg, "#444444")
        for buttons, message in (({"cursor": "laser"}, "buttons.cursor"),
                                 ({"font_size_delta": 9}, "buttons.font_size_delta"),
                                 ({"highlight_width": True}, "buttons.highlight_width"),
                                 ({"primary_bg": "red"}, "buttons.primary_bg")):
            with self.subTest(buttons=buttons):
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.validate_theme_data({"name": "Btn", "buttons": buttons})

    def test_background_adjustment_tokens(self):
        spec = bench_theme.validate_theme_data({"name": "Adj", "background": {
            "image": "a.png", "brightness": 0.5, "contrast": 1.2, "saturation": 0.0,
            "scale": 150, "flip": "both", "rotation": 90}})
        bg = spec.background
        self.assertEqual((bg.brightness, bg.saturation, bg.scale, bg.flip, bg.rotation),
                         (0.5, 0.0, 150, "both", 90))
        for background, message in (
                ({"brightness": 3}, "background.brightness"),
                ({"contrast": -1}, "background.contrast"),
                ({"scale": 9}, "background.scale"),
                ({"flip": "diagonal"}, "background.flip"),
                ({"rotation": 45}, "background.rotation")):
            with self.subTest(background=background):
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.validate_theme_data({"name": "Adj", "background": background})

    def test_gradient_token_and_content_exclusivity(self):
        spec = bench_theme.validate_theme_data({"name": "Grad", "background": {
            "gradient": {"colors": ["#000", "#FFFFFF", "#123456"], "angle": 90}}})
        self.assertEqual(spec.background.gradient.colors, ("#000000", "#ffffff", "#123456"))
        self.assertEqual(spec.background.gradient.angle, 90.0)
        with self.assertRaisesRegex(ValueError, "either image or gradient"):
            bench_theme.validate_theme_data({"name": "Grad", "background": {
                "image": "a.png", "gradient": {"colors": ["#000000", "#ffffff"]}}})
        with self.assertRaisesRegex(ValueError, "colors"):
            bench_theme.validate_theme_data({"name": "Grad", "background": {
                "gradient": {"colors": ["#000000"]}}})

    def test_background_layers_stack(self):
        spec = bench_theme.validate_theme_data({"name": "Stack", "background_layers": [
            {"gradient": {"colors": ["#111111", "#222222"]}},
            {"image": "dot.png", "mode": "native", "opacity": 0.5}]})
        self.assertEqual(len(spec.layers), 2)
        self.assertEqual(spec.background, spec.layers[0])
        self.assertIsNotNone(spec.layers[0].gradient)
        self.assertEqual(spec.layers[1].image, "dot.png")
        with self.assertRaisesRegex(ValueError, "background_layers"):
            bench_theme.validate_theme_data({"name": "Stack", "background_layers": [{}] * 7})
        with self.assertRaisesRegex(ValueError, "background_layers"):
            bench_theme.validate_theme_data({"name": "Stack", "background_layers": {"image": "a.png"}})

    def test_borders_scrollbars_logo_tokens(self):
        spec = bench_theme.validate_theme_data({"name": "Chrome",
            "borders": {"width": 2, "color": "#FF0000", "relief": "groove"},
            "scrollbars": {"width": 14, "arrow_color": "#00FF00"},
            "logo": {"image": "mark.png", "opacity": 0.5}})
        self.assertEqual(spec.borders, bench_theme.BorderTokens(width=2, color="#ff0000", relief="groove"))
        self.assertEqual(spec.scrollbars.width, 14)
        self.assertEqual(spec.logo.image, "mark.png")
        for override, message in (
                ({"borders": {"relief": "chunky"}}, "borders.relief"),
                ({"borders": {"width": True}}, "borders.width"),
                ({"scrollbars": {"width": 99}}, "scrollbars.width"),
                ({"logo": {"opacity": 2}}, "logo.opacity")):
            with self.subTest(override=override):
                data = {"name": "Chrome"}
                data.update(override)
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.validate_theme_data(data)

    def test_rich_theme_round_trip(self):
        spec = bench_theme.validate_theme_data({
            "name": "Rich", "slug": "rich", "description": "Full", "author": "Tester",
            "palette": {"bg": "#010203"}, "fonts": {"heading_family": "Georgia"},
            "buttons": {"cursor": "watch", "primary_bg": "#111111"},
            "borders": {"width": 2}, "scrollbars": {"arrow_color": "#00ff00"},
            "logo": {"image": "m.png"},
            "background_layers": [
                {"gradient": {"colors": ["#111111", "#222222"], "angle": 45}},
                {"image": "dot.png", "flip": "vertical", "rotation": 180, "scale": 120}]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rich.json"
            bench_theme.save_theme_file(path, spec)
            loaded = bench_theme.load_theme_file(path, bench_theme.lunar_dark_defaults())
        self.assertEqual(loaded, spec)


class CustomThemeFileTests(unittest.TestCase):
    def test_suggest_and_validate_slug(self):
        self.assertEqual(bench_theme.suggest_slug("My Cool Theme! 2026"), "my-cool-theme-2026")
        self.assertEqual(bench_theme.validate_slug("  abc-1 "), "abc-1")
        for bad in ("Bad Slug", "-leading", "a_b", "", "a" * 41, 7, None):
            with self.subTest(slug=bad):
                with self.assertRaisesRegex(ValueError, "slug"):
                    bench_theme.validate_slug(bad)
        with self.assertRaisesRegex(ValueError, "name"):
            bench_theme.suggest_slug("!!!")
        with self.assertRaisesRegex(ValueError, "name"):
            bench_theme.suggest_slug(None)

    def test_theme_file_path_rejects_traversal(self):
        self.assertEqual(bench_theme.theme_file_path("/data", "my-theme"),
                         Path("/data/themes/my-theme.json"))
        for bad in ("../evil", "a/b", "..", "a\\b"):
            with self.subTest(slug=bad):
                with self.assertRaisesRegex(ValueError, "slug"):
                    bench_theme.theme_file_path("/data", bad)

    def test_create_custom_theme_writes_valid_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            defaults = desk.builtin_defaults("Vice City Nights")
            spec, path = bench_theme.create_custom_theme(
                root, "Vice Kid", "", extends="Vice City Nights", defaults=defaults)
            self.assertEqual(spec.slug, "vice-kid")
            self.assertEqual(path, root / "themes" / "vice-kid.json")
            self.assertEqual(spec.extends, "Vice City Nights")
            self.assertEqual(spec.palette["bg"], THEMES["Vice City Nights"].palette.bg)
            loaded = bench_theme.load_theme_file(path, defaults)
            # Hex colors normalize on reload; identity fields round-trip.
            self.assertEqual((loaded.name, loaded.slug, loaded.extends, loaded.palette["bg"]),
                             (spec.name, spec.slug, spec.extends,
                              THEMES["Vice City Nights"].palette.bg.lower()))
            self.assertEqual(loaded.layout, spec.layout)
            with self.assertRaisesRegex(ValueError, "already exists"):
                bench_theme.create_custom_theme(root, "Vice Kid", "", extends="Vice City Nights",
                                                defaults=defaults)
            with self.assertRaisesRegex(ValueError, "slug"):
                bench_theme.create_custom_theme(root, "X", "Bad Slug")
            with self.assertRaisesRegex(ValueError, "name"):
                bench_theme.create_custom_theme(root, "  ", "blank-name")

    def test_delete_custom_theme_only_removes_its_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, first = bench_theme.create_custom_theme(root, "First", "first")
            _, second = bench_theme.create_custom_theme(root, "Second", "second")
            self.assertEqual(bench_theme.delete_custom_theme(root, "first"), first)
            self.assertFalse(first.exists())
            self.assertTrue(second.exists())
            with self.assertRaises(FileNotFoundError):
                bench_theme.delete_custom_theme(root, "first")
            with self.assertRaisesRegex(ValueError, "slug"):
                bench_theme.delete_custom_theme(root, "Lunar Dark")
            with self.assertRaisesRegex(ValueError, "slug"):
                bench_theme.delete_custom_theme(root, "../second")
            self.assertTrue(second.exists())

    def test_parse_background_form(self):
        self.assertEqual(
            bench_theme.parse_background_form(" wall.png ", "12", "-4", "se", "cover", "0.85"),
            {"image": "wall.png", "x": 12, "y": -4, "anchor": "se",
             "mode": "cover", "opacity": 0.85})
        self.assertEqual(
            bench_theme.parse_background_form("", 5, 6, "nw", "native", 0.5),
            {"image": None, "x": 5, "y": 6, "anchor": "nw", "mode": "native", "opacity": 0.5})
        cases = [
            (("a.png", "1.5", "0", "nw", "native", "0.5"), "background.x"),
            (("a.png", "0", "abc", "nw", "native", "0.5"), "background.y"),
            (("a.png", True, "0", "nw", "native", "0.5"), "background.x"),
            (("a.png", "0", "0", "nw", "native", "2"), "background.opacity"),
            (("a.png", "0", "0", "nw", "native", True), "background.opacity"),
            (("a.png", "0", "0", "middle", "native", "0.5"), "background.anchor"),
            (("a.png", "0", "0", "nw", "zoom", "0.5"), "background.mode"),
            ((7, "0", "0", "nw", "native", "0.5"), "background.image"),
        ]
        for args, message in cases:
            with self.subTest(args=args):
                with self.assertRaisesRegex(ValueError, message):
                    bench_theme.parse_background_form(*args)

    def write_raw(self, root, payload, filename):
        folder = root / "themes"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / filename
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_update_background_preserves_other_sections(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = self.write_raw(root, {
                "name": "Hand", "slug": "hand", "extends": "Vice City Nights",
                "palette": {"accent": "#FF8800"}, "buttons": {"padx": 9},
                "background": {"image": "a.png", "x": 1, "y": 2, "anchor": "center",
                               "mode": "stretch", "opacity": 1.0}}, "hand.json")
            spec, _ = bench_theme.update_custom_theme_background(
                root, "hand",
                {"image": "b.png", "x": 5, "y": 6, "anchor": "nw",
                 "mode": "native", "opacity": 0.5})
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["extends"], "Vice City Nights")
            self.assertEqual(raw["palette"], {"accent": "#FF8800"})
            self.assertEqual(raw["buttons"], {"padx": 9})
            self.assertEqual(
                (raw["background"]["image"], raw["background"]["x"], raw["background"]["y"],
                 raw["background"]["anchor"], raw["background"]["mode"],
                 raw["background"]["opacity"]),
                ("b.png", 5, 6, "nw", "native", 0.5))
            self.assertEqual((spec.background.image, spec.background.x), ("b.png", 5))
            before = path.read_text(encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "background.opacity"):
                bench_theme.update_custom_theme_background(root, "hand", {"opacity": 1.5})
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            with self.assertRaises(FileNotFoundError):
                bench_theme.update_custom_theme_background(root, "missing", {"x": 1})

    def test_update_background_replaces_gradient_and_edits_first_layer(self):
        gradient = {"colors": ["#000000", "#ffffff"], "angle": 0}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = self.write_raw(root, {
                "name": "Grad", "slug": "grad",
                "background": {"gradient": gradient, "opacity": 0.9}}, "grad.json")
            bench_theme.update_custom_theme_background(root, "grad", {"image": "dot.png", "x": 3})
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["background"]["image"], "dot.png")
            self.assertEqual(raw["background"]["x"], 3)
            self.assertNotIn("gradient", raw["background"])
            # Coordinates alone keep an existing gradient layer intact.
            other = self.write_raw(root, {
                "name": "Grad2", "slug": "grad2",
                "background": {"gradient": gradient, "opacity": 0.9}}, "grad2.json")
            spec, _ = bench_theme.update_custom_theme_background(root, "grad2", {"x": 7})
            raw = json.loads(other.read_text(encoding="utf-8"))
            self.assertEqual(raw["background"]["x"], 7)
            self.assertEqual(raw["background"]["gradient"], gradient)
            self.assertIsNotNone(spec.background.gradient)
            # With background_layers, only the first layer is edited.
            layered = self.write_raw(root, {
                "name": "Lay", "slug": "lay",
                "background_layers": [{"gradient": gradient},
                                      {"image": "two.png", "mode": "native"}]}, "lay.json")
            bench_theme.update_custom_theme_background(
                root, "lay", {"image": "one.png", "opacity": 0.4})
            raw = json.loads(layered.read_text(encoding="utf-8"))
            self.assertEqual(raw["background_layers"][0]["image"], "one.png")
            self.assertNotIn("gradient", raw["background_layers"][0])
            self.assertEqual(raw["background_layers"][1], {"image": "two.png", "mode": "native"})


class ContrastTests(unittest.TestCase):
    def test_known_luminance_and_ratios(self):
        self.assertEqual(bench_theme.relative_luminance("#000000"), 0.0)
        self.assertAlmostEqual(bench_theme.relative_luminance("#ffffff"), 1.0, places=9)
        self.assertAlmostEqual(bench_theme.contrast_ratio("#000000", "#ffffff"), 21.0, places=9)
        self.assertAlmostEqual(bench_theme.contrast_ratio("#fff", "#000"), 21.0, places=9)
        self.assertEqual(bench_theme.contrast_ratio("#123456", "#123456"), 1.0)
        ratio = bench_theme.contrast_ratio("#767676", "#ffffff")
        self.assertEqual(ratio, bench_theme.contrast_ratio("#ffffff", "#767676"))
        self.assertAlmostEqual(ratio, 4.54, places=2)
        self.assertAlmostEqual(bench_theme.contrast_ratio("#777777", "#ffffff"), 4.48, places=2)
        for bad in ("red", "#12345", 12, None):
            with self.subTest(color=bad):
                with self.assertRaises(ValueError):
                    bench_theme.contrast_ratio(bad, "#ffffff")

    def test_builtin_palettes_have_no_contrast_warnings(self):
        for name in THEMES:
            with self.subTest(theme=name):
                defaults = desk.builtin_defaults(name)
                self.assertEqual(bench_theme.contrast_warnings(defaults["palette"]), ())
                _spec, warnings = bench_theme.validate_theme_data_with_warnings(
                    {"name": name}, defaults)
                self.assertEqual(warnings, ())

    def test_body_pair_below_target_warns_but_still_loads(self):
        data = {"name": "Warn", "palette": {"muted": "#6d7f92"}}
        spec = bench_theme.validate_theme_data(data)
        self.assertEqual(spec.palette["muted"], "#6d7f92")
        _loaded, warnings = bench_theme.validate_theme_data_with_warnings(data)
        self.assertTrue(any("palette.muted on palette.bg" in text for text in warnings))
        self.assertTrue(all("4.5:1" in text for text in warnings))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "warn.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(bench_theme.load_theme_file(path).slug, "warn")
            _spec, file_warnings = bench_theme.load_theme_file_with_warnings(path)
            self.assertEqual(file_warnings, warnings)

    def test_pairs_below_minimum_are_errors(self):
        cases = [
            ({"text": "#101820"}, "palette.text on palette.bg"),
            ({"action_solid": "#10212a"}, "palette.action_text on palette.action_solid"),
            ({"select": "#edf3f8"}, "palette.text on palette.select"),
            ({"danger": "#263847"}, "palette.danger on palette.button"),
        ]
        for palette, pair in cases:
            with self.subTest(pair=pair):
                data = {"name": "Flat", "palette": palette}
                with self.assertRaises(ValueError) as caught:
                    bench_theme.validate_theme_data(data)
                self.assertIn(pair, str(caught.exception))
                self.assertIn("3.0:1", str(caught.exception))

    def test_error_threshold_boundary_on_white_surfaces(self):
        surfaces = {key: "#ffffff" for key in
                    ("bg", "side", "panel", "field", "alt", "select", "button", "action_solid")}
        base = {**surfaces, "muted": "#767676", "danger": "#000000", "action_text": "#000000"}
        # #949494 on white is 3.03:1: warns for body text, still loads.
        spec, warnings = bench_theme.validate_theme_data_with_warnings(
            {"name": "Edge", "palette": {**base, "text": "#949494"}})
        self.assertEqual(spec.palette["text"], "#949494")
        self.assertTrue(warnings)
        # #959595 on white is 2.99:1: unreadable, an error.
        with self.assertRaisesRegex(ValueError, "contrast"):
            bench_theme.validate_theme_data({"name": "Edge", "palette": {**base, "text": "#959595"}})

    def test_contrast_warnings_helper_thresholds(self):
        self.assertTrue(bench_theme.contrast_warnings({"bg": "#ffffff", "muted": "#777777"}))
        self.assertEqual(bench_theme.contrast_warnings({"bg": "#ffffff", "muted": "#767676"}), ())

    def test_list_custom_themes_skips_unreadable_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "themes"
            folder.mkdir()
            (folder / "warn.json").write_text(json.dumps(
                {"name": "Warn", "slug": "warn", "palette": {"muted": "#6d7f92"}}), encoding="utf-8")
            (folder / "flat.json").write_text(json.dumps(
                {"name": "Flat", "slug": "flat", "palette": {"text": "#101820"}}), encoding="utf-8")
            found = bench_theme.list_custom_themes(root)
        self.assertEqual([slug for slug, _name, _path in found], ["warn"])


class ThemeDiscoveryRobustnessTests(unittest.TestCase):
    def write_raw(self, root, payload, filename):
        folder = root / "themes"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / filename
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_duplicate_slug_first_file_wins_with_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = self.write_raw(root, {"name": "First", "slug": "dup",
                                          "palette": {"bg": "#010203"}}, "aaa.json")
            self.write_raw(root, {"name": "Second", "slug": "dup"}, "bbb.json")
            found, warnings = bench_theme.list_custom_themes_with_warnings(
                root, desk.builtin_defaults())
            self.assertEqual(found, [("dup", "First", first)])
            self.assertTrue(any("duplicate slug" in text for text in warnings["bbb.json"]))

    def test_duplicate_display_name_skipped_with_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_raw(root, {"name": "Twin", "slug": "twin-one"}, "aaa.json")
            self.write_raw(root, {"name": "Twin", "slug": "twin-two"}, "bbb.json")
            found, warnings = bench_theme.list_custom_themes_with_warnings(
                root, desk.builtin_defaults())
            self.assertEqual([(slug, name) for slug, name, _ in found],
                             [("twin-one", "Twin")])
            self.assertTrue(any("duplicate display name" in text
                                for text in warnings["bbb.json"]))

    def test_builtin_name_impostor_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_raw(root, {"name": "Lunar Dark", "slug": "impostor"}, "aaa.json")
            self.write_raw(root, {"name": "lunar dark", "slug": "impostor-2"}, "bbb.json")
            found, warnings = bench_theme.list_custom_themes_with_warnings(
                root, desk.builtin_defaults(), builtin_names=list(THEMES))
            self.assertEqual(found, [])
            self.assertTrue(any("built-in" in text for text in warnings["aaa.json"]))
            self.assertTrue(any("built-in" in text for text in warnings["bbb.json"]))

    def test_oversize_theme_json_rejected_and_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "themes"
            folder.mkdir()
            big = folder / "big.json"
            big.write_text(json.dumps({"name": "Big", "slug": "big"})
                           + " " * (bench_theme.MAX_THEME_FILE_BYTES + 1),
                           encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "size limit"):
                bench_theme.read_theme_data(big)
            found, warnings = bench_theme.list_custom_themes_with_warnings(root)
            self.assertEqual(found, [])
            self.assertTrue(any("size limit" in text for text in warnings["big.json"]))

    def test_create_rejects_duplicate_and_builtin_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bench_theme.create_custom_theme(root, "Taken", "taken-one")
            with self.assertRaisesRegex(ValueError, "already exists"):
                bench_theme.create_custom_theme(root, "Taken", "taken-two")
            with self.assertRaisesRegex(ValueError, "collides with a built-in"):
                bench_theme.create_custom_theme(root, "Lunar Dark", "impostor",
                                                builtin_names=list(THEMES))

    def test_slug_operations_target_file_carrying_the_slug(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mine = self.write_raw(root, {"name": "Mine", "slug": "mine"}, "zzz.json")
            other = self.write_raw(root, {"name": "Other", "slug": "other"}, "mine.json")
            spec, _path = bench_theme.update_custom_theme_background(
                root, "mine", {"x": 3})
            self.assertEqual(spec.background.x, 3)
            self.assertEqual(json.loads(mine.read_text(encoding="utf-8"))["background"]["x"], 3)
            self.assertEqual(bench_theme.delete_custom_theme(root, "mine"), mine)
            self.assertFalse(mine.exists())
            self.assertTrue(other.exists())


class DeskDiscoveryRobustnessTests(unittest.TestCase):
    def setUp(self):
        self.saved_themes = dict(desk.CUSTOM_THEMES)
        self.saved_names = dict(desk.CUSTOM_NAMES)
        self.saved_warnings = dict(desk.CUSTOM_THEME_WARNINGS)
        desk.CUSTOM_THEMES.clear()
        desk.CUSTOM_NAMES.clear()
        desk.CUSTOM_THEME_WARNINGS.clear()

    def tearDown(self):
        desk.CUSTOM_THEMES.clear()
        desk.CUSTOM_THEMES.update(self.saved_themes)
        desk.CUSTOM_NAMES.clear()
        desk.CUSTOM_NAMES.update(self.saved_names)
        desk.CUSTOM_THEME_WARNINGS.clear()
        desk.CUSTOM_THEME_WARNINGS.update(self.saved_warnings)

    def write_theme(self, root, payload, filename="mine.json"):
        folder = root / "themes"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_text(json.dumps(payload), encoding="utf-8")

    def test_discovery_skips_collisions_and_records_warnings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, {"name": "Dup One", "slug": "dup",
                                    "palette": {"bg": "#010203"}}, "aaa.json")
            self.write_theme(root, {"name": "Dup Two", "slug": "dup"}, "bbb.json")
            self.write_theme(root, {"name": "Twin", "slug": "named-one"}, "ccc.json")
            self.write_theme(root, {"name": "Twin", "slug": "named-two"}, "ddd.json")
            self.write_theme(root, {"name": "Lunar Dark", "slug": "impostor"}, "eee.json")
            self.write_theme(root, {"name": "Good", "slug": "good"}, "fff.json")
            desk.discover_custom_themes(root)
            self.assertEqual(sorted(desk.CUSTOM_THEMES), ["dup", "good", "named-one"])
            self.assertEqual(desk.resolve_theme("custom:dup").palette.bg, "#010203")
            self.assertTrue(any("duplicate slug" in text
                                for text in desk.custom_theme_warnings("dup")))
            self.assertTrue(any("duplicate display name" in text
                                for text in desk.custom_theme_warnings("named-two")))
            self.assertTrue(any("built-in" in text
                                for text in desk.custom_theme_warnings("impostor")))
            picker = desk.theme_picker_values()
            self.assertEqual(picker.count("Lunar Dark"), 1)
            self.assertEqual(len(picker), len(set(picker)))
            self.assertEqual(desk.theme_stored("Lunar Dark"), "Lunar Dark")
            self.assertEqual(desk.theme_stored("Dup One"), "custom:dup")

    def test_discovery_skips_oversize_theme_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "themes"
            folder.mkdir()
            (folder / "big.json").write_text(
                json.dumps({"name": "Big", "slug": "big"})
                + " " * (bench_theme.MAX_THEME_FILE_BYTES + 1), encoding="utf-8")
            (folder / "good.json").write_text(
                json.dumps({"name": "Good", "slug": "good"}), encoding="utf-8")
            desk.discover_custom_themes(root)
            self.assertEqual(list(desk.CUSTOM_THEMES), ["good"])

    def test_deep_extends_chain_skips_beyond_depth_without_recursion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for index in range(200):
                payload = {"name": f"Chain {index}", "slug": f"t{index:03d}"}
                if index:
                    payload["extends"] = f"custom:t{index - 1:03d}"
                self.write_theme(root, payload, f"t{index:03d}.json")
            desk.discover_custom_themes(root)  # must not raise RecursionError
            self.assertIn("t000", desk.CUSTOM_THEMES)
            self.assertIn("t010", desk.CUSTOM_THEMES)
            self.assertNotIn("t011", desk.CUSTOM_THEMES)
            self.assertNotIn("t199", desk.CUSTOM_THEMES)
            self.assertTrue(any("deeper" in text
                                for text in desk.custom_theme_warnings("t011")))

    def test_picker_labels_disambiguate_collisions(self):
        for slug, name in (("alpha", "Twin"), ("beta", "Twin"), ("gamma", "Lunar Dark")):
            desk.CUSTOM_THEMES[slug] = THEMES[DEFAULT_THEME]
            desk.CUSTOM_NAMES[slug] = name
        self.assertEqual(desk.theme_display("custom:alpha"), "Twin (alpha)")
        self.assertEqual(desk.theme_display("custom:beta"), "Twin (beta)")
        self.assertEqual(desk.theme_display("custom:gamma"), "Lunar Dark (gamma)")
        self.assertEqual(desk.theme_stored("Twin (alpha)"), "custom:alpha")
        self.assertEqual(desk.theme_stored("Twin (beta)"), "custom:beta")
        self.assertEqual(desk.theme_stored("Lunar Dark (gamma)"), "custom:gamma")
        self.assertEqual(desk.theme_stored("Lunar Dark"), "Lunar Dark")
        picker = desk.theme_picker_values()
        self.assertEqual(len(picker), len(set(picker)))

    def test_settings_selection_targets_exact_slug(self):
        class FakeVar:
            def __init__(self, value=""):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        for slug, name in (("alpha", "Twin"), ("beta", "Twin")):
            desk.CUSTOM_THEMES[slug] = THEMES[DEFAULT_THEME]
            desk.CUSTOM_NAMES[slug] = name
        studio = object.__new__(desk.Studio)
        studio.state = {}
        studio._custom_theme_combo = None
        studio._overlay_widgets = []
        studio._custom_theme_choice = FakeVar("Twin (beta)")
        studio._custom_theme_warning_text = FakeVar()
        for name in ("_overlay_image", "_overlay_x", "_overlay_y",
                     "_overlay_anchor", "_overlay_mode", "_overlay_opacity"):
            setattr(studio, name, FakeVar())
        self.assertEqual(studio._selected_custom_slug(), "beta")
        studio._refresh_custom_theme_controls(select_slug="alpha")
        self.assertEqual(studio._custom_theme_choice.get(), "Twin (alpha)")
        self.assertEqual(studio._selected_custom_slug(), "alpha")

    def test_create_rejects_builtin_and_duplicate_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "collides with a built-in"):
                desk.create_custom_theme(root, "Lunar Dark", "", "Lunar Dark")
            desk.create_custom_theme(root, "Mine", "mine", "Lunar Dark")
            with self.assertRaisesRegex(ValueError, "already exists"):
                desk.create_custom_theme(root, "Mine", "mine-2", "Lunar Dark")

    def test_delete_by_slug_removes_file_carrying_the_slug(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_theme(root, {"name": "Mine", "slug": "mine"}, "zzz.json")
            self.write_theme(root, {"name": "Other", "slug": "other"}, "mine.json")
            desk.discover_custom_themes(root)
            desk.delete_custom_theme(root, "mine")
            self.assertFalse((root / "themes" / "zzz.json").exists())
            self.assertTrue((root / "themes" / "mine.json").exists())
            self.assertEqual(sorted(desk.CUSTOM_THEMES), ["other"])


class ThemeImageCapTests(unittest.TestCase):
    def tiny_png(self, directory, size=(20, 20)):
        path = Path(directory) / "dot.png"
        desk.PilImage.new("RGBA", size, (255, 0, 0, 255)).save(path)
        return path

    def test_stat_size_cap_falls_back_before_decode(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = self.tiny_png(directory)
            themes = Path(directory) / "themes"
            themes.mkdir()
            self.tiny_png(themes)
            background = bench_theme.BackgroundTokens(image="dot.png", mode="native")
            with mock.patch.object(desk, "MAX_THEME_IMAGE_BYTES", 10):
                self.assertIsNone(desk._load_capped_image(path, desk.MAX_OVERLAY_SIZE))
                self.assertIsNone(desk._overlay_pil_image(background, path, (10, 10), "#000000"))
                # An oversize layer is skipped; other layers still draw.
                gradient = bench_theme.BackgroundTokens(
                    gradient=bench_theme.GradientTokens(colors=("#000000", "#ffffff"), angle=0.0))
                stacked = desk._overlay_layers_image((gradient, background),
                                                     directory, (20, 10), "#101820")
                # Green channel proves the gradient (not the red dot) drew.
                self.assertGreater(stacked.getpixel((19, 5))[1], 200)

    def test_pixel_cap_falls_back_before_decode(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = self.tiny_png(directory, size=(20, 20))
            background = bench_theme.BackgroundTokens(image="dot.png", mode="native")
            with mock.patch.object(desk, "MAX_IMAGE_PIXELS", 100):
                self.assertIsNone(desk._load_capped_image(path, desk.MAX_OVERLAY_SIZE))
                self.assertIsNone(desk._overlay_pil_image(background, path, (10, 10), "#000000"))
            self.assertIsNotNone(desk._load_capped_image(path, desk.MAX_OVERLAY_SIZE))

    def test_huge_header_png_rejected_without_a_big_file(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

        ihdr = struct.pack(">IIBBBBB", 8000, 8000, 8, 2, 0, 0, 0)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "huge.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                             + chunk(b"IEND", b""))
            self.assertLess(path.stat().st_size, 200)
            self.assertIsNone(desk._load_capped_image(path, desk.MAX_OVERLAY_SIZE))

    def test_truncated_image_falls_back(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = self.tiny_png(directory)
            raw = path.read_bytes()
            path.write_bytes(raw[:len(raw) // 2])
            background = bench_theme.BackgroundTokens(image="dot.png", mode="native")
            self.assertIsNone(desk._overlay_pil_image(background, path, (10, 10), "#000000"))

    def test_tiny_image_loads_and_logo_obeys_the_byte_cap(self):
        if desk.PilImage is None:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as directory:
            path = self.tiny_png(directory)
            loaded = desk._load_capped_image(path, (4, 4))
            self.assertEqual((loaded.size, loaded.mode), ((20, 20), "RGBA"))
            studio = object.__new__(desk.Studio)
            studio.theme = SimpleNamespace(
                layout=SimpleNamespace(logo_size=140),
                logo=bench_theme.LogoTokens(image=str(path)))
            with mock.patch.object(desk, "MAX_THEME_IMAGE_BYTES", 10):
                self.assertIsNone(studio._custom_logo())


if __name__ == "__main__":
    unittest.main()
