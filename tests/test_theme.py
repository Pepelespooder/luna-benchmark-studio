"""Focused tests for the file-based custom theme system.

Covers the Tk-free schema layer in `bench_theme` (inheritance,
validation, overlay coordinate clamping) and the `benchdesk`
integration points that need no window: custom-theme discovery,
stored/display name resolution, and unknown-slug fallback.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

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
        spec = bench_theme.validate_theme_data({"name": "Short", "palette": {"bg": "#AbC"}})
        self.assertEqual(spec.palette["bg"], "#aabbcc")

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
        desk.CUSTOM_THEMES.clear()
        desk.CUSTOM_NAMES.clear()

    def tearDown(self):
        desk.CUSTOM_THEMES.clear()
        desk.CUSTOM_THEMES.update(self.saved_themes)
        desk.CUSTOM_NAMES.clear()
        desk.CUSTOM_NAMES.update(self.saved_names)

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


if __name__ == "__main__":
    unittest.main()
