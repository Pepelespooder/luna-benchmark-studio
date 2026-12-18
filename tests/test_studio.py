"""Unit tests and Power-of-10 static checks for Benchmark Studio."""
import ast
import email.message
import hashlib
import io
import json
import os
import queue
import subprocess
import sys
import tempfile
import zipfile
import unittest
import urllib.error
import urllib.request
import warnings
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_core as core
import bench_versions
from bench_art import Image as ArtImage, fade_opacity, grade_lunar_orbit
from bench_nebula import nebula_backdrop, nebula_glass, nebula_sky, nebula_slice
import tkinter as tk
from tkinter import ttk

from benchdesk import (DEFAULT_THEME, THEMES, SidebarDropdown, Studio,
                       fit_combobox_popdown, fit_sidebar_menu, gate_strip_tag,
                       theme_name)


def import_bundled_kit(temp_root):
    with mock.patch.object(core, "DATA", temp_root):
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*is_reserved.*", category=DeprecationWarning)
            # These tests exercise actiVIty-kit machinery directly, so keep
            # mode="activity" on every platform. The import_kit default
            # (keep_activity=WINDOWS) downgrades the kit to "custom" on
            # Linux, which would skip the activity branches under test.
            return core.import_kit(core.BUNDLE, "Bundled", keep_activity=True)


