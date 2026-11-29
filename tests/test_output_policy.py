import shutil
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from PIL import Image

from tools.sprite_pipeline import cli, packer, qa, row


class OutputPolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.asset = Path(tmp.name) / "hero"
        for directory in ("frames", "output", "raw"):
            (self.asset / directory).mkdir(parents=True)
        self.request = {"frame_size": 64, "animations": [{"action": "idle", "frames": 1}]}
        image = Image.new("RGBA", (64, 64))
        image.paste("red", (16, 16, 48, 48))
        image.save(self.asset / "frames/idle_00.png")
        image.save(self.asset / "raw/idle.png")

    def test_failed_report_serialization_preserves_previous_report(self):
        path = self.asset / "qa-report.json"
        path.write_text("{}")
        with self.assertRaises(TypeError):
            qa.write_report({"overall": object()}, path)
        self.assertEqual(path.read_text(), "{}")

    def test_writers_reject_local_output_aliases(self):
        # All aliases point to a disposable file in the same asset.
        backing = self.asset / "backing"
        backing.write_text("{}")
        def extract():
            row.extract_row(self.asset, self.request, "idle", self.asset / "raw/idle.png", replace=True)
        def pack():
            packer.pack(self.asset, self.request, fresh=True)
        for name, operation in [
            ("qa-report.json", lambda: qa.write_report({"overall": "pass"}, self.asset / "qa-report.json")),
            ("raw/idle.guide.png", lambda: row.write_guide(self.asset, self.request, "idle")),
            ("raw/idle.json", extract), ("frames/idle_00.png", extract),
            ("output/hero.png", pack), ("output/hero.webp", pack), ("output/atlas.json", pack),
        ]:
            with self.subTest(name=name):
                if name.endswith(".webp") and not shutil.which("cwebp"):
                    self.skipTest("WebP output requires cwebp")
                path = self.asset / name
                original = path.read_bytes() if path.exists() else None
                path.unlink(missing_ok=True)
                path.symlink_to(backing)
                try:
                    with self.assertRaisesRegex(ValueError, "symlink"):
                        operation()
                    self.assertTrue(path.is_symlink())
                finally:
                    path.unlink(missing_ok=True)
                    if original is not None:
                        path.write_bytes(original)

    def test_sync_rejects_directory_alias(self):
        frames = self.asset / "frames"
        frames.rename(self.asset / "sources")
        frames.symlink_to(self.asset / "sources")
        (frames / "idle_1234567890123.png").touch()
        with self.assertRaisesRegex(ValueError, "symlink"):
            cli._cmd_sync(Namespace(asset_dir=self.asset))

    def test_row_limit_before_guide_or_image_read(self):
        self.request["animations"][0]["frames"] = 25
        for operation in [
            lambda: row.write_guide(self.asset, self.request, "idle"),
            lambda: row.extract_row(self.asset, self.request, "idle", self.asset / "raw/idle.png", replace=True),
        ]:
            with self.subTest(operation=operation), self.assertRaisesRegex(row.RowError, "1 to 24 frames"):
                operation()
