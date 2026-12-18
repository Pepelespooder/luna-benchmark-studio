"""Focused tests for seam 2: SHA-256 text helpers in `bench_hashes`.

Covers identity of the `bench_core` re-exports, unchanged helper
behavior, and patch behavior: patching `core.normalize_sha256` still
reaches bare calls inside `bench_core`, while `virustotal_hash_url`
resolves its internal call in `bench_hashes` (the same narrowing seam 1
recorded for `version_key` and `parse_semver`).
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_core as core
import bench_hashes


class HashesSeamTests(unittest.TestCase):

    def test_sha_helpers_reexported_with_identity(self):
        self.assertIs(core.normalize_sha256, bench_hashes.normalize_sha256)
        self.assertIs(core.virustotal_hash_url, bench_hashes.virustotal_hash_url)
        self.assertIs(core.parse_sha256sums, bench_hashes.parse_sha256sums)
        self.assertIs(core.SHA256_RE, bench_hashes.SHA256_RE)
        self.assertTrue(core.SHA256_RE.fullmatch("a" * 64))
        self.assertFalse(core.SHA256_RE.fullmatch("not-a-sha256"))

    def test_sha_helpers_behavior_unchanged(self):
        self.assertEqual(core.normalize_sha256(""), "")
        self.assertEqual(core.normalize_sha256(None), "")
        self.assertEqual(core.normalize_sha256("  " + "a" * 64 + "  "), "A" * 64)
        with self.assertRaisesRegex(ValueError, "64 hexadecimal characters"):
            core.normalize_sha256("xyz")
        self.assertEqual(
            core.virustotal_hash_url("A" * 64),
            "https://www.virustotal.com/gui/file/" + "a" * 64)
        with self.assertRaisesRegex(ValueError, "computed SHA-256"):
            core.virustotal_hash_url("")
        sums = f"{'A' * 64}  Benchmark-Studio-0.1.2-win-x64.exe\n{'b' * 64} *payload.bin\ngarbage\n"
        self.assertEqual(core.parse_sha256sums(sums), {
            "Benchmark-Studio-0.1.2-win-x64.exe": "a" * 64,
            "payload.bin": "b" * 64,
        })
        self.assertEqual(core.parse_sha256sums(None), {})

    def test_core_patch_affects_bench_core_internal_caller(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "updates" / "installed-release-sha.txt"
            marker.parent.mkdir()
            marker.write_text("a" * 64, encoding="utf-8")
            with mock.patch.object(core, "DATA", Path(temp)):
                self.assertEqual(core._installed_app_sha(), "a" * 64)
                with mock.patch.object(core, "normalize_sha256", return_value="B" * 64):
                    self.assertEqual(core._installed_app_sha(), "b" * 64)
        with mock.patch.object(core, "parse_sha256sums", return_value={"sentinel": "x"}):
            self.assertEqual(core.parse_sha256sums("anything"), {"sentinel": "x"})

    def test_virustotal_internal_call_uses_bench_hashes_namespace(self):
        with mock.patch.object(core, "normalize_sha256", return_value="C" * 64):
            self.assertEqual(
                core.virustotal_hash_url("A" * 64),
                "https://www.virustotal.com/gui/file/" + "a" * 64)
        with mock.patch.object(bench_hashes, "normalize_sha256", return_value="D" * 64):
            self.assertEqual(
                core.virustotal_hash_url("A" * 64),
                "https://www.virustotal.com/gui/file/" + "d" * 64)


if __name__ == "__main__":
    unittest.main()