class FakeResponse:
    def __init__(self, payload_bytes):
        self._stream = io.BytesIO(payload_bytes)

    def read(self, amt=-1):
        return self._stream.read(amt)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class StudioTests(unittest.TestCase):
    def test_staged_activity_setup_includes_fair_presets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "builds").mkdir()
            (root / "builds" / "catalog.txt").touch()
            with mock.patch.object(core, "configure_activity"):
                stage = core.stage_activity_build_setup({}, root, root)
            for member in ("switches.json", "cuts.json", "profiles/series-s.ini", "profiles/series-x.ini"):
                self.assertTrue((stage / "fair" / member).is_file(), member)

    def test_larp_build_registers_in_the_imported_pass_kit(self):
        row = ["dagorhir", "Dagorhir", "https://github.com/dagorhir-larpiest/dagorhir", "v0.4.1", "NVIDIA", "auto"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "kit"
            work = Path(directory) / "work"
            template = root / "builds" / "_template"
            template.mkdir(parents=True)
            core.write_json(template / "runner.json", {"env": {"{P}_CACHE_DIR": "{kit}\\cache\\{build}"}})
            (root / "scripts").mkdir()
            (root / "lib").mkdir()
            (root / "lib" / "kit.ps1").touch()
            (root / "scripts" / "setup.ps1").write_text("it benches VIctory-family builds only", encoding="utf-8")
            (root / "builds" / "catalog.txt").write_text("|".join(row), encoding="utf-8")
            (root / "queue.txt").write_text("mothercore|builds/mothercore/runner.json|mothercore||1|2400\n", encoding="utf-8")
            (work / "build-info").mkdir(parents=True)
            exe = work / "dagorhir-run" / "dagorhir.exe"
            exe.parent.mkdir()
            exe.touch()
            info_file = work / "build-info" / "dagorhir.json"
            info = {"ready": True, "runExe": exe.name, "family": "larp", "prefixes": "LARP"}
            core.write_json(info_file, info)
            project = {"mode": "activity", "root": str(root), "build_dir": str(work), "only": "dagorhir", "code": ""}
            with mock.patch.object(core, "configure_activity", return_value=(root, work)):
                with self.assertRaisesRegex(ValueError, "Repair launcher"):
                    core.prepare_activity_run(project, True)
                self.assertEqual(core.queue(root), ["mothercore"])
                core.write_json(info_file, {**info, "viperLink": True})
                self.assertEqual(core.prepare_activity_run(project, True), (root, "", "dagorhir"))
            runner = core.read_json(root / "builds" / "dagorhir" / "runner.json")
            self.assertEqual((runner["exe"], runner["prefixes"], runner["link"]), (str(exe), ["LARP"], "build"))
            self.assertEqual(runner["args"], ["run", '"{gamePath}"', "--execute", "--console", "{console}", "--", "-skipToIIS"])
            self.assertEqual(core.queue(root), ["mothercore", "dagorhir"])

    def test_build_sidecar_shaders_are_linked_beside_the_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            release = work / "jaxe-src" / "target" / "release"
            shaders = work / "jaxe-src" / "target" / "shader-replace"
            release.mkdir(parents=True)
            shaders.mkdir()
            (shaders / "a.compute.dxil").write_bytes(b"x")
            info = {"exe": "target/release/jaxe.exe"}
            self.assertEqual(core.link_build_sidecars(work, "jaxe", info), ["shader-replace"])
            self.assertTrue((release / "shader-replace" / "a.compute.dxil").is_file())
            self.assertEqual(core.link_build_sidecars(work, "jaxe", info), [])

    def test_missing_upstream_table_is_restored_only_from_a_verified_donor(self):
        rel = "crates/larp-formats/src/bcpack-tables.bin"
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            (work / "logs").mkdir()
            (work / "logs" / "build-valk.log").write_text(
                "error: couldn't read `crates\\larp-formats\\src\\bcpack-tables.bin`: not found\n", encoding="utf-8")
            (work / "valk-src").mkdir()
            donor = work / "other-src" / rel
            donor.parent.mkdir(parents=True)
            donor.write_bytes(b"not the table")
            with mock.patch.dict(core.SHARED_SOURCE_FILES, {rel: hashlib.sha256(b"table").hexdigest()}):
                self.assertEqual(core.restore_shared_source_files(work, "valk"), [])
                donor.write_bytes(b"table")
                self.assertEqual(core.restore_shared_source_files(work, "valk"), [rel])
            self.assertEqual((work / "valk-src" / rel).read_bytes(), b"table")
            (work / "logs" / "build-valk.log").write_text("MASM : fatal error A1009:line too long", encoding="utf-8")
            self.assertTrue(core.build_hit_masm_line_limit(work, "valk"))

    def test_release_source_zip_is_used_only_when_checksummed(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("Cargo.toml", "[workspace]\n")
            archive.writestr("apps/victory/Cargo.toml", "[package]\n")
        data = buffer.getvalue()
        good = hashlib.sha256(data).hexdigest()
        row = ["luna", "Luna", "https://github.com/example/luna", "", "?", "auto"]

        def fake(sums):
            def fetch(url, timeout=30, limit=None):
                if url.endswith("/releases/latest"):
                    return json.dumps({"tag_name": "v1", "assets": [
                        {"name": "luna-source.zip", "browser_download_url": "https://x/src"},
                        {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/sums"}]}).encode()
                return f"{sums}  luna-source.zip\n".encode() if url.endswith("sums") else data
            return fetch

        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            (work / "luna-src" / ".git").mkdir(parents=True)
            with self.assertRaises(ValueError):
                core.restore_release_source(work, "luna", row, fake("0" * 64))
            self.assertFalse((work / "luna-src" / "Cargo.toml").exists())
            self.assertEqual(core.restore_release_source(work, "luna", row, fake(good)), "v1/luna-source.zip")
            self.assertTrue((work / "luna-src" / "apps" / "victory" / "Cargo.toml").is_file())
            self.assertEqual(core.restore_release_source(work, "luna", row, fake(good)), "")

    def test_release_source_zip_rejects_traversal_without_touching_checkout(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("Cargo.toml", "[workspace]\n")
            archive.writestr("../evil.txt", b"pwned")
        data = buffer.getvalue()
        good = hashlib.sha256(data).hexdigest()
        row = ["luna", "Luna", "https://github.com/example/luna", "", "?", "auto"]

        def fetch(url, timeout=30, limit=None):
            if url.endswith("/releases/latest"):
                return json.dumps({"tag_name": "v1", "assets": [
                    {"name": "luna-source.zip", "browser_download_url": "https://x/src"},
                    {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/sums"}]}).encode()
            return f"{good}  luna-source.zip\n".encode() if url.endswith("sums") else data

        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            (work / "luna-src" / ".git").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "unsupported path"):
                core.restore_release_source(work, "luna", row, fetch)
            self.assertFalse((work / "evil.txt").exists())
            self.assertFalse((work / "luna-src" / "Cargo.toml").exists())

    def test_agility_runtime_follows_the_version_a_build_exports(self):
        def dll(minor):
            fixed = b"\xbd\x04\xef\xfe" + b"\0" * 4 + ((1 << 16) | minor).to_bytes(4, "little") + b"\0" * 4
            return b"MZ" + b"\0" * 64 + fixed

        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            release = work / "jaxe-src" / "target" / "release"
            (release / "D3D12").mkdir(parents=True)
            (release / "D3D12" / "D3D12Core.dll").write_bytes(dll(620))
            (work / "jaxe-src" / "apps").mkdir()
            (work / "jaxe-src" / "apps" / "agility.rs").write_text("pub static D3D12SDKVersion: u32 = 621;\n")
            (work / "runtimes" / "D3D12").mkdir(parents=True)
            (work / "runtimes" / "D3D12" / "D3D12Core.dll").write_bytes(dll(620))
            cached = work / "runtimes" / "D3D12-1.621.0"
            cached.mkdir()
            (cached / "D3D12Core.dll").write_bytes(dll(621))
            (cached / "d3d12SDKLayers.dll").write_bytes(b"layers")
            self.assertEqual(core.pe_file_version(release / "D3D12" / "D3D12Core.dll"), (1, 620, 0, 0))
            with mock.patch.object(core, "fetch_agility_runtime", return_value=(cached, "1.621.0")) as fetched:
                notes = core.ensure_agility_runtimes(work, "jaxe", {"exe": "target/release/jaxe.exe"})
            fetched.assert_called_once()
            self.assertEqual(len(notes), 1)
            self.assertEqual(core.pe_file_version(release / "D3D12" / "D3D12Core.dll")[1], 621)
            self.assertTrue(core._matches_cached_agility(work, release / "D3D12" / "D3D12Core.dll"))
            self.assertEqual(core.ensure_agility_runtimes(work, "jaxe", {"exe": "target/release/jaxe.exe"}), [])

    def test_setup_also_compiles_a_shipped_larp_engine(self):
        source = 'x\r\n        Ok "compiled: $built"\r\ny\r\n'
        patched = core.add_nested_engine_build(source)
        self.assertIn("Invoke-Cargo $esrc 'larp'", patched)
        self.assertIn("Add-ViperLink $esrc 'larp' $prefixes[0]", patched)
        self.assertEqual(core.add_nested_engine_build(patched), patched)
        self.assertEqual(core.add_nested_engine_build("no anchor"), "no anchor")

    def test_runs_turn_off_darner_heap_restart_and_keep_user_extra_env(self):
        self.assertEqual(core.studio_extra_env(""), "DARNER_NV_HEAP_OFFER=0")
        self.assertEqual(core.studio_extra_env("FOO=1"), "FOO=1;DARNER_NV_HEAP_OFFER=0")
        self.assertEqual(core.studio_extra_env("darner_nv_heap_offer=1"), "darner_nv_heap_offer=1")

    def test_imported_runner_kit_can_reuse_and_register_an_installed_build(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "kit"
            (root / "builds" / "_template").mkdir(parents=True)
            (root / "lib").mkdir()
            (root / "builds" / "_template" / "runner.json").touch()
            (root / "lib" / "kit.ps1").touch()
            (root / "builds" / "catalog.txt").write_text(
                "sample|Sample|https://example.com/sample|HEAD|NVIDIA|Sample\n", encoding="utf-8")
            (root / "queue.txt").write_text("old|builds/old/runner.json|old||1|2400\n", encoding="utf-8")
            game = base / "game.exe"
            game.touch()
            work = base / "work"
            (work / "build-info").mkdir(parents=True)
            (work / "sample-src").mkdir()
            (work / "sample-src" / "sample.exe").touch()
            core.write_json(work / "build-info" / "sample.json", {
                "ready": True, "exe": "sample.exe", "family": "victory"})
            other_work = base / "other"
            other_work.mkdir()
            project = {"mode": "activity", "root": str(root), "game": "", "build_dir": "", "only": "", "code": ""}
            setup = core.reusable_project_setup(project, [project, {"game": str(game), "build_dir": str(other_work)},
                                                        {"game": str(game), "build_dir": str(work)}])
            self.assertEqual(setup, {"game": str(game), "build_dir": str(work), "only": "sample"})
            project.update(setup)
            with mock.patch.object(core, "configure_activity", return_value=(root, work)):
                self.assertEqual(core.prepare_activity_run(project, True), (root, "", "sample"))
            self.assertEqual(core.queue(root), ["old", "sample"])

    def test_hero_veil_keeps_the_legacy_left_edge_blend(self):
        opacity = fade_opacity(100)
        self.assertEqual((opacity[0], opacity[29], opacity[58], opacity[-1]), (255, 64, 0, 0))
        self.assertEqual(opacity, sorted(opacity, reverse=True))

    def test_grade_lunar_orbit_tiny_sizes(self):
        if ArtImage is None:
            self.skipTest("Pillow unavailable")
        source = ArtImage.new("RGB", (32, 16), (128, 128, 128))
        for size in [(1, 1), (16, 1), (100, 50)]:
            with self.subTest(size=size):
                graded = grade_lunar_orbit(source, size)
                self.assertEqual(graded.size, size)
                self.assertEqual(graded.mode, "RGBA")

    def test_theme_registry_keeps_the_legacy_palette_and_layout(self):
        self.assertEqual(list(THEMES), ["Lunar Dark", "Vice City Nights", "Lunar Studio", "Crimson Macabre"])
        legacy = THEMES[DEFAULT_THEME]
        self.assertEqual(vars(legacy.palette), {
            "bg": "#101820", "side": "#141e28", "panel": "#1a2632", "line": "#334455",
            "text": "#edf3f8", "muted": "#acbed0", "accent": "#83d6f4", "field": "#111c26",
            "alt": "#192733", "select": "#244153", "button": "#263847", "danger": "#ffc2b9",
            "chart": ("#83d6f4", "#a9a0ff", "#6fdfb3", "#ffc585", "#fd8fb2"),
            "action_text": "#10212a", "action_hover": "#abe9fa", "action_solid": "#83d6f4",
            "action_pressed": "#abe9fa", "disabled": "#658095", "success": "#83dbc5", "warning": "#e6ba87",
        })
        self.assertEqual(vars(legacy.layout), {
            "sidebar_width": 194, "sidebar_padding": 15, "logo_size": 140, "hero_height": 144,
            "font_delta": 0, "card_padding": (15, 11), "row_height": 33, "field_gap": 3,
            "home_layout": "split",
        })

    def test_unknown_or_corrupt_saved_theme_falls_back(self):
        for value in ("Old theme", "vice city nights", "", None, 5, [], {"theme": "Vice City Nights"}):
            with self.subTest(value=value):
                self.assertEqual(theme_name(value), DEFAULT_THEME)
        for value in THEMES:
            self.assertEqual(theme_name(value), value)

    def test_theme_palette_and_layout_tokens_are_complete(self):
        legacy, vice, nebula, macabre = THEMES.values()
        for name, theme in THEMES.items():
            with self.subTest(theme=name):
                for value in vars(theme.palette).values():
                    for color in value if isinstance(value, tuple) else (value,):
                        self.assertRegex(color, r"^#[\da-fA-F]{6}$")
                for key in ("sidebar_width", "sidebar_padding", "logo_size", "hero_height", "row_height", "field_gap"):
                    self.assertGreater(getattr(theme.layout, key), 0)
                self.assertEqual(len(theme.layout.card_padding), 2)
                self.assertTrue(all(amount > 0 for amount in theme.layout.card_padding))
                self.assertIn(theme.layout.home_layout, {"split", "stacked"})
        self.assertEqual(vice.layout.home_layout, "stacked")
        self.assertGreater(vice.layout.font_delta, legacy.layout.font_delta)
        self.assertGreater(vice.layout.sidebar_width, legacy.layout.sidebar_width)
        self.assertGreater(vice.layout.hero_height, legacy.layout.hero_height)
        self.assertGreater(vice.layout.row_height, legacy.layout.row_height)
        self.assertEqual((vice.palette.bg, vice.palette.panel, vice.palette.accent),
                         ("#150A2E", "#221142", "#35E0FF"))
        self.assertEqual((vice.palette.action_solid, vice.palette.action_pressed), ("#FF3E9A", "#FF8A3D"))
        self.assertEqual(nebula.layout, vice.layout)
        self.assertEqual((macabre.palette.bg, macabre.palette.action_solid), ("#151311", "#86372E"))

    def test_nebula_scene_and_glass_slices(self):
        if ArtImage is None:
            self.skipTest("Pillow unavailable")
        p = THEMES["Lunar Studio"].palette
        source = ArtImage.new("RGB", (64, 24), "white")
        sky = nebula_sky(source, (40, 30), p.bg)
        scene = nebula_backdrop(sky, (80, 60), (8, 2, 78, 24), p.bg, fade_opacity)
        self.assertEqual((scene.size, scene.mode), ((40, 30), "RGB"))
        tinted = nebula_glass(scene, p.panel)
        raw = nebula_slice(scene, (8, 10, 38, 24), p.bg)
        glass = nebula_slice(tinted, (8, 10, 38, 24), p.panel)
        self.assertEqual((glass.size, glass.mode), ((30, 14), "RGB"))
        self.assertLess(sum(glass.getpixel((20, 10))), sum(raw.getpixel((20, 10))))
        outside = nebula_slice(tinted, (80, 60, 81, 61), p.panel)
        self.assertEqual(outside.getpixel((0, 0)), (20, 16, 46))

    def test_nebula_text_contrast(self):
        def luminance(color):
            srgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in srgb]
            return sum(c * weight for c, weight in zip(linear, (.2126, .7152, .0722)))

        p = THEMES["Lunar Studio"].palette
        # 24% of the brightest possible source pixel over the panel tint.
        glass_max = "#4C495F"
        for foreground, background in (
            (p.text, p.field), (p.text, p.select), (p.text, glass_max), (p.muted, glass_max),
            (p.accent, glass_max), (p.action_text, p.action_solid), (p.action_text, p.action_pressed),
        ):
            with self.subTest(foreground=foreground, background=background):
                dark, light = sorted((luminance(foreground), luminance(background)))
                self.assertGreaterEqual((light + .05) / (dark + .05), 4.5)

    def test_theme_view_capture_carries_editor_history(self):
        class FakeWidget:
            def __init__(self, text=""):
                self._text = text

            def winfo_exists(self):
                return 1

            def get(self, *_args):
                return self._text

            def index(self, *_args):
                return "1.0"

            def xview(self):
                return (0, 1)

            def yview(self):
                return (0, 1)

        studio = object.__new__(Studio)
        studio.page = "Settings"
        editor = FakeWidget("edited")
        studio.kit_editor = editor
        studio.kit_file = FakeWidget("Queue")
        studio._kit_editor_history = {
            "editor": editor, "states": [("old", "1.0"), ("edited", "1.0")], "pos": 1, "applying": False, "timer": None,
        }
        editor_view, build_view, result_view = studio._theme_view_capture()
        self.assertIsNone(build_view)
        self.assertIsNone(result_view)
        self.assertEqual(editor_view[0], "Queue")
        self.assertEqual(editor_view[1], "edited")
        self.assertEqual(editor_view[5], [("old", "1.0"), ("edited", "1.0")])
        self.assertEqual(editor_view[6], 1)

    def test_theme_view_capture_preserves_build_filter_variable(self):
        studio = object.__new__(Studio)
        studio.tk = None
        studio.page = "Builds"
        studio.state = {"active": 0, "projects": [{"mode": "activity"}]}
        studio.build_filter = mock.Mock(spec=["get"])
        studio.build_filter.get.return_value = "mini"
        studio.build_canvas = mock.Mock()
        studio.build_canvas.yview.return_value = (.25, .75)
        studio.build_status = mock.Mock()
        studio.build_status.cget.return_value = "Build status"
        self.assertEqual(studio._theme_view_capture(), (None, (.25, "Build status"), None))
        self.assertEqual(studio.find_build, "mini")

    def test_theme_view_capture_tolerates_missing_widgets(self):
        studio = object.__new__(Studio)
        studio.tk = None  # a real Studio always has a Tk interpreter; bare instances need this
        studio.page = "Results"
        self.assertEqual(studio._theme_view_capture(), (None, None, None))
        studio.page = "Builds"
        self.assertEqual(studio._theme_view_capture(), (None, None, None))

    def test_studio_switch_theme_roundtrip_headless(self):
        # Real switch_theme path (picker value -> save -> rebuild) to another
        # built-in theme and back. Needs a display; run under Xvfb headless.
        if not os.environ.get("DISPLAY"):
            self.skipTest("needs a display (run under Xvfb)")
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(core, "DATA", Path(tmp)):
                window = Studio()
                try:
                    self.assertEqual(window.theme_choice, DEFAULT_THEME)
                    window.theme_picker.set("Vice City Nights")
                    window.switch_theme()
                    window.update_idletasks()
                    self.assertEqual(window.theme_choice, "Vice City Nights")
                    self.assertEqual(window.state.get("theme"), "Vice City Nights")
                    self.assertEqual(window.theme_picker.get(), "Vice City Nights")
                    window.theme_picker.set(DEFAULT_THEME)
                    window.switch_theme()
                    window.update_idletasks()
                    self.assertEqual(window.theme_choice, DEFAULT_THEME)
                    self.assertEqual(window.state.get("theme"), DEFAULT_THEME)
                finally:
                    window.destroy()

    def test_sidebar_menu_fit_restores_stretched_menu_size(self):
        # Some Linux compositors stretch Tk menu popups to the parent window
        # on Xwayland. fit_sidebar_menu must restore the requested size and
        # leave a correctly sized menu untouched.
        if not os.environ.get("DISPLAY"):
            self.skipTest("needs a display (run under Xvfb)")
        root = tk.Tk()
        root.geometry("400x300")
        try:
            dropdown = SidebarDropdown(root, ["Alpha", "Beta"], "Alpha", None,
                                       bg="#111111", fg="#eeeeee")
            dropdown.pack()
            root.update_idletasks()
            root.update()
            menu = dropdown._menu
            menu.post(dropdown.winfo_rootx(), dropdown.winfo_rooty() + dropdown.winfo_height())
            root.update_idletasks()
            root.update()
            want = (menu.winfo_reqwidth(), menu.winfo_reqheight(),
                    dropdown.winfo_rootx(), dropdown.winfo_rooty() + dropdown.winfo_height())
            root.tk.call("wm", "geometry", str(menu),
                         f"{root.winfo_width()}x{root.winfo_height()}"
                         f"+{root.winfo_rootx()}+{root.winfo_rooty()}")
            root.update_idletasks()
            root.update()
            self.assertTrue(fit_sidebar_menu(dropdown))
            root.update_idletasks()
            root.update()
            got = (menu.winfo_width(), menu.winfo_height(),
                   menu.winfo_rootx(), menu.winfo_rooty())
            self.assertEqual(got, want)
            self.assertFalse(fit_sidebar_menu(dropdown))
            menu.unpost()
        finally:
            root.destroy()

    def test_combobox_popdown_fit_restores_stretched_size(self):
        # Same stretched-popup behavior for the ttk combobox popdown.
        if not os.environ.get("DISPLAY"):
            self.skipTest("needs a display (run under Xvfb)")
        root = tk.Tk()
        root.geometry("400x300")
        try:
            ttk.Style(root).theme_use("clam")
            combo = ttk.Combobox(root, values=["Series S", "Series X"], state="readonly")
            combo.pack(fill="x", padx=10, pady=10)
            combo.set("Series S")
            root.update_idletasks()
            root.update()
            combo.event_generate("<Button-1>", x=combo.winfo_width() - 7,
                                 y=combo.winfo_height() // 2)
            root.update_idletasks()
            root.update()
            popdown = str(combo) + ".popdown"
            self.assertTrue(int(root.tk.call("winfo", "exists", popdown)))
            root.tk.call("wm", "geometry", popdown,
                         f"{root.winfo_width()}x{root.winfo_height()}"
                         f"+{root.winfo_rootx()}+{root.winfo_rooty()}")
            root.update_idletasks()
            root.update()
            self.assertTrue(fit_combobox_popdown(combo))
            root.update_idletasks()
            root.update()
            self.assertEqual(int(root.tk.call("winfo", "width", popdown)),
                             combo.winfo_width())
            self.assertEqual(int(root.tk.call("winfo", "rootx", popdown)),
                             combo.winfo_rootx())
            self.assertEqual(int(root.tk.call("winfo", "rooty", popdown)),
                             combo.winfo_rooty() + combo.winfo_height())
            self.assertFalse(fit_combobox_popdown(combo))
        finally:
            root.destroy()

    def test_is_activity_review_url(self):
        self.assertTrue(core.is_activity_review_url("https://activity.wtf/review"))
        self.assertTrue(core.is_activity_review_url("https://activity.wtf/review/"))
        self.assertTrue(core.is_activity_review_url("http://activity.wtf/review"))
        self.assertTrue(core.is_activity_review_url("activity.wtf/review"))
        self.assertFalse(core.is_activity_review_url("https://activity.wtf/builds"))
        self.assertFalse(core.is_activity_review_url("https://github.com/user/repo"))
        self.assertFalse(core.is_activity_review_url(""))

    def test_fetch_activity_review_parses_and_filters_unsafe(self):
        sample = {
            "syncedAt": "2026-12-13T01:44:15Z",
            "repos": [
                {"owner": "good-owner", "repo": "good.repo_1", "position": 1, "openedAt": "2026-12-10T01:00:00Z"},
                {"owner": "../evil", "repo": "repo", "position": 2},
                {"owner": "owner", "repo": "..", "position": 3},
                {"owner": "owner/sub", "repo": "repo", "position": 4},
            ],
        }
        raw = json.dumps(sample).encode("utf-8")
        builds_raw = json.dumps({"builds": [{"repoUrl": "https://github.com/good-owner/good.repo_1", "vendors": ["amd"]}]}).encode("utf-8")

        def fake_open(req, timeout=10):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            return FakeResponse(builds_raw if "api/builds" in url else raw)

        with mock.patch.object(core, "_https_open", side_effect=fake_open):
            result = core.fetch_activity_review(api_url=core.ACTIVITY_REVIEW_API)
        self.assertEqual(result["synced_at"], "2026-12-13T01:44:15Z")
        self.assertEqual(len(result["repos"]), 1)
        self.assertEqual(result["repos"][0]["name"], "good-owner/good.repo_1")
        self.assertEqual(result["repos"][0]["url"], "https://github.com/good-owner/good.repo_1")
        self.assertEqual(result["repos"][0]["gpu"], "AMD")

    def test_fetch_activity_review_rejects_oversized_payload(self):
        oversized = b"x" * (core.MAX_REVIEW_BYTES + 10)
        with mock.patch.object(core, "_https_open", return_value=FakeResponse(oversized)):
            with self.assertRaisesRegex(RuntimeError, "size limit"):
                core.fetch_activity_review(api_url=core.ACTIVITY_REVIEW_API)

    def test_activity_builds_sync_preserves_pins_and_handles_external_links(self):
        payload = {"builds": [
            {"id": "existing", "name": "Existing", "repoUrl": "https://github.com/Owner/game.git",
             "vendors": ["amd", "nvidia"]},
            {"id": "new", "name": "New | Build", "repoUrl": "https://git.leonida.now/team/game/releases"},
            {"id": "external", "name": "External", "repoUrl": "https://gofile.io/d/abc"},
            {"id": "in-game", "name": "In game"},
            {"id": "unsafe", "name": "Unsafe", "repoUrl": "https://user:secret@github.com/owner/game"},
        ]}
        with mock.patch.object(core, "_https_open", return_value=FakeResponse(json.dumps(payload).encode())):
            entries = core.fetch_activity_builds()
        self.assertEqual(entries[2]["link"], "https://gofile.io/d/abc")
        self.assertEqual(entries[3]["link"], "")
        self.assertEqual(entries[4]["link"], "")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "builds").mkdir()
            path = root / "builds" / "catalog.txt"
            path.write_text("# original\nlocal|Local name|https://github.com/owner/game|v2|AMD|local-launcher\n"
                            "new|My kit|https://github.com/my/kit||?|auto\n", encoding="utf-8")
            self.assertTrue(core.merge_activity_catalog(root, entries))
            self.assertEqual(core.catalog(root), [
                ["local", "Local name", "https://github.com/owner/game", "v2", "NVIDIA, AMD", "local-launcher"],
                ["new", "My kit", "https://github.com/my/kit", "", "?", "auto"],
                ["new-2", "New Build", "https://git.leonida.now/team/game", "", "?", "auto"],
            ])
            self.assertFalse(core.merge_activity_catalog(root, entries))

    def test_bundled_activity_catalog_adds_missing_builds_without_network(self):
        entries = core.load_bundled_activity_builds()
        by_id = {entry["id"]: entry for entry in entries}
        self.assertEqual(len(by_id), len(entries))
        self.assertEqual(by_id["whiplash"]["status"], "In-Game")
        self.assertFalse(by_id["cnf"]["link"])
        with tempfile.TemporaryDirectory() as tmp:
            project = import_bundled_kit(Path(tmp))
            root = Path(project["root"])
            before = {row[0]: row for row in core.catalog(root)}
            self.assertTrue(core.merge_activity_catalog(root, entries, refresh_gpu=False))
            after = {row[0]: row for row in core.catalog(root)}
            self.assertTrue({"luna", "dagorhir", "clancy-larp", "mothercore", "revive"} <= after.keys())
            self.assertTrue(all(after[slug] == row for slug, row in before.items()))
            self.assertFalse(core.merge_activity_catalog(root, entries, refresh_gpu=False))

    def test_activity_sha_manifest_from_bundled_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = import_bundled_kit(Path(tmp))
            manifest = core.activity_sha_manifest(Path(project["root"]))
            self.assertEqual(len(manifest["runtime_files"]), 13)
            self.assertEqual(len(manifest["archives"]), 3)
            self.assertEqual(len(manifest["presentmon"]), 64)
            self.assertIn("SDL3.dll", manifest["runtime_files"])

    def test_add_catalog_source_and_sha_pinning(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = import_bundled_kit(Path(tmp))
            valid_sha = "a" * 64
            with self.assertRaises(ValueError):
                core.add_catalog_source(project, "https://activity.wtf/review")
            with self.assertRaises(ValueError):
                core.add_catalog_source(project, "https://github.com/test/demo", expected_sha="badsha")
            slug = core.add_catalog_source(
                project, "https://github.com/test-org/demo-build", ref="v1.2.3",
                display_name="Demo Build", expected_sha=valid_sha,
            )
            self.assertEqual(project["expected_sha256"][f"build:{slug}"], valid_sha.upper())
            again = core.add_catalog_source(project, "https://github.com/test-org/demo-build.git", ref="v1.2.3")
            self.assertEqual(slug, again)

    def test_file_sha256_record_and_verify_project_shas(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            project = import_bundled_kit(temp_root)
            kit_root = Path(project["root"])
            work = temp_root / "work"
            work.mkdir()
            project["build_dir"] = str(work)

            # Set up PresentMon and one runtime DLL matching official manifest hashes
            manifest = core.activity_sha_manifest(kit_root)
            tools = kit_root / "tools"
            tools.mkdir(exist_ok=True)
            pm = tools / "PresentMon.exe"
            pm.write_bytes(b"fake-presentmon")
            pm_sha = hashlib.sha256(b"fake-presentmon").hexdigest().upper()
            project.setdefault("expected_sha256", {})["presentmon"] = pm_sha

            # Add an installed build and verify record_build_sha + tampering detection
            slug = core.add_catalog_source(project, "https://github.com/test-org/sample-port", ref="v1.0")
            run_dir = work / f"{slug}-run"
            run_dir.mkdir(parents=True)
            exe = run_dir / "sample.exe"
            exe.write_bytes(b"compiled-binary-v1")
            exe_sha = hashlib.sha256(b"compiled-binary-v1").hexdigest().upper()

            build_info_dir = work / "build-info"
            build_info_dir.mkdir(parents=True)
            core.write_json(build_info_dir / f"{slug}.json", {
                "name": slug, "ready": True, "runExe": "sample.exe", "commit": "1" * 40,
            })
            # Mismatch expected SHA raises
            with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                core.record_build_sha(work, slug, "f" * 64)
            recorded = core.record_build_sha(work, slug, exe_sha)
            self.assertEqual(recorded, exe_sha)

            # Game executable unpinned -> unpinned status
            game_exe = temp_root / "game.exe"
            game_exe.write_bytes(b"game-data")
            project["game"] = str(game_exe)

            checks = core.verify_project_shas(project, slugs=[slug])
            by_key = {item["key"]: item for item in checks}
            self.assertEqual(by_key["presentmon"]["status"], "verified")
            self.assertEqual(by_key[f"build:{slug}"]["status"], "verified")
            self.assertEqual(by_key["game"]["status"], "unpinned")
            self.assertEqual(by_key["runtime:SDL3.dll"]["status"], "missing")

            # Tamper with build exe (without pinned expected_sha256 -> "modified")
            exe.write_bytes(b"tampered-binary")
            checks_after = core.verify_project_shas(project, slugs=[slug])
            by_key_after = {item["key"]: item for item in checks_after}
            self.assertEqual(by_key_after[f"build:{slug}"]["status"], "modified")

            # Tamper with PresentMon (with pinned expected_sha256 -> "mismatch")
            pm.write_bytes(b"tampered-pm")
            checks_pm = core.verify_project_shas(project, slugs=[slug])
            by_key_pm = {item["key"]: item for item in checks_pm}
            self.assertEqual(by_key_pm["presentmon"]["status"], "mismatch")

            # Check copied runtime DLL tampering detection inside build run dir
            sdl_copy = run_dir / "SDL3.dll"
            sdl_copy.write_bytes(b"wrong-sdl")
            checks_dll = core.verify_project_shas(project, slugs=[slug])
            by_key_dll = {item["key"]: item for item in checks_dll}
            self.assertEqual(by_key_dll[f"build_dll:{slug}:SDL3.dll"]["status"], "mismatch")

            # Check VirusTotal URL helper
            self.assertEqual(
                core.virustotal_hash_url(exe_sha),
                f"https://www.virustotal.com/gui/file/{exe_sha.lower()}",
            )
            self.assertEqual(manifest["presentmon"], manifest["presentmon"].upper())

    def test_configure_activity_rejects_non_intel_presentmon(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            project = import_bundled_kit(temp_root)
            work = temp_root / "work"
            work.mkdir()
            project["build_dir"] = str(work)
            game_exe = temp_root / "game.exe"
            game_exe.write_bytes(b"game-data")
            project["game"] = str(game_exe)

            # FrameView-style pick: pinned hash comes from the kit manifest
            fake_pm = temp_root / "FrameViewPM.exe"
            fake_pm.write_bytes(b"frameview-presentmon")
            project["presentmon"] = str(fake_pm)
            with self.assertRaisesRegex(ValueError, "pinned Intel PresentMon"):
                core.configure_activity(project)

            # Exact pinned Intel build passes and is written to config.ps1
            intel_pm = temp_root / "PresentMon.exe"
            intel_pm.write_bytes(b"official-intel-presentmon")
            project["expected_sha256"] = {
                "presentmon": hashlib.sha256(b"official-intel-presentmon").hexdigest().upper(),
            }
            project["presentmon"] = str(intel_pm)
            root, _work = core.configure_activity(project)
            self.assertIn(str(intel_pm), (root / "config.ps1").read_text(encoding="utf-8-sig"))

    def test_configure_activity_windows_gate_requires_local_drive_letter(self):
        # The drive-letter rule in configure_activity is Windows-only: a
        # POSIX-style build folder has no drive, so mocked WINDOWS=True must
        # raise, while WINDOWS=False must let the same folder through (the
        # gate is the only WINDOWS branch before the PresentMon check).
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            project = import_bundled_kit(temp_root)
            work = temp_root / "work"
            work.mkdir()
            project["build_dir"] = str(work)
            game_exe = temp_root / "game.exe"
            game_exe.write_bytes(b"game-data")
            project["game"] = str(game_exe)
            project["presentmon"] = ""
            # The gate reads .drive from the validate_paths() result, and a
            # real temp folder always carries a local drive on Windows, so
            # pin that input to a driveless path instead of relying on the
            # host temp path having no drive (true only on POSIX hosts).
            with mock.patch.object(core, "WINDOWS", True), \
                    mock.patch.object(core, "validate_paths", return_value=Path("")):
                with self.assertRaisesRegex(ValueError, "local drive letter"):
                    core.configure_activity(project)
            root, _work = core.configure_activity(project)
            self.assertTrue((root / "config.ps1").is_file())

    def test_scan_malware_defender_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "test.exe"
            sample.write_bytes(b"MZ")
            fake_def = Path(tmp) / "MpCmdRun.exe"

            with mock.patch.object(core, "find_defender", return_value=None):
                res = core.scan_malware_defender(sample)
                self.assertEqual(res["status"], "unavailable")

            with mock.patch.object(core, "find_defender", return_value=fake_def):
                missing_res = core.scan_malware_defender(Path(tmp) / "nope.exe")
                self.assertEqual(missing_res["status"], "error")

                clean_proc = subprocess.CompletedProcess([], 0, stdout="Scan finished.\nfound no threats.", stderr="")
                with mock.patch("subprocess.run", return_value=clean_proc):
                    self.assertEqual(core.scan_malware_defender(sample)["status"], "clean")

                threat_proc = subprocess.CompletedProcess([], 2, stdout="CmdTool: found 1 threat(s)", stderr="")
                with mock.patch("subprocess.run", return_value=threat_proc):
                    self.assertEqual(core.scan_malware_defender(sample)["status"], "threat")

                err_proc = subprocess.CompletedProcess([], 2, stdout="Access denied", stderr="")
                with mock.patch("subprocess.run", return_value=err_proc):
                    self.assertEqual(core.scan_malware_defender(sample)["status"], "error")

    def test_gpu_detection_inference_and_filtering(self):
        self.assertEqual(core.detect_gpu_vendors("AMD Radeon RX 7900 XTX"), ["AMD"])
        self.assertEqual(core.detect_gpu_vendors("NVIDIA GeForce RTX 4070"), ["NVIDIA"])
        self.assertEqual(core.detect_gpu_vendors("Intel Arc A770, AMD Radeon"), ["Intel", "AMD"])
        self.assertEqual(core.detect_gpu_vendors(""), [])
        # CPU graphics never outrank a discrete card, and virtual adapters are ignored.
        self.assertEqual(core.detect_gpu_vendors("AMD Radeon(TM) Graphics, NVIDIA GeForce RTX 4070"), ["NVIDIA", "AMD"])
        self.assertEqual(core.detect_gpu_vendors("Intel(R) UHD Graphics, AMD Radeon RX 7900 XTX"), ["AMD", "Intel"])
        self.assertEqual(core.detect_gpu_vendors("Microsoft Basic Display Adapter, AMD Radeon RX 6800"), ["AMD"])
        self.assertEqual(core.detect_gpu_vendors("Intel(R) UHD Graphics, AMD Radeon"), ["AMD", "Intel"])
        self.assertTrue(core.is_virtual_gpu_adapter("Microsoft Basic Display Adapter"))
        self.assertFalse(core.is_virtual_gpu_adapter("NVIDIA GeForce RTX 4070"))

        # CPU names, cross-vendor upscalers and legal boilerplate are not GPU support.
        self.assertEqual(core.infer_gpu_support("Tested on a Ryzen 7 7800X3D and AMD Ryzen 9 9950X3D."), "?")
        self.assertEqual(core.infer_gpu_support("Runs on Intel Core i7-13700K and Intel Xeon."), "?")
        self.assertEqual(core.infer_gpu_support("System requirements: AMD CPU, 16 GB RAM"), "?")
        self.assertEqual(core.infer_gpu_support("Built with an AMD processor in mind"), "?")
        self.assertEqual(core.infer_gpu_support("x86_64 build, tested on an AMD machine with an NVIDIA GPU"), "NVIDIA")
        self.assertEqual(core.infer_gpu_support("Intel Core i7 tested on NVIDIA hardware"), "NVIDIA")
        self.assertEqual(core.infer_gpu_support("Optimized for RDNA 2 architecture"), "?")
        self.assertEqual(core.infer_gpu_support("NVIDIA, GeForce and DLSS are trademarks of NVIDIA Corporation."), "?")
        self.assertEqual(core.infer_gpu_support("amd-ryzen-tweaks"), "?")
        self.assertEqual(core.infer_gpu_support("NVIDIA GeForce RTX 4070 with AMD FSR 3 and Intel XeSS upscaling"), "NVIDIA")
        self.assertEqual(core.infer_gpu_support("Not affiliated with NVIDIA, AMD or Microsoft."), "?")
        self.assertEqual(core.infer_gpu_support("Tested only on AMD Radeon RX 7600."), "AMD")
        self.assertEqual(core.infer_gpu_support("Intel Arc A770 support"), "Intel")
        self.assertEqual(core.infer_gpu_support("Works on Intel Arc GPUs"), "Intel")
        self.assertEqual(core.infer_gpu_support("Quadro P4000 workstation support"), "NVIDIA")

        self.assertEqual(core.infer_gpu_support("iceboerg00/larp-amd"), "AMD")
        self.assertEqual(core.infer_gpu_support("Supports NVIDIA RTX 4070 and AMD Radeon FSR"), "NVIDIA, AMD")
        self.assertEqual(core.infer_gpu_support("NVIDIA-only port with DLSS"), "NVIDIA")
        self.assertEqual(core.infer_gpu_support("AMD-only port for Radeon"), "AMD")
        self.assertEqual(core.infer_gpu_support("generic gta6 port"), "?")

        self.assertTrue(core.gpu_matches_filter("NVIDIA, AMD", "AMD"))
        self.assertFalse(core.gpu_matches_filter("NVIDIA", "AMD"))
        self.assertFalse(core.gpu_matches_filter("?", "AMD", include_unknown=False))
        self.assertTrue(core.gpu_matches_filter("?", "AMD", include_unknown=True))
        self.assertTrue(core.gpu_matches_filter("NVIDIA", "All"))
        self.assertTrue(core.gpu_matches_filter("Intel", "Intel"))
        self.assertFalse(core.gpu_matches_filter("Intel", "AMD"))

    def test_review_api_is_generic_and_404_is_unavailable(self):
        body = json.dumps({"repos": [{"url": "https://github.com/some-org/some-port.git"},
                                     {"owner": "a", "repo": "b"}, {"url": "https://evil.example/x/y"},
                                     "plain-org/plain-port",
                                     {"repoUrl": "https://github.com/url-org/url-port"}]}).encode()
        seen = []

        def fake_open(req, timeout=10):
            seen.append(req.full_url)
            return FakeResponse(body)

        with mock.patch.object(core, "_https_open", side_effect=fake_open):
            result = core.fetch_activity_review(api_url="https://example.org/list.json")
        self.assertEqual(seen, ["https://example.org/list.json"])  # no activity.wtf calls for other APIs
        self.assertEqual([r["name"] for r in result["repos"]],
                         ["some-org/some-port", "a/b", "plain-org/plain-port", "url-org/url-port"])
        self.assertEqual(core.validate_review_api_url(" https://example.org/list.json "),
                         "https://example.org/list.json")
        with self.assertRaises(ValueError):
            core.fetch_activity_review(api_url="http://example.org/list.json")
        with self.assertRaises(ValueError):
            core.validate_review_api_url("")
        # No API is used by default: omitting the URL must not fetch anything.
        with mock.patch.object(core, "_https_open") as opener:
            with self.assertRaises(ValueError):
                core.fetch_activity_review()
            opener.assert_not_called()
        # Pasting the activity.wtf page link (explicitly) normalises to its API URL.
        self.assertEqual(core.validate_review_api_url("https://activity.wtf/review"),
                         core.ACTIVITY_REVIEW_API)
        self.assertEqual(core.validate_review_api_url("activity.wtf/review"),
                         core.ACTIVITY_REVIEW_API)
        seen.clear()
        with mock.patch.object(core, "_https_open", side_effect=fake_open):
            core.fetch_activity_review(api_url="https://activity.wtf/review")
        self.assertEqual(seen[0], core.ACTIVITY_REVIEW_API)

        missing = urllib.error.HTTPError("u", 404, "nf", None, None)
        with mock.patch.object(core, "_https_open", side_effect=missing):
            self.assertEqual(core.probe_github_readme_gpu("gone", "repo"), "Unavailable")
        self.assertFalse(core.gpu_matches_filter("Unavailable", "AMD", include_unknown=True))

    def test_probe_readme_and_catalog_gpu_updates(self):
        with self.assertRaises(ValueError):
            core.probe_github_readme_gpu("../bad", "repo")
        readme_bytes = b"# My Port\nTested on AMD Radeon RX 6800 XT."
        with mock.patch.object(core, "_https_open", return_value=FakeResponse(readme_bytes)):
            self.assertEqual(core.probe_github_readme_gpu("user", "port"), "AMD")
        with mock.patch.object(core, "_https_open", side_effect=OSError("offline")):
            self.assertEqual(core.probe_github_readme_gpu("user", "larp-amd"), "AMD")

        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            project = import_bundled_kit(temp_root)
            slug = core.add_catalog_source(
                project, "https://github.com/test-org/amd-port", display_name="AMD Port", gpu="?",
            )
            self.assertTrue(core.update_catalog_gpu(Path(project["root"]), slug, "AMD"))
            rows = {r[0]: r for r in core.catalog(Path(project["root"]))}
            self.assertEqual(rows[slug][4], "AMD")
            work = temp_root / "work"
            src = work / f"{slug}-src"
            src.mkdir(parents=True)
            (src / "README.md").write_text("Runs on AMD Radeon and NVIDIA RTX", encoding="utf-8")
            self.assertEqual(core.detect_local_source_gpu(work, slug), "NVIDIA, AMD")

    def test_batch_catalog_rows_for_added_review_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = import_bundled_kit(Path(tmp))
            root = Path(project["root"])
            first = core.add_catalog_source(
                project, "https://github.com/test-org/one-port", display_name="One Port", gpu="AMD",
            )
            second = core.add_catalog_source(
                project, "https://github.com/test-org/two-port", display_name="Two Port", gpu="NVIDIA",
            )
            rows = core.batch_catalog_rows(root, [second, first, second, "missing-slug", ""])
            self.assertEqual([row[0] for row in rows], [second, first])
            self.assertEqual(rows[0][4], "NVIDIA")
            self.assertEqual(core.batch_catalog_rows(root, []), [])
            self.assertEqual(core.batch_catalog_rows(root, None), [])

    def test_p10_static_compliance_on_new_functions(self):
        core_targets = {
            "is_activity_review_url", "fetch_activity_review", "normalize_sha256",
            "file_sha256", "virustotal_hash_url", "activity_sha_manifest",
            "add_catalog_source", "add_source", "build_executable",
            "record_build_sha", "_sha_record", "_check_file_sha",
            "_check_presentmon_shas", "_check_runtime_shas", "_check_git_commit_sha",
            "_check_build_runtime_dlls", "_check_build_shas", "verify_project_shas",
            "find_defender", "_classify_defender_result", "scan_malware_defender",
            "detect_gpu_vendors", "infer_gpu_support", "gpu_matches_filter",
            "fetch_activity_builds_vendors", "probe_github_readme_gpu", "_parse_review_repo",
            "update_catalog_gpu", "detect_local_source_gpu", "validate_review_api_url",
            "batch_catalog_rows", "unsafe_build_reason", "refuse_unsafe_builds", "tree_bytes",
            "guard_roots", "kill_run", "_watch",
        }
        checked = set()
        for source, targets in (
                (ROOT / "bench_core.py", core_targets - {"normalize_sha256", "virustotal_hash_url"}),
                (ROOT / "bench_hashes.py", {"normalize_sha256", "virustotal_hash_url"})):
            tree = ast.parse(core.read_text(source))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in targets:
                    checked.add(node.name)
                    lines = (node.end_lineno or node.lineno) - node.lineno + 1
                    self.assertLessEqual(lines, 60, f"{source.name}.{node.name} has {lines} lines (>60)")
                    for sub in ast.walk(node):
                        self.assertNotIsInstance(sub, ast.While, f"Unbounded while loop in {source.name}.{node.name}")
                        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                            self.assertNotEqual(sub.func.id, node.name, f"Recursion in {source.name}.{node.name}")
        self.assertEqual(checked, core_targets)

        studio_targets = {
            "confirm_run_integrity", "detected_gpu_vendor", "gpu_filter_options",
            "parse_gpu_filter", "visible_build_records", "queue_visible_builds",
            "queue_added_builds", "_start_batch_build", "_run_batch_build",
            "start_disk_guard", "enforce_disk_guard",
        }
        desk_tree = ast.parse(core.read_text(ROOT / "benchdesk.py"))
        desk_checked = set()
        for node in ast.walk(desk_tree):
            if isinstance(node, ast.ClassDef) and node.name in ("AddSourceDialog", "IntegrityDialog"):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef):
                        desk_checked.add(f"{node.name}.{item.name}")
                        lines = (item.end_lineno or item.lineno) - item.lineno + 1
                        self.assertLessEqual(lines, 60, f"{node.name}.{item.name} has {lines} lines (>60)")
                        for sub in ast.walk(item):
                            self.assertNotIsInstance(sub, ast.While, f"Unbounded while loop in {node.name}.{item.name}")
            elif isinstance(node, ast.FunctionDef) and node.name in studio_targets:
                desk_checked.add(f"Studio.{node.name}")
                lines = (node.end_lineno or node.lineno) - node.lineno + 1
                self.assertLessEqual(lines, 60, f"Studio.{node.name} has {lines} lines (>60)")
                for sub in ast.walk(node):
                    self.assertNotIsInstance(sub, ast.While, f"Unbounded while loop in Studio.{node.name}")
        for name in studio_targets:
            self.assertIn(f"Studio.{name}", desk_checked)
        self.assertGreaterEqual(len(desk_checked), 28)

    def test_unsafe_build_is_blocked_by_id_and_source(self):
        source = "https://github.com/ImTaneax/VIctory-RTX3050-4gb"
        self.assertIn("1.6 TB", core.unsafe_build_reason("victory-rtx3050-4gb"))
        self.assertTrue(core.unsafe_build_reason("renamed-copy", source + ".git/"))
        self.assertEqual(core.unsafe_build_reason("victory-lowmem", "https://github.com/lmaoroflexe/victory-lowmem"), "")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "builds").mkdir()
            (root / "builds" / "catalog.txt").write_text(f"vic3050|VIctory 3050|{source}||NVIDIA|auto\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "blocked"):
                core.refuse_unsafe_builds(root, ["vic3050"])
            core.refuse_unsafe_builds(root, ["other", ""])
            entries = [{"id": "victory-rtx3050-4gb", "name": "VIctory-RTX3050-4gb", "source": source, "gpu": "NVIDIA"},
                       {"id": "fresh", "name": "Fresh", "source": "https://github.com/a/fresh", "gpu": "NVIDIA"}]
            (root / "builds" / "catalog.txt").write_text("", encoding="utf-8")
            core.merge_activity_catalog(root, entries)
            rows = core.catalog(root)
            self.assertEqual([row[0] for row in rows], ["fresh"])

    def test_start_activity_refuses_unsafe_queue(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "builds").mkdir()
            (root / "builds" / "catalog.txt").write_text("", encoding="utf-8")
            (root / "queue.txt").write_text("", encoding="utf-8")
            with mock.patch.object(core, "queue", return_value=["victory-rtx3050-4gb"]), \
                    mock.patch.object(core.subprocess, "Popen") as popen:
                with self.assertRaisesRegex(ValueError, "blocked"):
                    core.start_activity(root, "", "", False, False)
            popen.assert_not_called()

    def test_run_disk_guard_trips_on_growth_and_low_space(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "builds").mkdir()
            self.assertEqual(core.guard_roots(root, root / "builds", root / "missing", None), [root.resolve()])
            guard = core.RunDiskGuard([root], growth_limit_gb=1 / 1024 ** 2, min_free_gb=0)
            baseline = {r: core.tree_bytes(r) for r in guard.roots}
            self.assertEqual(guard.check(baseline), "")
            (root / "builds" / "cache.cdxil").write_bytes(b"x" * 2 * 1024 ** 2)
            self.assertEqual(core.tree_bytes(root), 2 * 1024 ** 2)
            self.assertIn("wrote", guard.check(baseline))
            low = core.RunDiskGuard([root], min_free_gb=10 ** 9)
            self.assertIn("GB free", low.check({}))

    def test_kill_run_writes_stop_and_kills_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            proc = mock.Mock()
            proc.poll.return_value = None
            proc.pid = 4242
            with mock.patch.object(core.subprocess, "run") as run:
                core.kill_run(proc, [temp], temp)
            self.assertTrue((Path(temp) / "STOP").exists())
            if core.WINDOWS:
                self.assertEqual(run.call_args_list[0].args[0][:3], ["taskkill", "/PID", "4242"])
                self.assertEqual(run.call_args_list[1].kwargs["env"]["LUNA_KILL_ROOTS"], str(Path(temp)))
            else:
                proc.kill.assert_called_once()

    def test_runs_reset_kit_permissions_without_naming_any_user(self):
        wrapper = core._fairbench_wrapper_body(Path("kit"), Path("p.json"), Path("x.log"))
        self.assertIn("function Reset-KitPermissions", wrapper)
        self.assertIn("/reset /T /C /Q", wrapper)
        self.assertNotIn("/grant", wrapper)
        self.assertNotIn("__RESET_KIT_PERMISSIONS__", wrapper)
        self.assertLess(wrapper.index("Reset-KitPermissions $kitOutput"), wrapper.index("& $runner"))
        self.assertLess(wrapper.index("$ec = $LASTEXITCODE"), wrapper.rindex("Reset-KitPermissions $kitOutput"))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with mock.patch.object(core.subprocess, "Popen"), \
                    mock.patch.multiple(core, **{name: mock.DEFAULT for name in dir(core)
                                                 if name.startswith("repair_activity_")}):
                core.start_activity(root, "", "", True, False)
            launcher = (root / "scripts" / ".luna-run.ps1").read_text(encoding="utf-8-sig")
            payload = json.loads((root / "scripts" / ".luna-run.json").read_text())
        self.assertFalse({"grantUser", "grantSid"} & payload.keys())
        self.assertNotIn("$env.USERNAME", launcher)
        self.assertNotIn("/grant", launcher)
        self.assertEqual(launcher.count("Reset-KitPermissions @('results', 'zips', 'gamelogs', 'studio-logs')"), 3)
        self.assertLess(launcher.index("$benchCode = $LASTEXITCODE"), launcher.index("exit $benchCode"))

    def test_app_updater_semver_and_sha_parsing(self):
        self.assertEqual(core.parse_semver("0.1.1"), (0, 1, 1, 0))
        self.assertEqual(core.parse_semver("v0.1.2"), (0, 1, 2, 0))
        self.assertLess(core.parse_semver("0.1.1"), core.parse_semver("v0.1.2"))
        self.assertIsNone(core.parse_semver("not-a-version"))
        self.assertEqual(core.parse_semver("0.3.0-beta.1"), (0, 3, 0, 0))
        self.assertLess(core.version_key("0.3.0-beta.1"), core.version_key("0.3.0-beta.2"))
        self.assertLess(core.version_key("0.3.0-beta.2"), core.version_key("0.3.0"))
        self.assertLess(core.version_key("0.2.1"), core.version_key("0.3.0-beta.1"))
        self.assertIs(core.is_prerelease_version("0.3.0-beta.1"), True)
        self.assertIs(core.is_prerelease_version("0.3.0"), False)
        self.assertIs(core.is_prerelease_version("not-a-version"), False)

        sha = "a" * 64
        parsed = core.parse_sha256sums(f"{sha}  Benchmark-Studio-0.1.2-win-x64.exe\n")
        self.assertEqual(parsed["Benchmark-Studio-0.1.2-win-x64.exe"], sha)

    def test_app_updater_check_download_and_verify(self):
        payload = b"fake-binary-payload-for-test"
        expected_sha = hashlib.sha256(payload).hexdigest()
        asset = core._platform_release_asset("0.9.9")
        if core.WINDOWS:
            self.assertEqual(asset, "Benchmark-Studio-0.9.9-win-x64.zip")
        elif core.PLATFORM == "linux":
            self.assertEqual(asset, "LUNA-Benchmark-Studio-0.9.9-linux-x86_64.tar.gz")
        sums_body = f"{expected_sha}  {asset}\n".encode("utf-8")

        class FakeResp:
            def __init__(self, url, data=b""):
                self._url = url
                self._data = data
                self._pos = 0
                self.headers = {"Content-Length": str(len(data))}

            def geturl(self):
                return self._url

            def read(self, n=-1):
                if n < 0:
                    chunk, self._pos = self._data[self._pos:], len(self._data)
                    return chunk
                chunk = self._data[self._pos:self._pos + n]
                self._pos += len(chunk)
                return chunk

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=12):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if url.endswith("/releases/latest"):
                return FakeResp("https://github.com/ScikuVRC/luna-benchmark-studio/releases/tag/v0.9.9")
            if url.endswith("/SHA256SUMS.txt"):
                return FakeResp(url, sums_body)
            return FakeResp(url, payload)

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(core, "_https_open", side_effect=fake_urlopen):
                info = core.check_app_update(current_version="0.1.1")
                self.assertIsNotNone(info)
                self.assertEqual(info["version"], "0.9.9")
                self.assertEqual(info["sha256"], expected_sha)
                # Same version with matching SHA -> up to date
                self.assertIsNone(core.check_app_update(current_version="0.9.9", local_sha=expected_sha))
                # Same version with different SHA -> detects hotfix push!
                hotfix = core.check_app_update(current_version="0.9.9", local_sha="1" * 64)
                self.assertIsNotNone(hotfix)
                self.assertTrue(hotfix["hotfix"])
                self.assertIn("new fix", hotfix["version"])
                # Beta newer than latest stable -> no downgrade offer
                self.assertIsNone(core.check_app_update(current_version="0.9.10-beta.1"))
                # Beta of the same version graduates to stable via normal offer, never hotfix
                grad = core.check_app_update(current_version="0.9.9-beta.1", local_sha="1" * 64)
                self.assertIsNotNone(grad)
                self.assertFalse(grad["hotfix"])
                self.assertEqual(grad["version"], "0.9.9")

                downloaded = core.download_app_update(info, dest_dir=Path(tmp))
                self.assertEqual(downloaded.read_bytes(), payload)

                bad_info = {**info, "sha256": "0" * 64}
                downloaded.unlink()
                with self.assertRaises(RuntimeError):
                    core.download_app_update(bad_info, dest_dir=Path(tmp))

    def test_app_update_channel_prerelease(self):
        stable_asset = core._platform_release_asset("0.9.9")
        beta_asset = core._platform_release_asset("0.9.10-beta.1")
        beta_url = f"https://example.test/{beta_asset}"
        stable_url = f"https://example.test/{stable_asset}"
        beta_sha = "a" * 64
        stable_sha = "b" * 64
        releases_body = json.dumps([
            {"tag_name": "v0.9.10-beta.1", "draft": False, "prerelease": True,
             "assets": [{"name": beta_asset, "browser_download_url": beta_url}]},
            {"tag_name": "v0.9.9", "draft": False, "prerelease": False,
             "assets": [{"name": stable_asset, "browser_download_url": stable_url}]},
        ]).encode("utf-8")
        sums_body = f"{beta_sha}  {beta_asset}\n{stable_sha}  {stable_asset}\n".encode("utf-8")

        class FakeResp:
            def __init__(self, url, data=b""):
                self._url = url
                self._data = data
                self._pos = 0
                self.headers = {"Content-Length": str(len(data))}

            def geturl(self):
                return self._url

            def read(self, n=-1):
                if n < 0:
                    chunk, self._pos = self._data[self._pos:], len(self._data)
                    return chunk
                chunk = self._data[self._pos:self._pos + n]
                self._pos += len(chunk)
                return chunk

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=12):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "api.github.com" in url and "/releases" in url and not url.endswith("/SHA256SUMS.txt"):
                return FakeResp(url, releases_body)
            if url.endswith("/SHA256SUMS.txt"):
                return FakeResp(url, sums_body)
            if url.endswith("/releases/latest"):
                return FakeResp("https://github.com/ScikuVRC/luna-benchmark-studio/releases/tag/v0.9.9")
            return FakeResp(url, b"")

        with mock.patch.object(core, "_https_open", side_effect=fake_urlopen):
            info = core.check_app_update(current_version="0.9.9", channel="prerelease")
            self.assertIsNotNone(info)
            self.assertEqual(info["version"], "0.9.10-beta.1")
            self.assertFalse(info["hotfix"])
            if core.WINDOWS:
                self.assertEqual(beta_asset, "Benchmark-Studio-0.9.10-beta.1-win-x64.zip")
            self.assertEqual(info["asset_name"], beta_asset)
            self.assertEqual(info["asset_url"], beta_url)
            self.assertEqual(info["sha256"], beta_sha)
            self.assertIsNone(core.check_app_update(current_version="0.9.10-beta.1", local_sha=beta_sha, channel="prerelease"))
            hot = core.check_app_update(current_version="0.9.10-beta.1", local_sha="1" * 64, channel="prerelease")
            self.assertIsNotNone(hot)
            self.assertTrue(hot["hotfix"])
            self.assertIsNone(core.check_app_update(current_version="0.9.10-beta.2", channel="prerelease"))
            grad = core.check_app_update(current_version="0.9.9-beta.1", local_sha="1" * 64)
            self.assertIsNotNone(grad)
            self.assertEqual(grad["version"], "0.9.9")
            self.assertFalse(grad["hotfix"])

    def test_app_update_prerelease_windows_asset_fallback(self):
        if not core.WINDOWS:
            self.skipTest("Windows only")

        class FakeResp:
            def __init__(self, url, data=b""):
                self._url = url
                self._data = data
                self._pos = 0
                self.headers = {"Content-Length": str(len(data))}

            def geturl(self):
                return self._url

            def read(self, n=-1):
                if n < 0:
                    chunk, self._pos = self._data[self._pos:], len(self._data)
                    return chunk
                chunk = self._data[self._pos:self._pos + n]
                self._pos += len(chunk)
                return chunk

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        legacy = "Benchmark-Studio-0.9.10-beta.1-win-x64.exe"
        zipped = "Benchmark-Studio-0.9.10-beta.1-win-x64.zip"
        sha = "c" * 64
        sums_body = f"{sha}  {legacy}\n{sha}  {zipped}\n".encode("utf-8")

        def run_with(asset_names):
            assets = [{"name": name, "browser_download_url": f"https://example.test/{name}"}
                      for name in asset_names]
            releases_body = json.dumps([
                {"tag_name": "v0.9.10-beta.1", "draft": False, "prerelease": True, "assets": assets},
            ]).encode("utf-8")

            def fake_urlopen(req, timeout=12):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                if "api.github.com" in url:
                    return FakeResp(url, releases_body)
                if url.endswith("/SHA256SUMS.txt"):
                    return FakeResp(url, sums_body)
                return FakeResp(url, b"")

            with mock.patch.object(core, "_https_open", side_effect=fake_urlopen):
                return core.check_app_update(current_version="0.9.9", channel="prerelease")

        legacy_only = run_with([legacy])
        self.assertIsNotNone(legacy_only)
        self.assertEqual(legacy_only["asset_name"], legacy)
        self.assertEqual(legacy_only["asset_url"], f"https://example.test/{legacy}")
        both = run_with([legacy, zipped])
        self.assertIsNotNone(both)
        self.assertEqual(both["asset_name"], zipped)
        self.assertEqual(both["asset_url"], f"https://example.test/{zipped}")

    def test_installed_app_sha_marker_onedir_and_legacy_onefile(self):
        if not core.WINDOWS:
            self.skipTest("Windows only")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            marker = data / "updates" / "installed-release-sha.txt"
            marker.parent.mkdir(parents=True)
            install = root / "app"
            install.mkdir()
            exe = install / "Benchmark Studio.exe"
            exe.write_bytes(b"fake-onefile-exe")
            marker_sha = "ab" * 32
            marker.write_text(marker_sha + "\n", encoding="utf-8")
            with mock.patch.object(core, "DATA", data), \
                    mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable", str(exe)):
                # (a) Marker wins when present.
                self.assertEqual(core._installed_app_sha(), marker_sha)
                # (b) Onedir without marker -> "" (never compare inner exe to zip sums).
                marker.unlink()
                (install / "_internal").mkdir()
                self.assertEqual(core._installed_app_sha(), "")
                # (c) Legacy onefile (no _internal) -> exe sha.
                (install / "_internal").rmdir()
                self.assertEqual(core._installed_app_sha(), core.file_sha256(exe).lower())

    def test_release_link_normalizes_github_subpaths(self):
        self.assertEqual(
            core.source_revision("https://github.com/motherforge/mothercore/releases", "v0.2.3"),
            ("https://github.com/motherforge/mothercore", "v0.2.3"),
        )
        self.assertEqual(
            core.source_revision("https://github.com/motherforge/mothercore/releases/latest", ""),
            ("https://github.com/motherforge/mothercore", ""),
        )
        self.assertEqual(
            core.source_revision("https://github.com/motherforge/mothercore/releases/tag/v0.2.3", ""),
            ("https://github.com/motherforge/mothercore", "v0.2.3"),
        )
        self.assertEqual(
            core.source_revision("https://github.com/motherforge/mothercore/tree/main", ""),
            ("https://github.com/motherforge/mothercore", "main"),
        )

    def test_start_activity_quotes_spaced_path_for_elevated_start_process(self):
        with tempfile.TemporaryDirectory(prefix="Benchmark Studio ") as tmp:
            root = Path(tmp)
            with mock.patch("subprocess.Popen") as popen_mock:
                core.start_activity(root, "", "mothercore", elevated=True, fresh=False)
                popen_mock.assert_called_once()
                cmd = popen_mock.call_args[0][0]
                broker = cmd[-1]
                launcher = root / "scripts" / ".luna-run.ps1"
                self.assertIn(f"'\"{launcher}\"'", broker)

    def test_activity_pass_repair_quotes_nested_launcher_and_reports_failure(self):
        with tempfile.TemporaryDirectory(prefix="Benchmark Studio ") as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            path = scripts / "bench.ps1"
            with zipfile.ZipFile(core.BUNDLE) as bundle:
                path.write_bytes(bundle.read("activity-bench-kit/scripts/bench.ps1"))
            core.repair_activity_pass_launcher(root)
            fixed = core.read_text(path)
            self.assertIn(r"""'-File', "`"$Play`"" """.rstrip(), fixed)
            self.assertIn("$launcher.HasExited -and $launcher.ExitCode -ne 0", fixed)
            self.assertIn("Get-Content -LiteralPath $launchError -Tail 6", fixed)
            core.repair_activity_pass_launcher(root)
            self.assertEqual(core.read_text(path), fixed)

    def test_gpu_tool_guards_repair_unguarded_nvidia_smi_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            with zipfile.ZipFile(core.BUNDLE) as bundle:
                for name in ("bench.ps1", "pc_info.ps1"):
                    (scripts / name).write_bytes(bundle.read(f"activity-bench-kit/scripts/{name}"))
            core.repair_activity_gpu_tool_guards(root)
            bench = core.read_text(scripts / "bench.ps1")
            pc_info = core.read_text(scripts / "pc_info.ps1")
            self.assertIn("Get-Command nvidia-smi -ErrorAction SilentlyContinue", bench)
            self.assertIn("Get-Command nvidia-smi -ErrorAction SilentlyContinue", pc_info)
            self.assertNotIn("$q = & nvidia-smi", bench)
            self.assertNotIn("$nv = & nvidia-smi", pc_info)
            core.repair_activity_gpu_tool_guards(root)
            self.assertEqual(core.read_text(scripts / "bench.ps1"), bench)
            self.assertEqual(core.read_text(scripts / "pc_info.ps1"), pc_info)

    def test_console_mode_snippet_uses_uint_literal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "Start-Bench.ps1"
            path.write_text("if (GetConsoleMode(h, out m)) SetConsoleMode(h, m & ~0x0040);\n", encoding="utf-8-sig")
            core.repair_activity_start_launcher(root)
            fixed = core.read_text(path)
            self.assertIn("SetConsoleMode(h, m & ~0x40u)", fixed)
            self.assertNotIn("~0x0040", fixed)
        with tempfile.TemporaryDirectory(prefix="Benchmark Studio ") as tmp:
            root = Path(tmp)
            with mock.patch("subprocess.Popen"):
                core.start_activity(root, "", "mothercore", elevated=True, fresh=False)
            launcher = core.read_text(root / "scripts" / ".luna-run.ps1")
            self.assertIn("SetConsoleMode(h, m & ~0x40u)", launcher)
            self.assertNotIn("~0x0040", launcher)

    def test_native_environment_puts_windows_powershell_modules_first(self):
        if not core.WINDOWS:
            self.skipTest("Windows only")
        ps7_path = r"C:\Program Files\PowerShell\7\Modules"
        inbox = r"\WindowsPowerShell\v1.0\Modules"
        # Inherited keys may be upper-case (as pwsh leaves them); the rewrite must still find them.
        with mock.patch.dict(core.os.environ, {"PSMODULEPATH": ps7_path + ";C:\\assistant\\Modules"}, clear=True):
            env = core.native_environment()
        entries = env["PSModulePath"].split(";")
        self.assertTrue(entries[0].endswith(inbox), entries)
        self.assertIn(ps7_path, entries)
        self.assertIn(r"C:\assistant\Modules", entries)
        self.assertNotIn("PSMODULEPATH", env)
        # An explicit override still wins.
        self.assertEqual(core.native_environment({"PSModulePath": "X"})["PSModulePath"], "X")

    def test_studio_setup_download_suppresses_curl_progress_error(self):
        # curl's progress meter on stderr must not terminate PS 5.1 setup (ErrorActionPreference=Stop).
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "setup.ps1"
            with zipfile.ZipFile(core.BUNDLE) as bundle:
                path.write_bytes(bundle.read("activity-bench-kit/scripts/setup.ps1"))
            script = core.studio_setup_script(core.read_text(path))
        self.assertIn("'-fsSL'", script)
        self.assertIn("'--proto', '=https'", script)
        self.assertIn("-notlike 'https://*'", script)
        self.assertIn("no protocol flag for redirects", script)
        self.assertIn("$ErrorActionPreference = 'Continue'", script)
        self.assertNotIn("'-fSL',", script)

    def test_parse_semver_four_segment(self):
        self.assertEqual(core.parse_semver("0.3.0.1"), (0, 3, 0, 1))
        self.assertGreater(core.version_key("0.3.0.1"), core.version_key("0.3.0"))
        self.assertLess(core.version_key("0.3.0.1"), core.version_key("0.3.1"))
        self.assertEqual(core.parse_semver("0.3.0.1-beta.1"), (0, 3, 0, 1))

    def test_core_version_helpers_are_bench_versions_functions(self):
        # Seam-1: bench_core re-exports these by from-import, so the objects
        # reached through core must be the bench_versions functions themselves.
        self.assertIs(core.parse_semver, bench_versions.parse_semver)
        self.assertIs(core.version_key, bench_versions.version_key)
        self.assertIs(core.is_prerelease_version, bench_versions.is_prerelease_version)

    def test_patching_core_parse_semver_does_not_change_core_version_key(self):
        # Pinned narrowing: bench_versions.version_key resolves parse_semver
        # in bench_versions' own module globals, so patching
        # bench_core.parse_semver only affects direct core.parse_semver
        # callers. Pin current behavior; any change here is deliberate.
        with mock.patch.object(core, "parse_semver", return_value=(9, 9, 9, 9)) as patched:
            self.assertEqual(core.parse_semver("0.1.1"), (9, 9, 9, 9))
            patched.assert_called_once_with("0.1.1")
            self.assertEqual(core.version_key("0.1.1"), (0, 1, 1, 0, 1, ()))
            self.assertIsNone(core.version_key("not-a-version"))

    def test_open_path_stringifies(self):
        if not core.WINDOWS:
            self.skipTest("Windows only")
        target = Path("C:/Users/x/AppData/Local/Benchmark Studio/kits/abc")
        with mock.patch("os.startfile") as startfile:
            core.open_path(target)
        startfile.assert_called_once_with(str(target))

    def test_parse_gpu_hang_events(self):
        result = core.parse_gpu_hang_events([
            {"id": 153, "time": "2026-12-14T19:06:52"},
            {"id": 41, "time": "2026-12-14T19:56:00"},
        ])
        self.assertIsNotNone(result)
        self.assertEqual(result["boot"], "2026-12-14T19:56:00")
        self.assertEqual(result["hang"], "2026-12-14T19:06:52")
        self.assertIsNone(core.parse_gpu_hang_events([{"id": 153, "time": "2026-12-14T19:06:52"}]))
        self.assertIsNone(core.parse_gpu_hang_events([
            {"id": 41, "time": "2026-12-15T03:00:00"},
            {"id": 153, "time": "2026-12-14T19:00:00"},
        ]))

    def test_read_json_permission_denied_returns_default(self):
        with mock.patch.object(core, "read_text", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(core.read_json(Path("run-info.json"), {}), {})
            self.assertIsNone(core.read_json(Path("run-info.json")))

    def test_parse_gpu_hang_events_window(self):
        rows = [
            {"id": 153, "time": "2026-12-14T19:06:52"},
            {"id": 41, "time": "2026-12-14T19:56:00"},
        ]
        # Hang predates the recorded run window: not attributed to the session.
        self.assertIsNone(core.parse_gpu_hang_events(
            rows, since=core.datetime.fromisoformat("2026-12-14T20:00:00")))
        # Hang after the run finished: excluded too.
        self.assertIsNone(core.parse_gpu_hang_events(
            rows, since=core.datetime.fromisoformat("2026-12-14T18:00:00"),
            until=core.datetime.fromisoformat("2026-12-14T19:00:00")))
        # Hang inside the window: reported.
        result = core.parse_gpu_hang_events(
            rows, since=core.datetime.fromisoformat("2026-12-14T18:00:00"),
            until=core.datetime.fromisoformat("2026-12-14T20:00:00"))
        self.assertIsNotNone(result)
        self.assertEqual(result["hang"], "2026-12-14T19:06:52")

    def test_run_marker_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(core, "DATA", Path(tmp)):
                self.assertIsNone(core._run_marker_window())
                core._record_run_marker(Path(tmp))
                window = core._run_marker_window()
                self.assertIsNotNone(window)
                since, until = window
                self.assertIsNone(until)
                self.assertTrue(str(since).startswith(str(core.datetime.now().date())))
                core.finish_run_marker()
                since2, until2 = core._run_marker_window()
                self.assertEqual(since, since2)
                self.assertIsNotNone(until2)
                self.assertGreaterEqual(until2, since2)

    def test_latest_upstream_ref_and_resolve(self):
        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://github.com/skuza-oss/vodka/releases/tag/v0.7.5"

        row = ["vodka", "vodka", "https://github.com/skuza-oss/vodka", "v0.2.2", "NVIDIA", "auto"]
        core._LATEST_REF_CACHE.clear()
        self.addCleanup(core._LATEST_REF_CACHE.clear)
        with mock.patch.object(core, "_https_open", return_value=FakeResp()):
            self.assertEqual(core.latest_upstream_ref(row[2]), "v0.7.5")
            self.assertEqual(core.resolve_catalog_ref(row), "v0.7.5")
        core._LATEST_REF_CACHE.clear()
        with mock.patch.object(core, "_https_open",
                               side_effect=core.urllib.error.URLError("offline")):
            self.assertIsNone(core.latest_upstream_ref(row[2]))
            self.assertEqual(core.resolve_catalog_ref(row), "v0.2.2")

    def test_recent_result_zips_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(core.recent_result_zips(root), [])
            zips = root / "zips"
            zips.mkdir()
            older = zips / "old-ss.zip"
            newer = zips / "new-sx.zip"
            older.write_bytes(b"old")
            newer.write_bytes(b"newer-data")
            import os as _os
            _os.utime(older, (1000000000, 1000000000))
            _os.utime(newer, (1700000000, 1700000000))
            (zips / "ignore.txt").write_text("x")
            got = core.recent_result_zips(root)
            self.assertEqual([g["name"] for g in got], ["new-sx.zip", "old-ss.zip"])
            self.assertEqual(got[0]["size"], len(b"newer-data"))

    def test_latest_release_via_api_picks_platform_asset(self):
        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return json.dumps({
                    "tag_name": "v0.1.6", "draft": False, "prerelease": False,
                    "assets": [
                        {"name": "Benchmark-Studio-0.1.6-win-x64.zip",
                         "browser_download_url": "https://example.invalid/Benchmark-Studio-0.1.6-win-x64.zip"},
                        {"name": "LUNA-Benchmark-Studio-0.1.6-linux-x86_64.tar.gz",
                         "browser_download_url": "https://example.invalid/LUNA-Benchmark-Studio-0.1.6-linux-x86_64.tar.gz"},
                        {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.invalid/SHA256SUMS.txt"},
                    ],
                }).encode()

        with mock.patch.object(core, "_https_open", return_value=FakeResp()):
            tag, url = core._latest_release_via_api("ScikuVRC/luna-benchmark-studio", {})
        self.assertEqual(tag, "v0.1.6")
        # _latest_release_via_api picks the host platform's asset
        # (_platform_release_asset); expect that platform's name, not the
        # Windows asset on every platform.
        expected_asset = (
            "Benchmark-Studio-0.1.6-win-x64.zip" if core.WINDOWS
            else "LUNA-Benchmark-Studio-0.1.6-linux-x86_64.tar.gz")
        self.assertTrue(url.endswith(expected_asset), url)
        with mock.patch.object(core, "_https_open",
                               side_effect=core.urllib.error.URLError("offline")):
            self.assertEqual(core._latest_release_via_api("ScikuVRC/luna-benchmark-studio", {}), (None, ""))

    def test_start_activity_elevated_preserves_working_directory(self):
        with tempfile.TemporaryDirectory(prefix="Benchmark Studio ") as tmp:
            root = Path(tmp)
            with mock.patch("subprocess.Popen") as popen_mock:
                core.start_activity(root, "", "mothercore", elevated=True, fresh=False)
                broker = popen_mock.call_args[0][0][-1]
                self.assertIn("-WorkingDirectory", broker)
                self.assertIn(str(root), broker)

    def test_start_launcher_repair_working_directory_and_loud_game_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "Start-Bench.ps1"
            path.write_text(
                ")\n$dir = $PSScriptRoot\n"
                "try { Start-Process powershell -Verb RunAs -ArgumentList $argList -ErrorAction Stop | Out-Null }\n"
                "if (-not ($GameExe -and (Test-Path $GameExe))) { \"Game not found ('$GameExe'): run '1 - Setup.cmd' first.\"; return }\n",
                encoding="utf-8")
            core.repair_activity_start_launcher(root)
            fixed = core.read_text(path)
            self.assertIn("-WorkingDirectory $dir", fixed)
            self.assertIn("STOP: Game not found", fixed)
            self.assertIn("exit 1", fixed)
            self.assertIn("LunaConsoleMode", fixed)
            core.repair_activity_start_launcher(root)
            self.assertEqual(core.read_text(path), fixed)

    def test_parse_gpu_reset_events(self):
        self.assertEqual(core.parse_gpu_reset_events([
            {"id": 153, "time": "2026-12-14T22:13:00"},
            {"id": 41, "time": "2026-12-14T23:00:00"},
            {"id": 153, "time": "2026-12-14T23:01:00"},
            {"id": 153, "time": "2026-12-14T22:39:00"},
        ]), "2026-12-14T23:01:00")
        self.assertIsNone(core.parse_gpu_reset_events([]))
        self.assertIsNone(core.parse_gpu_reset_events([{"id": 153}, {"id": "x", "time": "x"}]))

    def test_start_activity_non_elevated_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch("subprocess.Popen") as popen_mock:
                core.start_activity(root, "", "", elevated=False, fresh=False)
                popen_mock.assert_called_once()
                self.assertEqual(popen_mock.call_args.kwargs.get("creationflags"), core.HIDDEN)
            with mock.patch("subprocess.Popen") as popen_mock:
                core.start_activity(root, "", "", elevated=True, fresh=False)
                popen_mock.assert_called_once()
                self.assertEqual(popen_mock.call_args.kwargs.get("creationflags"), core.HIDDEN)
            body = core.read_text(root / "scripts" / ".luna-run.ps1")
            self.assertNotIn("Read-Host", body)
            self.assertIn("icacls", body)
            self.assertIn("LunaConsoleMode", body)
            self.assertIn("SetConsoleMode", body)

    def test_git_status_dirty_ignores_untracked(self):
        self.assertFalse(core._git_status_dirty(""))
        self.assertFalse(core._git_status_dirty("?? build-beta4/\n?? dist-beta4/\n"))
        self.assertTrue(core._git_status_dirty(" M bench_core.py\n"))
        self.assertTrue(core._git_status_dirty("?? new.txt\n M bench_core.py\n"))
        self.assertFalse(core._git_status_dirty(None))

    def test_windows_updater_stages_in_install_directory_and_preserves_target_name(self):
        with tempfile.TemporaryDirectory(prefix="Studio % Test ") as tmp:
            root = Path(tmp)
            exe = root / "Custom Studio.exe"
            package = root / "studio.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("Benchmark Studio.exe", b"exe")
                archive.writestr("_internal/runtime.dll", b"dll")
            with mock.patch.object(core, "DATA", root / "data"), \
                    mock.patch.object(core, "WINDOWS", True), \
                    mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(core.subprocess, "Popen") as launch:
                self.assertEqual(core.apply_app_update(package, target_exe=exe, pid=12345), "restarting")
            command = launch.call_args.args[0]
            script = Path(command[-1])
            # The product resolves paths before staging; resolve both sides
            # so the comparison holds when the temp root is spelled with an
            # 8.3 short name (RUNNER~1) instead of the long name.
            self.assertEqual(script.parent.parent.resolve(), root.resolve())
            self.assertEqual(launch.call_args.kwargs["cwd"].resolve(), root.parent.resolve())
            config = json.loads((script.parent / "update.json").read_text(encoding="utf-8"))
            self.assertEqual(config["pid"], 12345)
            self.assertEqual(config["target"], str(exe.resolve()))
            self.assertEqual(config["sha"], core.file_sha256(package).lower())
            self.assertTrue((Path(config["payload"]) / "_internal" / "runtime.dll").is_file())

    def test_update_download_requires_checksum_and_retries_short_response(self):
        from io import BytesIO

        content = b"complete update"
        short = BytesIO(content[:4])
        complete = BytesIO(content)
        for response in (short, complete):
            response.headers = {"Content-Length": str(len(content))}
        info = {"asset_name": "update.zip", "asset_url": "https://example.test/update.zip"}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(core, "_https_open", side_effect=[short, complete]) as urlopen, \
                mock.patch.object(core.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "missing a SHA-256"):
                core.download_app_update(info, dest_dir=tmp)
            urlopen.assert_not_called()
            info["sha256"] = hashlib.sha256(content).hexdigest()
            self.assertEqual(core.download_app_update(info, dest_dir=tmp).read_bytes(), content)
            self.assertEqual(urlopen.call_count, 2)
            self.assertEqual([file.name for file in Path(tmp).iterdir()], ["update.zip"])

    def test_linux_folder_update_replaces_runtime_and_rolls_back_on_launch_failure(self):
        import tarfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = root / "payload"
            install = root / "install"
            for folder, build in ((payload, "new"), (install, "old")):
                runtime = folder / "_internal"
                runtime.mkdir(parents=True)
                (runtime / f"{build}.dat").write_text(build, encoding="utf-8")
                (folder / "luna-benchmark-studio").write_text(build, encoding="utf-8")
            package = root / "update.tar.gz"
            with tarfile.open(package, "w:gz") as archive:
                archive.add(payload, arcname="Studio")
            target = install / "luna-benchmark-studio"
            with mock.patch.object(core.subprocess, "Popen", side_effect=OSError("launch failed")):
                with self.assertRaisesRegex(OSError, "launch failed"):
                    core._apply_linux_update(package, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            self.assertTrue((install / "_internal" / "old.dat").is_file())
            with mock.patch.object(core.subprocess, "Popen"):
                self.assertEqual(core._apply_linux_update(package, target), "restarting")
            self.assertEqual(target.read_text(encoding="utf-8"), "new")
            self.assertEqual([item.name for item in (install / "_internal").iterdir()], ["new.dat"])

    def test_extract_update_zip_folder_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            good_zip = root / "good.zip"
            with zipfile.ZipFile(good_zip, "w") as archive:
                archive.writestr("Benchmark Studio/Benchmark Studio.exe", b"exe")
                archive.writestr("Benchmark Studio/_internal/x.bin", b"bin")
            with mock.patch.object(core, "DATA", data):
                appdir = core._extract_update_zip(good_zip)
                self.assertEqual(appdir.name, "Benchmark Studio")
                self.assertTrue((appdir / "Benchmark Studio.exe").is_file())
                self.assertTrue((appdir / "_internal").is_dir())
            bad_zip = root / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as archive:
                archive.writestr("readme.txt", b"nope")
            with mock.patch.object(core, "DATA", data):
                with self.assertRaises(RuntimeError):
                    core._extract_update_zip(bad_zip)
            no_internal = root / "no_internal.zip"
            with zipfile.ZipFile(no_internal, "w") as archive:
                archive.writestr("Benchmark Studio.exe", b"exe")
            with mock.patch.object(core, "DATA", data):
                with self.assertRaises(RuntimeError):
                    core._extract_update_zip(no_internal)


    def _temp_project(self, tmp):
        root = Path(tmp) / "kit"
        (root / "builds").mkdir(parents=True)
        (root / "builds" / "catalog.txt").write_text("# name|display|source|version|gpu|launcher\n", encoding="utf-8")
        (root / "queue.txt").write_text("# queue\n", encoding="utf-8")
        return {"name": "test kit", "root": str(root), "mode": "activity", "build_dir": str(Path(tmp) / "builds"),
                "game": "", "presentmon": "", "source": "", "ref": "", "code": "", "only": "",
                "test_kit": "standard", "run_queue": [], "local_builds": [], "imports": []}

    def test_batch_source_entries_and_catalog_sources(self):
        entries = core.parse_source_entries(
            "https://github.com/Owner/One, https://github.com/Owner/Two@v1.2.3\n"
            "https://github.com/Owner/Three/tree/main; # ignored\nnot-a-url")
        self.assertEqual(entries[0], ("https://github.com/Owner/One", ""))
        self.assertEqual(entries[1], ("https://github.com/Owner/Two", "v1.2.3"))
        self.assertEqual(len(entries), 4)
        with tempfile.TemporaryDirectory() as tmp:
            project = self._temp_project(tmp)
            slugs = core.add_catalog_sources(project, "https://github.com/acme/larp-rtx, https://github.com/acme/funk-larp@v2")
            self.assertEqual(len(slugs), 2)
            rows = core.catalog(Path(project["root"]))
            self.assertEqual({row[0] for row in rows}, set(slugs))
            self.assertEqual([(r[2], r[3]) for r in rows], [("https://github.com/acme/larp-rtx", ""),
                                                             ("https://github.com/acme/funk-larp", "v2")])
            self.assertEqual(slugs, ["larp-rtx", "funk-larp"])

    def test_run_queue_reorder_pause_remove_and_test_kit(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self._temp_project(tmp)
            core.set_project_test_kit(project, "FairBench Kit")
            self.assertEqual(core.project_test_kit(project), "fairbench")
            a = core.queue_add_item(project, "a", name="A", revision="v1", profile="sx", test_kit="fairbench")
            b = core.queue_add_item(project, "b", name="B", revision="v2", profile="series-s", test_kit="standard")
            self.assertEqual(a["profile"], "series-x")
            self.assertEqual([i["id"] for i in project["run_queue"]], [a["id"], b["id"]])
            core.queue_move_item(project, b["id"], -1)
            self.assertEqual([i["slug"] for i in project["run_queue"]], ["b", "a"])
            core.queue_set_paused(project, a["id"], True)
            self.assertEqual([i["slug"] for i in core.runnable_queue_items(project)], ["b"])
            core.queue_update_item(project, b["id"], profile="series-x", test_kit="fairbench")
            self.assertEqual(project["run_queue"][0]["profile"], "series-x")
            self.assertEqual(project["run_queue"][0]["test_kit"], "fairbench")
            core.queue_remove_item(project, a["id"])
            self.assertEqual(len(project["run_queue"]), 1)

    def test_import_kit_extracts_visible_folder_beside_game_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = root / "game" / "game.exe"
            game.parent.mkdir()
            game.write_bytes(b"game")
            source = root / "my-kit.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("kit/benchkit.json", json.dumps(core.starter_manifest()))
                archive.writestr("kit/saves/readme.txt", "save")
            project = core.import_kit(source, "My Kit", game_exe=str(game))
            kit_root = Path(project["root"])
            self.assertEqual(kit_root.parent.resolve(), game.parent.resolve())
            self.assertTrue(kit_root.name.startswith("LunaKit-"))
            self.assertTrue(project["visible"])
            self.assertTrue((kit_root / "benchkit.json").is_file())
            self.assertTrue((kit_root / "saves" / "readme.txt").is_file())

    def test_register_local_build_relocates_by_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self._temp_project(tmp)
            first = Path(tmp) / "download" / "larp-rtx.exe"
            first.parent.mkdir()
            first.write_bytes(b"compiled-larp-build")
            slug = core.register_local_build(project, first)
            entry = core.find_local_build(project, slug)
            self.assertEqual(entry["family"], "larp")
            self.assertEqual(entry["exe"], str(first.resolve()))
            moved = Path(tmp) / "organized" / "renamed.exe"
            moved.parent.mkdir()
            first.rename(moved)
            same_slug = core.register_local_build(project, moved)
            self.assertEqual(same_slug, slug)
            self.assertEqual(len(core.local_builds(project)), 1)
            self.assertEqual(Path(core.find_local_build(project, slug)["exe"]), moved.resolve())
            self.assertIn(str(first.resolve()), core.find_local_build(project, slug)["previousPaths"])
            self.assertEqual(core.resolve_build(project, slug)["exe"], moved.resolve())

    def test_larp_family_and_prefix_detection(self):
        self.assertEqual(core.detect_build_family("F:/games/larp-rtx.exe"), "larp")
        self.assertEqual(core.detect_build_family("funk-larp.exe", name="Funk Larp"), "larp")
        self.assertEqual(core.detect_env_prefix("Larp.exe"), "LARP")
        self.assertEqual(core.detect_env_prefix("LarpRTX.exe"), "LARP")
        self.assertEqual(core.detect_env_prefix("funk-larp.exe"), "FUNK_LARP")
        self.assertEqual(core.detect_env_prefix("x.exe", info={"envPrefix": "clancy"}), "CLANCY")
        self.assertEqual(core.detect_env_prefix("victory-rtx.exe"), "VICTORY")

    def test_recent_failed_runs_and_gate_receipt_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            failed = root / "failed_runs" / "fairbench_x_1_series-s_2026"
            failed.mkdir(parents=True)
            core.write_json(failed / "CANCELLED.json", {"overallStatus": "CANCELLED", "failureKind": "CRASHED",
                                                       "stopReason": "Process exited unexpectedly"})
            rows = core.fairbench_failed_runs(root)
            self.assertEqual(rows[0]["name"], failed.name)
            self.assertEqual(rows[0]["failureKind"], "CRASHED")
            archive_path = root / "result.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("gate_receipt.json", json.dumps({
                    "overall": "PASS", "runStatus": "COMPLETED",
                    "gates": {key: {"status": "PASS"} for key in core.FAIRBENCH_GATE_KEYS}}))
                archive.writestr("fair.json", json.dumps({"consoleValuesHeld": True}))
                archive.writestr("results_screen.json", json.dumps({
                    "schema": "fairbench_results_screen_v1",
                    "results": {"Average FPS": 60.0, "Number of Frames": 5400},
                    "integrityGateStrip": {"G1": "PASS", "fairbench_director.dll SHA-256": "ABC"}}))
                archive.writestr("openworld.json", json.dumps({"avg_fps": 60, "frame_times": {"avg_fps": 60, "p99_ms": 16}}))
            gates = core.read_fairbench_gates(archive_path)
            self.assertEqual(gates["gate_overall"], "PASS")
            self.assertEqual(gates["gates"]["G4"], "PASS")
            self.assertTrue(gates["console_values_held"])
            self.assertEqual(gates["results_screen"]["results"]["Average FPS"], 60.0)
            records = core.zip_results(archive_path)
            self.assertTrue(records)
            self.assertEqual(records[0]["gates"]["Item5"], "PASS")
            self.assertTrue(records[0]["console_values_held"])
            self.assertEqual(records[0]["fairbench"]["results_screen"]["results"]["Number of Frames"], 5400)

    def test_fairbench_output_parse_and_cancel_collection(self):
        text = "\x1b[32mFAIRBENCH_ZIP=D:\\out\\fairbench_x.zip\x1b[0m\n"
        self.assertEqual(core.parse_fairbench_output(text)["zip"], "D:\\out\\fairbench_x.zip")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "run.log"
            failed = root / "failed_runs" / "run1"
            failed.mkdir(parents=True)
            log.write_text(f"FAIRBENCH_CANCELLED={failed}\n", encoding="utf-8")
            result = core.collect_fairbench_result({"log": log, "root": root, "started": 0}, 0)
            self.assertEqual(result["status"], "CANCELLED")
            self.assertEqual(result["failed_run_dir"], str(failed))
            project = self._temp_project(tmp)
            self.assertEqual(core.pull_fairbench_result(project, result), "")
            self.assertEqual(project["imports"], [])
            log.write_text("FAIRBENCH_CANCELLED=x\n", encoding="utf-8")
            result = core.collect_fairbench_result({"log": log, "root": root, "started": 0}, 2)
            self.assertEqual(result["status"], "CANCELLED")

    def test_gate_reject_verdict_has_distinct_style(self):
        # audit_gates.ps1 overall verdicts are PASS, HOLD and REJECT; per-gate
        # statuses are PASS, FAIL and HOLD. REJECT used to render muted.
        self.assertEqual(gate_strip_tag("REJECT"), "reject")
        self.assertEqual(gate_strip_tag("PASS"), "pass")
        self.assertEqual(gate_strip_tag("FAIL"), "fail")
        self.assertEqual(gate_strip_tag("HOLD"), "hold")
        self.assertEqual(gate_strip_tag("true"), "pass")

        class FakeLabel:
            def __init__(self):
                self.configured = {}

            def configure(self, **kwargs):
                self.configured.update(kwargs)

        studio = object.__new__(Studio)
        studio.theme = THEMES[DEFAULT_THEME]
        labels = {key: FakeLabel() for key in ("gate_overall", "G1", "G2", "G3", "G4", "Item5",
                                               "consoleValuesHeld")}
        studio.gate_labels = labels
        studio.results_screen_text = None
        studio.result_rows = None
        studio.filtered = lambda selected=False: []
        studio.records = [{"gate_overall": "REJECT",
                           "gates": {key: "PASS" for key in core.FAIRBENCH_GATE_KEYS},
                           "console_values_held": True}]
        Studio.render_gate_summary(studio)
        self.assertEqual(labels["gate_overall"].configured.get("text"), "REJECT")
        self.assertEqual(labels["gate_overall"].configured.get("fg"), studio.palette.danger)
        self.assertNotEqual(labels["gate_overall"].configured.get("fg"), studio.palette.muted)

    def _write_zip(self, path, entries):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as archive:
            for name, payload in entries.items():
                archive.writestr(name, json.dumps(payload))

    def test_fairbench_cancelled_wins_over_old_zip_and_exit_zero(self):
        # run_fairbench.ps1 has no exit statement, so a cancelled run can
        # exit 0; FAIRBENCH_CANCELLED must win over a previous run's ZIP.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            old_zip = out / "fairbench_old_1_series-s.zip"
            self._write_zip(old_zip, {"results_screen.json": {"schema": "fairbench_results_screen_v1"}})
            core.write_json(out / "fairbench_old_1_series-s_20261216_090000.ready",
                            {"runId": "fairbench_old_1_series-s_20261216_090000",
                             "zipPath": str(old_zip), "overallStatus": "COMPLETED"})
            failed = root / "failed_runs" / "run1"
            failed.mkdir(parents=True)
            log = root / "run.log"
            log.write_text(f"FAIRBENCH_CANCELLED={failed}\n", encoding="utf-8")
            result = core.collect_fairbench_result(
                {"log": log, "root": root, "started": 0, "stamp": "20261217_100000"}, 0)
            self.assertEqual(result["status"], "CANCELLED")
            self.assertEqual(result["zip_path"], "")

    def test_fairbench_collect_prefers_own_stamp_ready_over_newer_other_zip(self):
        # Kit layout (run_fairbench.ps1): <runId>.ready only in out/, ZIP
        # mirrored into out/ and zips/. With this run's stamp known, collect
        # must take its own .ready and never a different run's newest ZIP.
        manifest = {"runId": "fairbench_a_1_series-s_20261217_100000", "profile": "series-s",
                    "buildName": "a", "commitId": "1", "startedUtc": "2026-12-17T10:00:00Z",
                    "exeSha256": "AAA"}
        summary = {"runId": manifest["runId"], "overallStatus": "COMPLETED",
                   "completedPasses": ["pass0_prologue"], "skippedPasses": []}
        screen = {"schema": "fairbench_results_screen_v1"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            zip_a = out / "fairbench_a_1_series-s.zip"
            zip_b = out / "fairbench_b_2_series-s.zip"
            self._write_zip(zip_a, {"manifest.json": manifest, "run_summary.json": summary,
                                    "results_screen.json": screen})
            self._write_zip(zip_b, {"manifest.json": {"runId": "fairbench_b_2_series-s_20261217_110000"},
                                    "results_screen.json": screen})
            ready_a = out / "fairbench_a_1_series-s_20261217_100000.ready"
            ready_b = out / "fairbench_b_2_series-s_20261217_110000.ready"
            core.write_json(ready_a, {"runId": manifest["runId"], "zipPath": str(zip_a),
                                      "overallStatus": "COMPLETED"})
            core.write_json(ready_b, {"runId": "fairbench_b_2_series-s_20261217_110000",
                                      "zipPath": str(zip_b), "overallStatus": "COMPLETED"})
            old = 1_700_000_000
            os.utime(zip_a, (old, old))
            os.utime(ready_a, (old, old))
            os.utime(zip_b, (old + 100, old + 100))
            os.utime(ready_b, (old + 100, old + 100))
            log = root / "run.log"
            log.write_text("", encoding="utf-8")
            result = core.collect_fairbench_result(
                {"log": log, "root": root, "started": 0, "stamp": "20261217_100000"}, 0)
            self.assertEqual(result["status"], "COMPLETED")
            self.assertEqual(result["zip_path"], str(zip_a))
            self.assertEqual(result["kit_version"], "fairbench_results_screen_v1")
            self.assertEqual(result["kit_warning"], "")
            self.assertEqual(result["manifest"]["runId"], manifest["runId"])
            self.assertEqual(result["manifest"]["profile"], "series-s")
            self.assertEqual(result["run_summary"]["overallStatus"], "COMPLETED")
            # A stamp with no matching .ready must not fall back to zip_b.
            result = core.collect_fairbench_result(
                {"log": log, "root": root, "started": 0, "stamp": "20261217_120000"}, 0)
            self.assertEqual(result["status"], "INVALID")
            self.assertEqual(result["zip_path"], "")

    def test_fairbench_ready_search_checks_out_and_zips_parents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_mirror = root / "zips" / "fairbench_a_1_series-s.zip"
            self._write_zip(zip_mirror, {"results_screen.json": {"schema": "fairbench_results_screen_v1"}})
            ready = root / "out" / "fairbench_a_1_series-s_20261217_100000.ready"
            ready.parent.mkdir(parents=True, exist_ok=True)
            core.write_json(ready, {"runId": "fairbench_a_1_series-s_20261217_100000",
                                    "zipPath": str(root / "out" / "fairbench_a_1_series-s.zip"),
                                    "overallStatus": "COMPLETED"})
            found = core._latest_fairbench_ready(zip_mirror, since=0, root=root)
            self.assertEqual(found, ready)

    def test_fairbench_collect_schema_warning_is_non_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            core.write_json(root / "benchkit.json", {"version": 2})
            zip_out = root / "out" / "fairbench_a_1_series-s.zip"
            self._write_zip(zip_out, {
                "manifest.json": {"runId": "fairbench_a_1_series-s_20261217_100000",
                                  "profile": "series-s", "buildName": "a", "commitId": "1"},
                "results_screen.json": {"schema": "fairbench_results_screen_v99"}})
            log = root / "run.log"
            log.write_text(f"FAIRBENCH_ZIP={zip_out}\n", encoding="utf-8")
            result = core.collect_fairbench_result({"log": log, "root": root, "started": 0}, 0)
            self.assertEqual(result["status"], "COMPLETED")
            self.assertEqual(result["schema"], "fairbench_results_screen_v99")
            self.assertIn("fairbench_results_screen_v99", result["kit_warning"])
            self.assertIn("benchkit.json", result["kit_warning"])
            self.assertEqual(result["manifest"]["commitId"], "1")

    def test_activity_folder_parses_fair_fields_and_kit_string(self):
        # Shapes from the actiVIty kit: fair/fair.ps1 writes fair.json with
        # consoleValuesHeld/ranOnOwnSettings/restored/findings/imageDetail;
        # Start-Bench.ps1 writes results/run-info.json with a `kit` string.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "results" / "run1"
            folder.mkdir(parents=True)
            core.write_json(folder / "openworld.json",
                            {"avg_fps": 60, "frame_times": {"avg_fps": 60, "p99_ms": 16}})
            core.write_json(folder / "fair.json", {
                "standard": "actiVIty fair test", "console": "series-s", "fps": 60,
                "consoleValuesHeld": True, "ranOnOwnSettings": False,
                "restored": [{"switch": "SOME_SWITCH", "pass": "openworld"}],
                "findings": [{"pass": "openworld", "kind": "shortcut active", "what": "draws dropped"}],
                "imageDetail": {"openworld": 12.3}})
            core.write_json(root / "results" / "run-info.json",
                            {"code": "x", "kit": "2026-12-12-fair-gpu", "started": "2026-12-12T00:00:00"})
            records = core.folder_results(folder, "Current")
            self.assertTrue(records)
            self.assertEqual(records[0]["kit_version"], "2026-12-12-fair-gpu")
            self.assertEqual(records[0]["kit_warning"], "")
            self.assertFalse(records[0]["fair"]["ranOnOwnSettings"])
            self.assertEqual(records[0]["fair"]["restored"][0]["switch"], "SOME_SWITCH")
            self.assertEqual(records[0]["fair"]["findings"][0]["kind"], "shortcut active")
            self.assertEqual(records[0]["fair"]["imageDetail"], {"openworld": 12.3})
            (root / "results" / "run-info.json").unlink()
            records = core.folder_results(folder, "Current")
            self.assertIn("kit version", records[0]["kit_warning"])

    def test_fairbench_zip_parses_manifest_summary_and_schema_guard(self):
        # Shapes from run_fairbench.ps1: manifest.json identifying fields,
        # run_summary.json status fields, fair.json findings, and the
        # results_screen.json schema string.
        with tempfile.TemporaryDirectory() as tmp:
            archive_path = Path(tmp) / "result.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("gate_receipt.json", json.dumps({
                    "overall": "REJECT", "runStatus": "COMPLETED",
                    "gates": {key: {"status": "PASS"} for key in core.FAIRBENCH_GATE_KEYS}}))
                archive.writestr("fair.json", json.dumps({
                    "consoleValuesHeld": False,
                    "findings": [{"kind": "console_values_not_held"}]}))
                archive.writestr("manifest.json", json.dumps({
                    "runId": "fairbench_a_1_series-s_20261217_100000", "profile": "series-s",
                    "buildName": "a", "commitId": "1", "startedUtc": "2026-12-17T10:00:00Z",
                    "exeSha256": "AAA"}))
                archive.writestr("run_summary.json", json.dumps({
                    "runId": "fairbench_a_1_series-s_20261217_100000",
                    "overallStatus": "COMPLETED", "failureKind": "", "stoppedAtPass": "",
                    "completedPasses": ["pass0_prologue"]}))
                archive.writestr("results_screen.json", json.dumps({
                    "schema": "fairbench_results_screen_v99", "results": {"Average FPS": 60.0}}))
                archive.writestr("openworld.json", json.dumps(
                    {"avg_fps": 60, "frame_times": {"avg_fps": 60, "p99_ms": 16}}))
            records = core.zip_results(archive_path)
            self.assertTrue(records)
            record = records[0]
            self.assertEqual(record["gate_overall"], "REJECT")
            self.assertEqual(record["fair"]["findings"], [{"kind": "console_values_not_held"}])
            self.assertFalse(record["fair"]["consoleValuesHeld"])
            self.assertEqual(record["fairbench"]["manifest"]["runId"],
                             "fairbench_a_1_series-s_20261217_100000")
            self.assertEqual(record["fairbench"]["manifest"]["buildName"], "a")
            self.assertNotIn("exeSha256", record["fairbench"]["manifest"])
            self.assertEqual(record["fairbench"]["run_summary"]["overallStatus"], "COMPLETED")
            self.assertEqual(record["kit_version"], "fairbench_results_screen_v99")
            self.assertIn("does not match", record["kit_warning"])

    def test_repair_activity_input_hold_patches_zero_ms_alt_tap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "scripts" / "bench.ps1"
            script.parent.mkdir()
            script.write_text(
                "[BenchWin]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero); "
                "[BenchWin]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)\n", encoding="utf-8")
            core.repair_activity_input_hold(root)
            patched = script.read_text(encoding="utf-8-sig")
            self.assertIn("Start-Sleep -Milliseconds 60", patched)
            self.assertNotIn("[UIntPtr]::Zero); [BenchWin]::keybd_event", patched)

    def test_import_fairbench_kit_visible_and_selectable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = root / "game" / "game.exe"
            game.parent.mkdir()
            game.write_bytes(b"g")
            source = root / "fairbench.zip"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("fairbench-kit/run_fairbench.ps1", "# runner\n")
                archive.writestr("fairbench-kit/config/series_s.json", "{}")
                archive.writestr("fairbench-kit/config/series_x.json", "{}")
            project = core.import_kit(source, "FairBench Kit", game_exe=str(game))
            self.assertEqual(project["kit_mode"], "fairbench")
            self.assertEqual(project["test_kit"], "fairbench")
            self.assertEqual(Path(project["fairbench_root"]).resolve(), Path(project["root"]).resolve())
            self.assertEqual(Path(project["root"]).parent.resolve(), game.parent.resolve())
            self.assertTrue((Path(project["root"]) / "benchkit.json").is_file())
            self.assertEqual(core.fairbench_project_root(project), Path(project["root"]).resolve())

    def test_bundled_fairbench_kit_is_discoverable(self):
        bundled = core.APP / "assets" / "fairbench-kit"
        self.assertTrue((bundled / core.FAIRBENCH_RUNNER).is_file())
        self.assertTrue((bundled / "config" / "series_s.json").is_file())
        self.assertTrue((bundled / "tools" / "fairbench_director.dll").is_file())
        self.assertTrue((bundled / "timelines" / "pass3_city_spline.json").is_file())
        self.assertEqual(core.fairbench_kit_root(), bundled.resolve())

    def test_fairbench_params_passes_larp_prefix_and_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit_root = root / "fairbench-kit"
            kit_root.mkdir()
            (kit_root / core.FAIRBENCH_RUNNER).write_text("# runner\n", encoding="utf-8")
            game = root / "game.exe"
            game.write_bytes(b"game")
            build = root / "larp-rtx.exe"
            build.write_bytes(b"larp")
            project = self._temp_project(tmp)
            project["game"] = str(game)
            project["fairbench_pass_seconds"] = 12
            slug = core.register_local_build(project, build)
            item = core.queue_add_item(project, slug, name="Larp RTX", revision="abc123",
                                       profile="series-x", test_kit="fairbench")
            with mock.patch.dict(core.os.environ, {"LUNA_FAIRBENCH_KIT": str(kit_root)}):
                self.assertEqual(core.fairbench_kit_root(), kit_root.resolve())
                plan = core.build_fairbench_params(project, item)
            self.assertEqual(plan["profile"], "series-x")
            self.assertEqual(plan["params"]["Prefix"], "LARP")
            self.assertEqual(plan["params"]["ExePath"], str(build.resolve()))
            self.assertEqual(plan["params"]["Profile"], "series-x")
            self.assertEqual(plan["params"]["PassDurationSec"], 12)
            self.assertEqual(plan["family"], "larp")

    def test_sha_cache_reuses_unchanged_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "game.exe"
            game.write_bytes(b"game-v1-data")
            project = {"root": tmp, "game": str(game)}
            with mock.patch.object(core, "file_sha256", wraps=core.file_sha256) as hashed:
                checks = core.verify_project_shas(project)
                self.assertEqual([item["key"] for item in checks], ["game"])
                calls = hashed.call_count
                self.assertGreaterEqual(calls, 1)
                core.verify_project_shas(project)
                self.assertEqual(hashed.call_count, calls)
                game.write_bytes(b"game-v2-other")
                info = game.stat()
                os.utime(game, ns=(info.st_atime_ns, info.st_mtime_ns + 5_000_000_000))
                core.verify_project_shas(project)
                self.assertGreater(hashed.call_count, calls)

    def test_stale_running_rows_reset_and_live_job_untouched(self):
        project = {"run_queue": [
            {"id": "a", "status": "running", "last_result": "keep"},
            {"id": "b", "status": "done", "last_result": "ok"},
            {"id": "c", "status": "queued", "last_result": ""},
        ]}
        state = {"projects": [project]}
        self.assertFalse(core.reset_stale_queue_running(state, has_live_job=True))
        self.assertEqual(project["run_queue"][0]["status"], "running")
        self.assertTrue(core.reset_stale_queue_running(state))
        self.assertEqual(project["run_queue"][0]["status"], "queued")
        self.assertEqual(project["run_queue"][0]["last_result"], "keep")
        self.assertEqual(project["run_queue"][1]["status"], "done")
        self.assertFalse(core.reset_stale_queue_running(state))

    def test_fairbench_collect_failure_clears_consumed_state(self):
        studio = object.__new__(Studio)
        studio.fairbench_messages = queue.Queue()
        studio.fairbench_run = {"log": "x.log", "root": "x", "started": 0, "item_id": "i1"}
        studio._fairbench_pending = None
        studio.job = (mock.Mock(), "FairBench", Path("."))
        studio.state = {"projects": [{"name": "P"}], "active": 0}
        studio.fairbench_project_index = 0
        studio.last_failed_run = ""
        studio.show_fairbench_failed = mock.Mock()
        studio.show_benchmark_done = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(core, "DATA", Path(tmp)):
                with mock.patch.object(core, "collect_fairbench_result",
                                       side_effect=RuntimeError("collect boom")):
                    Studio._begin_fairbench_collect(studio, 3, None)
                    message = studio.fairbench_messages.get(timeout=5)
                    result, guard = Studio.finish_fairbench_job(studio, message)
        self.assertEqual(result["status"], "INVALID")
        self.assertIn("collect boom", result["reason"])
        self.assertIsNone(guard)
        self.assertIsNone(studio.fairbench_run)
        self.assertIsNone(studio._fairbench_pending)
        self.assertIsNone(studio.job)
        self.assertEqual(studio.state["projects"][0]["fairbench_last"]["status"], "INVALID")

    def test_integrity_prompt_answered_once_per_queue_run(self):
        studio = object.__new__(Studio)
        studio.queue_active = True
        studio._sha_continue_decision = None
        studio._integrity_pending = None
        studio.integrity_messages = queue.Queue()
        events = []
        mismatch = [{"key": "game", "name": "Game (game.exe)", "detail": "Expected abc",
                     "status": "mismatch"}]

        def run_check():
            studio._integrity_pending = (lambda: events.append("proceed"),
                                         lambda error=None: events.append("cancel"))
            studio.integrity_messages.put((True, mismatch))
            Studio.poll_integrity(studio)

        with mock.patch("benchdesk.messagebox.askyesno", return_value=True) as prompt:
            run_check()
            run_check()
            self.assertEqual(prompt.call_count, 1)
            self.assertIs(studio._sha_continue_decision, True)
            studio._sha_continue_decision = False
            run_check()
            self.assertEqual(prompt.call_count, 1)
        self.assertEqual(events, ["proceed", "proceed", "cancel"])

    def test_queue_start_preserves_last_result(self):
        studio = object.__new__(Studio)
        item = {"id": "a", "status": "done", "last_result": "Benchmark finished", "paused": False}
        studio.state = {"projects": [{"run_queue": [item]}], "active": 0}
        studio.job = None
        studio.queue_active = False
        studio._sha_continue_decision = True
        studio.status = mock.Mock()
        studio.save = mock.Mock()
        studio.render_queue_panel = mock.Mock()
        studio.advance_queue = mock.Mock()
        Studio.start_queue_runner(studio, None)
        self.assertEqual(item["status"], "queued")
        self.assertEqual(item["last_result"], "Benchmark finished")
        self.assertIsNone(studio._sha_continue_decision)
        studio.advance_queue.assert_called_once_with()


    def test_kit_zip_rejects_traversal_links_and_oversized_payloads(self):
        manifest = b'{"version": 1}'
        for bad_name in ("../evil.txt", "/abs.txt", "a/../../evil.txt", "..\\evil.txt", "C:\\evil.txt"):
            with self.subTest(bad_name=bad_name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                source = root / "kit.zip"
                with zipfile.ZipFile(source, "w") as archive:
                    archive.writestr(bad_name, b"x")
                    archive.writestr("benchkit.json", manifest)
                with self.assertRaisesRegex(ValueError, "unsupported path"):
                    core._extract_kit_payload(source, root / "extracted")
                self.assertFalse((root / "evil.txt").exists())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "link.zip"
            with zipfile.ZipFile(source, "w") as archive:
                link = zipfile.ZipInfo("link")
                link.create_system = 3
                link.external_attr = 0o120777 << 16
                archive.writestr(link, "/etc/passwd")
                archive.writestr("benchkit.json", manifest)
            with self.assertRaisesRegex(ValueError, "unsupported path"):
                core._extract_kit_payload(source, root / "extracted")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "big.zip"
            with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("benchkit.json", manifest)
                archive.writestr("big.bin", b"\0" * 4096)
            with mock.patch.object(core, "MAX_EXTRACT_TOTAL_BYTES", 1024):
                with self.assertRaisesRegex(ValueError, "too large"):
                    core._extract_kit_payload(source, root / "extracted")
            big = root / "extracted" / "big.bin"
            self.assertTrue(not big.exists() or big.stat().st_size <= 1024)

    def test_kit_folder_import_rejects_outside_links_and_keeps_internal_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = root / "secret.txt"
            secret.write_text("secret")
            kit = root / "kit"
            kit.mkdir()
            (kit / "benchkit.json").write_text('{"version": 1}', encoding="utf-8")
            (kit / "leak.txt").symlink_to(secret)
            with self.assertRaisesRegex(ValueError, "symbolic link"):
                core._extract_kit_payload(kit, root / "extracted")
            (kit / "leak.txt").unlink()
            (kit / "real.txt").write_text("real")
            (kit / "alias.txt").symlink_to(kit / "real.txt")
            extracted = root / "extracted"
            self.assertEqual(core._extract_kit_payload(kit, extracted), "custom")
            self.assertFalse((extracted / "alias.txt").is_symlink())
            self.assertEqual((extracted / "alias.txt").read_text(), "real")

    def test_kit_folder_import_caps_and_hardlink_counting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit = root / "kit"
            kit.mkdir()
            (kit / "benchkit.json").write_text('{"version": 1}', encoding="utf-8")
            (kit / "real.txt").write_text("real")
            (kit / "alias.txt").symlink_to(kit / "real.txt")
            sub = kit / "sub"
            sub.mkdir()
            (sub / "a.txt").write_text("a")
            (kit / "dirlink").symlink_to(sub, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "too many files"):
                core._copy_kit_folder(kit, root / "counted", max_entries=4)
            with self.assertRaisesRegex(ValueError, "too large"):
                core._copy_kit_folder(kit, root / "sized", max_total=2)
            with self.assertRaisesRegex(ValueError, "too large"):
                core._copy_kit_folder(kit, root / "filed", max_file=2)
            extracted = root / "extracted"
            core._copy_kit_folder(kit, extracted)
            self.assertEqual((extracted / "alias.txt").read_text(), "real")
            self.assertFalse((extracted / "alias.txt").is_symlink())
            self.assertEqual((extracted / "dirlink" / "a.txt").read_text(), "a")
            self.assertFalse((extracted / "dirlink").is_symlink())
        # Hard-linked files count their bytes once per path visited.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit = root / "kit"
            kit.mkdir()
            (kit / "one.bin").write_bytes(b"12345678")
            os.link(kit / "one.bin", kit / "two.bin")
            with self.assertRaisesRegex(ValueError, "too large"):
                core._copy_kit_folder(kit, root / "extracted", max_total=10)
            core._copy_kit_folder(kit, root / "extracted2", max_total=16)
            self.assertEqual((root / "extracted2" / "two.bin").read_bytes(), b"12345678")

    def test_kit_folder_import_rejects_fifo(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("os.mkfifo is unavailable on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit = root / "kit"
            kit.mkdir()
            try:
                os.mkfifo(kit / "pipe")
            except OSError as error:
                self.skipTest(f"cannot create a FIFO on this platform: {error}")
            with self.assertRaisesRegex(ValueError, "unsupported file type"):
                core._copy_kit_folder(kit, root / "extracted")

    def test_unsafe_build_reason_matches_disguised_sources(self):
        blocked = [
            "https://github.com/imtaneax/victory-rtx3050-4gb",
            "https://github.com/imtaneax/victory-rtx3050-4gb.git/",
            "https://GITHUB.COM/Imtaneax/VICTORY-RTX3050-4GB",
            "https://github.com/imtaneax/victory-rtx3050-4gb/releases/tag/v1.0",
            "https://github.com/imtaneax/victory-rtx3050-4gb/releases",
            "https://github.com/imtaneax/victory-rtx3050-4gb/tree/main",
            "http://github.com/imtaneax/victory-rtx3050-4gb",
            "https://github.com:443/imtaneax/victory-rtx3050-4gb",
            "https://user@github.com/imtaneax/victory-rtx3050-4gb",
            " https://github.com/imtaneax/victory-rtx3050-4gb ",
            "https://github.com/imtaneax/%76ictory-rtx3050-4gb",
            "https://github.com//imtaneax/victory-rtx3050-4gb",
            "https://github.com/imtaneax/victory-rtx3050-4gb?tab=readme",
            "https://github.com/imtaneax/./victory-rtx3050-4gb",
            "https://www.github.com/imtaneax/victory-rtx3050-4gb",
            "git@github.com:imtaneax/victory-rtx3050-4gb.git",
        ]
        for source in blocked:
            with self.subTest(source=source):
                self.assertTrue(core.unsafe_build_reason("renamed-build", source))
        for source in ("https://github.com/example/other",
                       "https://github.com/example/other/releases/tag/v1",
                       "https://gitlab.com/group/sub/victory-rtx3050-4gb", ""):
            with self.subTest(source=source):
                self.assertFalse(core.unsafe_build_reason("some-build", source))
        self.assertTrue(core.unsafe_build_reason("victory-rtx3050-4gb-2", ""))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "builds").mkdir()
            (root / "builds" / "catalog.txt").write_text(
                "renamed|Renamed|https://github.com/imtaneax/victory-rtx3050-4gb/releases/tag/v1||?|auto\n"
                "safe|Safe|https://github.com/example/other||?|auto\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "blocked"):
                core.refuse_unsafe_builds(root, ["renamed"])
            core.refuse_unsafe_builds(root, ["safe"])

    def test_catalog_add_and_install_refuse_unsafe_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self._temp_project(tmp)
            with self.assertRaisesRegex(ValueError, "blocked"):
                core.add_catalog_source(project, "https://github.com/imtaneax/victory-rtx3050-4gb")
            with self.assertRaisesRegex(ValueError, "blocked"):
                core.install_activity_build(
                    project,
                    ["renamed", "Renamed", "https://github.com/imtaneax/victory-rtx3050-4gb/releases/tag/v1", "", "?", "auto"],
                    "", io.BytesIO())

    def test_installed_build_requires_executable_inside_work_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "work"
            (work / "build-info").mkdir(parents=True)
            outside = root / "outside.exe"
            outside.write_bytes(b"MZ")
            info_path = work / "build-info" / "slug.json"
            core.write_json(info_path, {"ready": True, "exe": str(outside.resolve())})
            self.assertIsNone(core.installed_build(work, "slug"))
            with self.assertRaisesRegex(RuntimeError, "could not be found"):
                core.record_build_sha(work, "slug")
            core.write_json(info_path, {"ready": True, "runExe": "../../outside.exe"})
            self.assertIsNone(core.installed_build(work, "slug"))
            app = work / "slug-src" / "app.exe"
            app.parent.mkdir()
            app.write_bytes(b"MZ")
            core.write_json(info_path, {"ready": True, "exe": "app.exe"})
            self.assertIsNotNone(core.installed_build(work, "slug"))

    def _powershell_literals(self, text):
        literals, current, index = [], None, 0
        while index < len(text):
            char = text[index]
            if current is None:
                if char == "'":
                    current = ""
                index += 1
                continue
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    current += "'"
                    index += 2
                    continue
                literals.append(current)
                current = None
                index += 1
                continue
            current += char
            index += 1
        return literals, current

    def test_elevated_launchers_keep_evil_paths_inside_powershell_literals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "k'; $(evil) `tick` end"
            root.mkdir(parents=True)
            captured = {}

            class FakePopen:
                def __init__(self, args, **_kwargs):
                    captured["args"] = args

            with mock.patch.object(core, "DATA", Path(tmp) / "data"), \
                    mock.patch("subprocess.Popen", FakePopen):
                core.start_activity(root, "", "", True, False)
            literals, dangling = self._powershell_literals(captured["args"][-1])
            self.assertIsNone(dangling)
            self.assertIn(str(root), literals)
            self.assertIn('"' + str(root / "scripts" / ".luna-run.ps1") + '"', literals)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fairbench = base / "fair kit'$(x)"
            fairbench.mkdir()
            (fairbench / core.FAIRBENCH_RUNNER).write_text("# runner\n", encoding="utf-8")
            kit_root = base / "kit'; evil"
            kit_root.mkdir()
            game = base / "game.exe"
            game.write_bytes(b"MZ")
            exe = base / "mybuild.exe"
            exe.write_bytes(b"MZ")
            captured = {}

            class FakePopen:
                def __init__(self, args, **_kwargs):
                    captured["args"] = args

            with mock.patch.object(core, "DATA", base / "data"), \
                    mock.patch("subprocess.Popen", FakePopen):
                core.start_fairbench_run({"root": str(kit_root), "game": str(game), "only": "", "profile": "series-s"},
                                         {"exe_path": str(exe), "source": "", "name": "MyBuild"},
                                         elevated=True, fairbench_root=str(fairbench))
            literals, dangling = self._powershell_literals(captured["args"][-1])
            self.assertIsNone(dangling)
            self.assertIn(str(fairbench), literals)

    def test_configure_activity_quotes_paths_as_powershell_literals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit = root / "kit"
            kit.mkdir()
            (kit / "config.ps1").write_text("$GameExe = ''\n$BuildsDir = ''\n$BenchPresentMon = ''\n", encoding="utf-8")
            work = root / "work"
            work.mkdir()
            game = root / "ga'me; $(evil).exe"
            game.write_bytes(b"MZ")
            core.configure_activity({"root": str(kit), "game": str(game), "build_dir": str(work), "presentmon": ""})
            lines = (kit / "config.ps1").read_text(encoding="utf-8-sig").splitlines()
            self.assertIn("$GameExe = '" + str(game).replace("'", "''") + "'", lines)

    def test_stage_activity_setup_rejects_bundle_path_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit = root / "kit"
            (kit / "builds").mkdir(parents=True)
            (kit / "builds" / "catalog.txt").write_text("x\n", encoding="utf-8")
            bundle = root / "bundle.zip"
            with zipfile.ZipFile(bundle, "w") as archive:
                archive.writestr("activity-bench-kit/scripts/setup.ps1", b"s")
                archive.writestr("activity-bench-kit/config.ps1", b"c")
                archive.writestr("activity-bench-kit/fair/../../evil-stage.txt", b"pwned")
            scratch = root / "scratch"
            scratch.mkdir()
            with mock.patch.object(core, "BUNDLE", bundle), mock.patch.object(core, "configure_activity"):
                with self.assertRaisesRegex(ValueError, "unsupported path"):
                    core.stage_activity_build_setup({}, kit, scratch)
            self.assertFalse((scratch / "evil-stage.txt").exists())

    def test_update_zip_extraction_rejects_traversal_and_oversized(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            package = root / "upd.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("../evil.txt", b"x")
                archive.writestr("Benchmark Studio.exe", b"exe")
                archive.writestr("_internal/x.bin", b"bin")
            with mock.patch.object(core, "DATA", data):
                with self.assertRaisesRegex(ValueError, "unsupported path"):
                    core._extract_update_zip(package)
            self.assertFalse((root / "evil.txt").exists())
            self.assertEqual(list((data / "updates").iterdir()), [])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "upd.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("Benchmark Studio.exe", b"12345678")
                archive.writestr("_internal/x.bin", b"bin")
            with mock.patch.object(core, "DATA", root / "data"), \
                    mock.patch.object(core, "MAX_UPDATE_EXTRACT_TOTAL_BYTES", 4):
                with self.assertRaisesRegex(ValueError, "too large"):
                    core._extract_update_zip(package)

    def test_linux_update_rejects_traversal_member_names(self):
        import tarfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install = root / "install"
            install.mkdir()
            exe = install / "luna-benchmark-studio"
            exe.write_bytes(b"old")
            package = root / "update.tar.gz"
            with tarfile.open(package, "w:gz") as archive:
                payload = b"new"
                info = tarfile.TarInfo("app/../../luna-benchmark-studio")
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
                info = tarfile.TarInfo("app/_internal/lib.dll")
                info.size = 1
                archive.addfile(info, io.BytesIO(b"L"))
            with mock.patch("subprocess.Popen"):
                with self.assertRaisesRegex(RuntimeError, "unsafe path"):
                    core._apply_linux_update(package, exe)
            self.assertEqual(exe.read_bytes(), b"old")
            self.assertFalse(list(install.glob(".luna-update-*")))

    def test_download_update_requires_https_and_enforces_size_cap(self):
        content = b"x" * 32
        sha = hashlib.sha256(content).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            info = {"asset_name": "update.zip", "asset_url": "http://example.test/update.zip", "sha256": sha}
            with mock.patch.object(core, "_https_open") as urlopen:
                with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                    core.download_app_update(info, dest_dir=tmp)
            urlopen.assert_not_called()

        class FakeResponse:
            headers = {"Content-Length": str(len(content))}

            def __init__(self):
                self._stream = io.BytesIO(content)

            def read(self, amount=-1):
                return self._stream.read(amount)

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

        with tempfile.TemporaryDirectory() as tmp:
            info = {"asset_name": "update.zip", "asset_url": "https://example.test/update.zip", "sha256": sha}
            with mock.patch.object(core, "_https_open", return_value=FakeResponse()), \
                    mock.patch.object(core, "MAX_UPDATE_DOWNLOAD_BYTES", 8):
                with self.assertRaisesRegex(RuntimeError, "size limit"):
                    core.download_app_update(info, dest_dir=tmp)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_github_get_limit_and_release_source_caps_are_enforced(self):
        class FakeResponse:
            def __init__(self, payload):
                self._stream = io.BytesIO(payload)

            def read(self, amount=-1):
                return self._stream.read(amount)

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

        with mock.patch.object(core, "_https_open", return_value=FakeResponse(b"x" * 100)):
            with self.assertRaisesRegex(ValueError, "size limit"):
                core._github_get("https://api.github.com/example", limit=10)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("Cargo.toml", b"[workspace]\n")
            archive.writestr("big.bin", b"\0" * 4096)
        data = buffer.getvalue()
        good = hashlib.sha256(data).hexdigest()
        row = ["luna", "Luna", "https://github.com/example/luna", "", "?", "auto"]

        def fetch(url, timeout=30, limit=None):
            if url.endswith("/releases/latest"):
                return json.dumps({"tag_name": "v1", "assets": [
                    {"name": "luna-source.zip", "browser_download_url": "https://x/src"},
                    {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/sums"}]}).encode()
            return f"{good}  luna-source.zip\n".encode() if url.endswith("sums") else data

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "luna-src" / ".git").mkdir(parents=True)
            with mock.patch.object(core, "MAX_EXTRACT_FILE_BYTES", 1024):
                with self.assertRaisesRegex(ValueError, "too large"):
                    core.restore_release_source(work, "luna", row, fetch)
            self.assertFalse((work / "luna-src" / "big.bin").exists())

    def test_https_redirect_downgrade_is_refused(self):
        class FakeUpstreamResponse(io.BytesIO):
            def __init__(self, code, headers, url, payload=b""):
                super().__init__(payload)
                self.code = code
                self.msg = "Found" if code == 302 else "OK"
                self.headers = headers
                self._url = url

            def geturl(self):
                return self._url

            def info(self):
                return self.headers

        class FakeUpstreamHandler(urllib.request.BaseHandler):
            handler_order = 100

            def __init__(self, redirect_to):
                self.redirect_to = redirect_to

            def _respond(self, req):
                if self.redirect_to and req.full_url == "https://example.test/start":
                    headers = email.message.Message()
                    headers["Location"] = self.redirect_to
                    response = FakeUpstreamResponse(302, headers, req.full_url)
                    return self.parent.error("http", req, response, 302, "Found", headers)
                headers = email.message.Message()
                return FakeUpstreamResponse(200, headers, req.full_url, b"ok")

            def http_open(self, req):
                return self._respond(req)

            def https_open(self, req):
                return self._respond(req)

        def opener_for(redirect_to):
            return urllib.request.build_opener(
                core._HttpsOnlyRedirectHandler(), FakeUpstreamHandler(redirect_to))

        with self.assertRaisesRegex(ValueError, "non-HTTPS"):
            opener_for("http://example.test/final").open(
                urllib.request.Request("https://example.test/start"), timeout=5)
        with opener_for("https://example.test/final").open(
                urllib.request.Request("https://example.test/start"), timeout=5) as response:
            self.assertEqual(response.read(), b"ok")
        handler = core._HttpsOnlyRedirectHandler()
        request = urllib.request.Request("https://example.test/start")
        with self.assertRaisesRegex(ValueError, "non-HTTPS"):
            handler.redirect_request(request, None, 302, "Found", email.message.Message(),
                                     "http://example.test/final")
        self.assertIsNotNone(handler.redirect_request(
            request, None, 302, "Found", email.message.Message(), "https://example.test/final"))
        with self.assertRaisesRegex(ValueError, "non-HTTPS"):
            core._https_open(urllib.request.Request("http://example.test/start"), timeout=5)
        with mock.patch.object(core.urllib.request, "build_opener",
                               return_value=opener_for("http://example.test/final")):
            with self.assertRaisesRegex(ValueError, "non-HTTPS"):
                core._github_get("https://example.test/start")

    def test_fairbench_gates_skip_oversized_zip_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive_path = Path(tmp) / "result.zip"
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("gate_receipt.json", b"x" * (core.MAX_GATE_RECEIPT_BYTES + 1))
                archive.writestr("fair.json", json.dumps({"consoleValuesHeld": True}))
            gates = core.read_fairbench_gates(archive_path)
            self.assertEqual(gates["gate_overall"], "")
            self.assertTrue(gates["console_values_held"])
    def test_log_tailer_incremental_append_partial_and_junk(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            log.write_text("first\nsecond\n", encoding="utf-8")
            tailer = core.LogTailer(log)
            self.assertEqual(tailer.read_new(), ["first", "second"])
            self.assertEqual(tailer.read_new(), [])
            with log.open("a", encoding="utf-8") as stream:
                stream.write("partial with no newline yet")
            self.assertEqual(tailer.read_new(), [])
            with log.open("ab") as stream:
                stream.write(b" done\n\xff\xfe junk line\n")
            lines = tailer.read_new()
            self.assertEqual(lines[0], "partial with no newline yet done")
            self.assertIn("junk line", lines[1])
            self.assertEqual(tailer.tail_lines()[-1], lines[1])
            self.assertEqual(core.LogTailer(Path(tmp) / "missing.log").read_new(), [])

    def test_log_tailer_truncate_replace_and_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            log.write_text("".join(f"line {index}\n" for index in range(250)), encoding="utf-8")
            tailer = core.LogTailer(log, max_lines=200)
            tailer.read_new()
            retained = tailer.tail_lines()
            self.assertEqual(len(retained), 200)
            self.assertEqual(retained[0], "line 50")
            self.assertEqual(retained[-1], "line 249")
            log.write_text("short\n", encoding="utf-8")
            self.assertEqual(tailer.read_new(), ["short"])
            self.assertEqual(tailer.tail_lines(), ["short"])
            replacement = Path(tmp) / "other.log"
            replacement.write_text("other pass\n", encoding="utf-8")
            tailer.retarget(replacement)
            self.assertEqual(tailer.read_new(), ["other pass"])
            self.assertEqual(tailer.tail_lines(), ["other pass"])
            log.unlink()
            self.assertEqual(tailer.read_new(), [])
            log.write_text("recreated\n", encoding="utf-8")
            tailer.retarget(log)
            self.assertEqual(tailer.read_new(), ["recreated"])

    def test_log_tailer_utf16_powershell_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "fairbench.log"
            log.write_bytes("=== FairBench-Kit Run: r1 ===\r\n".encode("utf-16"))
            tailer = core.LogTailer(log)
            self.assertEqual(tailer.read_new(), ["=== FairBench-Kit Run: r1 ==="])
            with log.open("ab") as stream:
                stream.write("--- Starting Pass 1 (pass1) ---\r\n".encode("utf-16-le"))
            self.assertEqual(tailer.read_new(), ["--- Starting Pass 1 (pass1) ---"])

    def test_log_tailer_detects_inplace_rewrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.log"
            log.write_text("first pass\nsecond pass\n", encoding="utf-8")
            tailer = core.LogTailer(log)
            self.assertEqual(tailer.read_new(), ["first pass", "second pass"])
            # Normal append: consumed lines are retained, only new bytes read.
            with log.open("a", encoding="utf-8") as stream:
                stream.write("third pass\n")
            self.assertEqual(tailer.read_new(), ["third pass"])
            self.assertEqual(tailer.tail_lines(), ["first pass", "second pass", "third pass"])
            # In-place truncate + rewrite growing past the consumed offset
            # between polls: same inode, larger size, different content.
            log.write_text("gamma\ndelta\nepsilon is a longer line\n", encoding="utf-8")
            self.assertEqual(tailer.read_new(), ["gamma", "delta", "epsilon is a longer line"])
            self.assertEqual(tailer.tail_lines(), ["gamma", "delta", "epsilon is a longer line"])
            # Same-size in-place rewrite resets even though size is unchanged.
            log.write_text("aaaa\nbbbb\n", encoding="utf-8")
            tailer.read_new()
            info = log.stat()
            log.write_text("cccc\ndddd\n", encoding="utf-8")
            os.utime(log, ns=(info.st_atime_ns, info.st_mtime_ns + 5_000_000_000))
            self.assertEqual(tailer.read_new(), ["cccc", "dddd"])
            self.assertEqual(tailer.tail_lines(), ["cccc", "dddd"])
            # Truncate in place to below the offset, then grow again: the
            # shrink alone resets, and the regrown content is read whole.
            log.write_text("x\n", encoding="utf-8")
            with log.open("a", encoding="utf-8") as stream:
                stream.write("regrown line\nanother regrown line\n")
            self.assertEqual(tailer.read_new(), ["x", "regrown line", "another regrown line"])
            self.assertEqual(tailer.tail_lines(), ["x", "regrown line", "another regrown line"])

    def test_run_phase_line_and_format_elapsed(self):
        lines = [
            "=== FairBench-Kit Run: r1 ===",
            "--- Starting Pass 1 (pass1_save1) ---",
            "  Telemetry fps=60 vram=9000 MB",
            "  In world after 12.0s (draws=10, fps=60)",
            "\x1b[36m  Director connected: ok \x07 ",
        ]
        self.assertEqual(core.run_phase_line(lines), "--- Starting Pass 1 (pass1_save1) ---")
        self.assertEqual(core.run_phase_line(["  Telemetry fps=60", "plain step"]), "plain step")
        self.assertEqual(core.run_phase_line(["  Telemetry fps=60"]), "Telemetry fps=60")
        self.assertEqual(core.run_phase_line([]), "")
        self.assertEqual(core.run_phase_line(None), "")
        long_line = "x" * 300
        self.assertLessEqual(len(core.run_phase_line([long_line])), 100)
        self.assertEqual(core.format_elapsed(0), "00:00")
        self.assertEqual(core.format_elapsed(65), "01:05")
        self.assertEqual(core.format_elapsed(3661), "1:01:01")
        self.assertEqual(core.format_elapsed(-5), "00:00")

    def test_run_progress_poll_composes_status_and_throttles(self):
        class FakeStatus:
            def __init__(self):
                self.text = "FairBench running"

            def get(self):
                return self.text

            def set(self, value):
                self.text = value

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "fairbench_run.log"
            log.write_text("--- Starting Pass 1 (pass1_save1) ---\n", encoding="utf-8")
            studio = object.__new__(Studio)
            studio.status = FakeStatus()
            studio.job = (mock.Mock(), "FairBench", Path(tmp))
            studio.fairbench_run = {"log": str(log)}
            Studio._begin_run_progress(studio, "FairBench running · Pass Kit (series-x)")
            Studio._poll_run_progress(studio)
            self.assertIn("FairBench running · Pass Kit (series-x) · 00:00", studio.status.text)
            self.assertIn("Starting Pass 1", studio.status.text)
            with log.open("a", encoding="utf-8") as stream:
                stream.write("--- Starting Pass 2 (pass2_save2) ---\n")
            Studio._poll_run_progress(studio)
            self.assertIn("Starting Pass 1", studio.status.text)
            studio._run_progress_tick = 0.0
            Studio._poll_run_progress(studio)
            self.assertIn("Starting Pass 2", studio.status.text)
            Studio._clear_run_progress(studio)
            self.assertNotIn("run_tailer", studio.__dict__)
            self.assertNotIn("run_started_at", studio.__dict__)

    def test_run_progress_log_finds_activity_pass_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp)
            results = kit / "results"
            results.mkdir()
            studio = object.__new__(Studio)
            studio.job = (mock.Mock(), "Benchmark", kit)
            studio._run_started_wall = 0.0
            studio._run_slug = "myslug"
            self.assertIsNone(Studio._run_progress_log(studio))
            series_s = results / "myslug-ss.log"
            series_s.write_text("ss pass\n", encoding="utf-8")
            self.assertEqual(Studio._run_progress_log(studio), series_s)
            series_x = results / "myslug-sx.log"
            series_x.write_text("sx pass\n", encoding="utf-8")
            os.utime(series_x, ns=(series_s.stat().st_atime_ns, series_s.stat().st_mtime_ns + 5_000_000_000))
            self.assertEqual(Studio._run_progress_log(studio), series_x)

    def test_custom_job_begins_progress_tailing_its_log(self):
        import threading

        class FakeStatus:
            def __init__(self):
                self.text = ""

            def get(self):
                return self.text

            def set(self, value):
                self.text = value

        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp)
            started = threading.Event()
            release = threading.Event()

            def fake_operation(project, runner, operation, log):
                log.write(b"--- custom phase one ---\n")
                started.set()
                release.wait(5)

            studio = object.__new__(Studio)
            studio.state = {"projects": [{"name": "Kit", "root": str(kit)}], "active": 0}
            studio.job = None
            studio.messages = queue.Queue()
            studio.status = FakeStatus()
            studio.save = mock.Mock()
            studio.sync_motion = mock.Mock()
            studio.refresh_build_transfer = mock.Mock()
            with mock.patch.object(core, "bundled_runner", return_value="runner"), \
                    mock.patch.object(core, "custom_operation", side_effect=fake_operation):
                Studio.custom_job(studio, "build")
                self.assertTrue(started.wait(5))
                logs = list((kit / "studio-logs").glob("*.log"))
                self.assertEqual(len(logs), 1)
                self.assertEqual(Studio._run_progress_log(studio), logs[0])
                self.assertIn("run_tailer", studio.__dict__)
                self.assertEqual(studio._launch_project_index, 0)
                Studio._poll_run_progress(studio)
                self.assertIn("Custom build running · 00:00", studio.status.text)
                self.assertIn("custom phase one", studio.status.text)
                with logs[0].open("ab") as stream:
                    stream.write(b"--- custom phase two ---\n")
                studio._run_progress_tick = 0.0
                Studio._poll_run_progress(studio)
                self.assertIn("custom phase two", studio.status.text)
                release.set()
                studio.job[0].join(5)
                self.assertEqual(studio.messages.get(timeout=5), (True, "Custom build finished"))
            studio.job = None
            Studio._clear_run_progress(studio)
            self.assertNotIn("run_tailer", studio.__dict__)
            self.assertNotIn("_run_log_path", studio.__dict__)

    def test_run_progress_log_custom_labels_and_slug_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp)
            (kit / "results").mkdir()
            (kit / "studio-logs").mkdir()
            unrelated = kit / "results" / "other-ss.log"
            unrelated.write_text("unrelated pass\n", encoding="utf-8")
            studio = object.__new__(Studio)
            studio.job = (mock.Mock(), "Benchmark", kit)
            studio._run_started_wall = 0.0
            studio._run_slug = "myslug"
            # Slug-scoped log not present yet: elapsed-only, never the
            # newest unrelated results log.
            self.assertIsNone(Studio._run_progress_log(studio))
            series_s = kit / "results" / "myslug-ss.log"
            series_s.write_text("ss pass\n", encoding="utf-8")
            self.assertEqual(Studio._run_progress_log(studio), series_s)
            # Custom labels discover the newest studio log in the window.
            custom_log = kit / "studio-logs" / "2026-01-01_000000_000000-run.log"
            custom_log.write_text("custom step\n", encoding="utf-8")
            studio.job = (mock.Mock(), "Custom benchmark", kit)
            self.assertEqual(Studio._run_progress_log(studio), custom_log)
            studio.job = (mock.Mock(), "Custom build", kit)
            self.assertEqual(Studio._run_progress_log(studio), custom_log)
            # A launch-known exact log path wins over directory discovery.
            exact = kit / "studio-logs" / "exact-build.log"
            studio._run_log_path = exact
            self.assertEqual(Studio._run_progress_log(studio), exact)

    def test_picker_guards_disable_during_job_and_reenable(self):
        class FakePicker:
            def __init__(self):
                self.state = "normal"
                self.calls = []

            def configure(self, **kwargs):
                self.calls.append(kwargs)
                if "state" in kwargs:
                    self.state = kwargs["state"]

        studio = object.__new__(Studio)
        studio.job = None
        studio.state = {"projects": [{"name": "P"}], "active": 0}
        studio.theme_picker = FakePicker()
        studio.project_picker = FakePicker()
        Studio._sync_picker_guards(studio)
        self.assertEqual(studio.theme_picker.state, "normal")
        self.assertEqual(studio.project_picker.state, "normal")
        studio.job = (mock.Mock(), "Benchmark", Path("."))
        Studio._sync_picker_guards(studio)
        self.assertEqual(studio.theme_picker.state, "disabled")
        self.assertEqual(studio.project_picker.state, "disabled")
        # Beginning progress for the running job keeps both pickers disabled.
        Studio._begin_run_progress(studio, "Benchmark running")
        self.assertEqual(studio.theme_picker.state, "disabled")
        self.assertEqual(studio.project_picker.state, "disabled")
        # Clearing progress after the job ends re-enables both pickers.
        studio.job = None
        Studio._clear_run_progress(studio)
        self.assertEqual(studio.theme_picker.state, "normal")
        self.assertEqual(studio.project_picker.state, "normal")
        # No project kits: the project picker stays disabled, theme does not.
        studio.state = {"projects": [], "active": 0}
        Studio._sync_picker_guards(studio)
        self.assertEqual(studio.project_picker.state, "disabled")
        self.assertEqual(studio.theme_picker.state, "normal")
        # The remaining programmatic project-switch path is guarded too.
        studio.state = {"projects": [{"name": "P"}], "active": 0}
        studio.job = (mock.Mock(), "Benchmark", Path("."))
        with self.assertRaisesRegex(ValueError, "Wait for the current build or benchmark to finish"):
            Studio.activate_selection(studio)
        # Launch capture records the active project for completion marking.
        studio.state = {"projects": [{"name": "A"}, {"name": "B"}], "active": 1}
        Studio._capture_launch_project(studio)
        self.assertEqual(studio._launch_project_index, 1)
        self.assertEqual(studio.fairbench_project_index, 1)

    def test_network_polls_gated_while_job_active(self):
        studio = object.__new__(Studio)
        studio.job = (mock.Mock(), "Benchmark", Path("."))
        studio.test_patch = False
        Studio._ensure_latest_state(studio)
        row = ["slug", "Name", "https://github.com/example/repo", "", "NVIDIA", "auto"]
        with mock.patch.object(core, "latest_upstream_ref", return_value="abc123"):
            Studio._fetch_latest_refs(studio, [(row, None, "key", None)])
        self.assertEqual(studio.latest_pending, set())
        studio.build_records = mock.Mock(side_effect=AssertionError("must not scan during a job"))
        studio.update_scan = None
        Studio.scan_updates(studio)
        studio.auto_update = True
        studio.app_update_timer = None
        studio.after = mock.Mock(return_value="timer")
        studio.check_app_update = mock.Mock()
        Studio.maybe_check_app_update(studio)
        studio.check_app_update.assert_not_called()
        studio.after.assert_called_once_with(60000, studio.maybe_check_app_update)
        studio.job = None
        studio.build_records = mock.Mock(return_value=[])
        Studio.scan_updates(studio)
        self.assertIsNone(studio.update_scan)

    def test_moving_allowed_during_benchmark_jobs(self):
        studio = object.__new__(Studio)
        studio.animate_launcher = True
        studio.wm_state = lambda: "normal"
        studio.winfo_viewable = lambda: True
        for label in ("Benchmark", "Custom benchmark", "FairBench"):
            studio.job = (mock.Mock(), label, Path("."))
            self.assertTrue(Studio.moving_allowed(studio), label)
        studio.animate_launcher = False
        self.assertFalse(Studio.moving_allowed(studio))


if __name__ == "__main__":
    unittest.main()
