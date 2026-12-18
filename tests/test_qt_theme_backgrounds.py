"""Qt theme background tests: layered rendering and the custom logo.

Gradient/image layers render through ``studio_qt.theme.render_background``
(the Qt counterpart of the Tk ThemeOverlay): gradient fills, cover /
stretch / tile / native image modes, opacity blending, silent fallback
for unreadable images, the shipped Lunar/Vice artwork layers, and the
MainWindow background label plus sidebar logo override. Temp PNGs are
drawn with QPixmap fills, so no external assets are needed beyond the
repo's own ``assets/lunar-orbit.png`` for the built-in layer test.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_core as core
from studio_qt import theme as qt_theme

try:
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication

    from studio_qt.app import MainWindow

    HAS_QT = True
except ImportError:
    HAS_QT = False


def solid_png(path, width, height, color):
    """Write a solid-color PNG at ``path`` (dirs created)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor(color))
    if not pixmap.save(str(path), "PNG"):
        raise AssertionError(f"could not write test PNG {path}")
    return path


def two_tone_png(path, width, height, left, right):
    """Write a PNG whose left half is one color, right half another."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor(left))
    from PySide6.QtGui import QPainter

    painter = QPainter(pixmap)
    painter.fillRect(width // 2, 0, width - width // 2, height, QColor(right))
    painter.end()
    if not pixmap.save(str(path), "PNG"):
        raise AssertionError(f"could not write test PNG {path}")
    return path


def resolved_with_layers(layers):
    return {
        "display_name": "Test",
        "palette": {},
        "layout": {},
        "tokens": {
            "background_layers": layers,
            "background": {},
            "logo": {"image": None, "opacity": 1.0},
        },
    }


def pixel(pixmap, x, y):
    return pixmap.toImage().pixelColor(x, y)


class BuiltinAssetTests(unittest.TestCase):
    def test_builtin_background_assets(self):
        vice = qt_theme.builtin_background_assets("Vice City Nights")
        self.assertEqual(len(vice), 1)
        self.assertTrue(vice[0]["image"].endswith("assets/lunar-orbit.png"))
        self.assertEqual(vice[0]["opacity"], 0.5)
        self.assertEqual(vice[0]["mode"], "cover")
        lunar = qt_theme.builtin_background_assets("Lunar Studio")
        self.assertEqual(lunar[0]["opacity"], 0.35)
        self.assertEqual(qt_theme.builtin_background_assets("Lunar Dark"), [])
        self.assertEqual(qt_theme.builtin_background_assets("Crimson Macabre"), [])
        self.assertEqual(qt_theme.builtin_background_assets("nope"), [])

    def test_resolve_injects_assets_only_for_lunar_and_vice(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            for name, opacity in (("Vice City Nights", 0.5), ("Lunar Studio", 0.35)):
                with self.subTest(theme=name):
                    layers = qt_theme.resolve_theme(name, data_dir)["tokens"]["background_layers"]
                    self.assertEqual(len(layers), 1)
                    self.assertEqual(layers[0]["opacity"], opacity)
                    self.assertTrue(Path(layers[0]["image"]).is_file())
            for name in ("Lunar Dark", "Crimson Macabre"):
                with self.subTest(theme=name):
                    resolved = qt_theme.resolve_theme(name, data_dir)
                    self.assertEqual(resolved["tokens"]["background_layers"], [])


class StylesheetBackgroundTests(unittest.TestCase):
    def test_qwidget_has_no_background_color(self):
        resolved = qt_theme.resolve_theme("Vice City Nights", Path(tempfile.gettempdir()))
        qss = qt_theme.stylesheet(resolved["palette"], resolved["layout"])
        self.assertNotIn("QWidget { background-color", qss)
        self.assertIn("QMainWindow", qss)
        self.assertIn("CentralHost", qss)
        self.assertIn("#150A2E", qss)


@unittest.skipUnless(HAS_QT, "PySide6 is not installed")
class RenderBackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_gradient_size_exact_and_endpoints(self):
        layers = [{
            "gradient": {"colors": ["#14100e", "#2a2019", "#3d2c1e"], "angle": 45},
            "opacity": 1.0,
        }]
        pixmap = qt_theme.render_background(resolved_with_layers(layers), (200, 120), ".")
        self.assertIsNotNone(pixmap)
        self.assertFalse(pixmap.isNull())
        self.assertEqual((pixmap.width(), pixmap.height()), (200, 120))
        first = pixel(pixmap, 0, 0)
        last = pixel(pixmap, 199, 119)
        for got, want in zip(first.getRgb(), (0x14, 0x10, 0x0E, 255)):
            self.assertLessEqual(abs(got - want), 12)
        for got, want in zip(last.getRgb(), (0x3D, 0x2C, 0x1E, 255)):
            self.assertLessEqual(abs(got - want), 12)

    def test_cover_image_pixel_is_blended(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            solid_png(data_dir / "themes" / "solid.png", 20, 10, "#28c840")
            for opacity, want_alpha in ((1.0, 255), (0.6, 153)):
                with self.subTest(opacity=opacity):
                    layers = [{"image": "solid.png", "mode": "cover", "opacity": opacity}]
                    pixmap = qt_theme.render_background(
                        resolved_with_layers(layers), (120, 80), data_dir)
                    self.assertIsNotNone(pixmap)
                    corner = pixel(pixmap, 0, 0)
                    self.assertEqual(corner.getRgb()[:3], (0x28, 0xC8, 0x40))
                    self.assertLessEqual(abs(corner.alpha() - want_alpha), 3)

    def test_midnight_grill_layers(self):
        """The user-guide example: gradient under a cover photo at 0.6."""
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            solid_png(data_dir / "themes" / "grill.png", 30, 20, "#c86428")
            layers = [
                {"gradient": {"colors": ["#14100e", "#2a2019", "#3d2c1e"], "angle": 45},
                 "opacity": 1.0},
                {"image": "grill.png", "x": 0, "y": 0, "anchor": "center",
                 "mode": "cover", "opacity": 0.6},
            ]
            pixmap = qt_theme.render_background(resolved_with_layers(layers), (160, 100), data_dir)
            self.assertIsNotNone(pixmap)
            corner = pixel(pixmap, 2, 2)
            self.assertEqual(corner.alpha(), 255)
            red, green, blue = corner.getRgb()[:3]
            self.assertGreater(red, 90)
            self.assertGreater(red, green)
            self.assertGreater(green, blue)

    def test_unknown_image_falls_back_without_exception(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            layers = [{"image": "missing.png", "mode": "cover", "opacity": 1.0}]
            self.assertIsNone(
                qt_theme.render_background(resolved_with_layers(layers), (50, 40), data_dir))
            mixed = layers + [{
                "gradient": {"colors": ["#101820", "#83d6f4"], "angle": 0},
                "opacity": 1.0,
            }]
            pixmap = qt_theme.render_background(resolved_with_layers(mixed), (50, 40), data_dir)
            self.assertIsNotNone(pixmap)
            # Qt rounds gradient interpolation, so allow a few units of slack.
            for got, want in zip(pixel(pixmap, 0, 0).getRgb()[:3], (0x10, 0x18, 0x20)):
                self.assertLessEqual(abs(got - want), 4)

    def test_modes_and_flip(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            solid_png(data_dir / "themes" / "dot.png", 8, 8, "#ff0000")
            cases = {
                "stretch": {"image": "dot.png", "mode": "stretch", "opacity": 1.0},
                "tile": {"image": "dot.png", "mode": "tile", "opacity": 1.0},
            }
            for mode, layer in cases.items():
                with self.subTest(mode=mode):
                    pixmap = qt_theme.render_background(
                        resolved_with_layers([layer]), (64, 48), data_dir)
                    self.assertIsNotNone(pixmap)
                    self.assertEqual(pixel(pixmap, 63, 47).getRgb(), (255, 0, 0, 255))
            native = {"image": "dot.png", "mode": "native", "anchor": "nw",
                      "x": 0, "y": 0, "opacity": 1.0}
            pixmap = qt_theme.render_background(resolved_with_layers([native]), (64, 48), data_dir)
            self.assertEqual(pixel(pixmap, 0, 0).getRgb(), (255, 0, 0, 255))
            self.assertEqual(pixel(pixmap, 40, 30).alpha(), 0)
            anchored = dict(native, anchor="se", x=64, y=48)
            pixmap = qt_theme.render_background(
                resolved_with_layers([anchored]), (64, 48), data_dir)
            self.assertEqual(pixel(pixmap, 63, 47).getRgb(), (255, 0, 0, 255))
            self.assertEqual(pixel(pixmap, 40, 30).alpha(), 0)
            two_tone_png(data_dir / "themes" / "duo.png", 40, 10, "#ff0000", "#0000ff")
            flipped = {"image": "duo.png", "mode": "native", "anchor": "nw",
                       "x": 0, "y": 0, "flip": "horizontal", "opacity": 1.0}
            pixmap = qt_theme.render_background(
                resolved_with_layers([flipped]), (40, 10), data_dir)
            self.assertEqual(pixel(pixmap, 2, 5).getRgb(), (0, 0, 255, 255))
            self.assertEqual(pixel(pixmap, 37, 5).getRgb(), (255, 0, 0, 255))

    def test_no_layers_bad_size_and_builtin_render(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            dark = qt_theme.resolve_theme("Lunar Dark", data_dir)
            self.assertIsNone(qt_theme.render_background(dark, (100, 80), data_dir))
            self.assertIsNone(qt_theme.render_background(None, (100, 80), data_dir))
            vice = qt_theme.resolve_theme("Vice City Nights", data_dir)
            self.assertIsNone(qt_theme.render_background(vice, (0, 80), data_dir))
            pixmap = qt_theme.render_background(vice, (320, 200), data_dir)
            self.assertIsNotNone(pixmap)
            self.assertEqual((pixmap.width(), pixmap.height()), (320, 200))
            center = pixel(pixmap, 160, 100)
            self.assertGreater(center.alpha(), 90)
            self.assertLess(center.alpha(), 170)


def seed_state(data_dir):
    data_dir.mkdir(parents=True, exist_ok=True)
    state = {"active": 0, "theme": "Lunar Dark", "projects": [{"name": "Demo Project"}]}
    core.write_json(data_dir / "projects.json", state)
    return state


def write_theme_file(data_dir, slug, payload):
    themes = data_dir / "themes"
    themes.mkdir(parents=True, exist_ok=True)
    (themes / f"{slug}.json").write_text(json.dumps(payload), encoding="utf-8")


@unittest.skipUnless(HAS_QT, "PySide6 is not installed")
class MainWindowBackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self, directory):
        data_dir = Path(directory)
        seed_state(data_dir)
        patcher = mock.patch.object(core, "DATA", data_dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        window = MainWindow()
        self.addCleanup(window.close)
        return window, data_dir

    def test_vice_background_label_after_resize(self):
        with tempfile.TemporaryDirectory() as directory:
            window, _data_dir = self.make_window(directory)
            window.resize(1100, 760)
            window.show()
            self.app.processEvents()
            window.apply_theme("Vice City Nights")
            window.resize(1100, 760)
            self.app.processEvents()
            self.assertEqual(window.central_widget.objectName(), "CentralHost")
            label = window._background_label
            self.assertEqual(label.objectName(), "ThemeBackground")
            pixmap = label.pixmap()
            self.assertIsNotNone(pixmap)
            self.assertFalse(pixmap.isNull())
            self.assertEqual((pixmap.width(), pixmap.height()),
                             (window.central_widget.width(), window.central_widget.height()))

    def test_custom_logo_overrides_sidebar_logo(self):
        with tempfile.TemporaryDirectory() as directory:
            window, data_dir = self.make_window(directory)
            solid_png(data_dir / "themes" / "mark.png", 64, 64, "#00c800")
            write_theme_file(data_dir, "logo-theme", {
                "version": 2,
                "name": "Logo Theme",
                "slug": "logo-theme",
                "extends": "Lunar Dark",
                "logo": {"image": "mark.png", "opacity": 0.5},
            })
            before = window._logo_label.pixmap()
            self.assertIsNotNone(before)
            self.assertFalse(before.isNull())
            window.apply_theme("custom:logo-theme")
            self.app.processEvents()
            pixmap = window._logo_label.pixmap()
            self.assertIsNotNone(pixmap)
            self.assertFalse(pixmap.isNull())
            self.assertNotEqual(pixmap.cacheKey(), before.cacheKey())
            self.assertEqual((pixmap.width(), pixmap.height()), (140, 140))
            center = pixel(pixmap, 70, 70)
            self.assertLess(center.red(), 80)
            self.assertGreater(center.green(), 150)
            self.assertGreater(center.alpha(), 90)
            self.assertLess(center.alpha(), 170)

    def test_midnight_grill_theme_file_background(self):
        with tempfile.TemporaryDirectory() as directory:
            window, data_dir = self.make_window(directory)
            solid_png(data_dir / "themes" / "grill.png", 30, 20, "#c86428")
            write_theme_file(data_dir, "midnight-grill", {
                "version": 2,
                "name": "Midnight Grill",
                "slug": "midnight-grill",
                "extends": "Vice City Nights",
                "palette": {"bg": "#14100e", "accent": "#ffb454", "text": "#f5ead9"},
                "background_layers": [
                    {"gradient": {"colors": ["#14100e", "#2a2019", "#3d2c1e"], "angle": 45},
                     "opacity": 1.0},
                    {"image": "grill.png", "x": 0, "y": 0, "anchor": "center",
                     "mode": "cover", "opacity": 0.6},
                ],
            })
            window.resize(1000, 700)
            window.show()
            self.app.processEvents()
            window.apply_theme("custom:midnight-grill")
            self.app.processEvents()
            pixmap = window._background_label.pixmap()
            self.assertIsNotNone(pixmap)
            self.assertFalse(pixmap.isNull())
            corner = pixel(pixmap, 2, 2)
            self.assertGreater(corner.red(), 80)
            self.assertGreater(corner.red(), corner.green())


if __name__ == "__main__":
    unittest.main()

