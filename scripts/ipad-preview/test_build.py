"""Offline packaging checks. No simulator or screenshot input is required."""
import importlib.util
from pathlib import Path
import tempfile
from unittest import TestCase, main
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("ipad_preview_builder", Path(__file__).with_name("build.py"))
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class BundleChecks(TestCase):
    def test_plain_build_is_repeatable_without_native_images(self):
        data = preview.render()
        self.assertEqual(data, preview.render())
        self.assertIn(b'<script id="photos" type="application/json">{}</script>', data)
        self.assertIn(b"connect-src 'none'", data)
        self.assertIn(b"data:image/webp;base64,", data)
        self.assertIn(b"Lucide Icons", data)
        for token in [b"@@", b"fetch(", b"XMLHttpRequest", b"WebSocket(", b".clipboard.read", b"getUserMedia("]:
            self.assertNotIn(token, data)

    def test_export_preserves_existing_files_and_rejects_paths(self):
        with tempfile.TemporaryDirectory() as d, patch.object(preview, "ROOT", Path(d).resolve()):
            path = preview.export(preview.DEFAULT, b"known")
            self.assertEqual(preview.export(preview.DEFAULT, b"known"), path)
            with self.assertRaises(ValueError):
                preview.export(preview.DEFAULT, b"changed")
            with self.assertRaises(ValueError):
                preview.export("../other.html", b"ignored")
            self.assertEqual(path.read_bytes(), b"known")

    def test_reference_input_rejects_other_folders_and_wrong_sizes(self):
        with tempfile.TemporaryDirectory() as d, patch.object(preview, "ROOT", Path(d).resolve()):
            with self.assertRaises(ValueError):
                preview.references(preview.ROOT)
            output = preview.ROOT / ".tmp" / "samples"
            output.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "fixture"):
                preview.references(output)
            (output / "immersive-820x1180.png").write_bytes(b"not a layout")
            with self.assertRaisesRegex(ValueError, "dimensions"):
                preview.references(output)


if __name__ == "__main__":
    main()
