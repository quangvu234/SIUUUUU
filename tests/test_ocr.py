"""Đường dẫn Unicode, ảnh hỏng, ảnh trống và thứ tự dòng; không tải model khi kiểm thử."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from fb_scraper.common.ocr import OCREngine, order_lines


def detection(text, x, y, confidence=.9):
    return ([[x, y], [x + 100, y], [x + 100, y + 20], [x, y + 20]], text, confidence)


class OCRLineTests(unittest.TestCase):
    def test_groups_words_by_line_filters_uncertain_text_and_orders_columns(self):
        lines, confidence = order_lines([detection("phải", 200, 0), detection("dòng dưới", 0, 80),
                                        detection("trái", 0, 1), detection("nhiễu", 0, 50, .1)], .35)
        self.assertEqual(lines, ["trái phải", "dòng dưới"])
        self.assertAlmostEqual(confidence, .9)


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("PIL", "numpy", "cv2")),
                     "Thư viện xử lý ảnh OCR chưa được cài")
class OCRImageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "ảnh có dấu tiếng Việt.png"
        from PIL import Image
        Image.new("RGB", (160, 90), "white").save(self.path)
        self.engine = OCREngine.__new__(OCREngine)
        self.engine.langs, self.engine.min_conf = ("vi", "en"), .35
        self.engine.reader = Mock()

    def test_unicode_path_reads_text_and_contacts(self):
        self.engine.reader.readtext.return_value = [detection("Zalo 0912 345 678 https://example.com", 0, 0)]
        result = self.engine.read(self.path)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["phones"], ["0912345678"])
        self.assertIn("https://example.com", result["urls"])
        self.assertEqual(len(result["file_hash"]), 64)
        self.assertNotIn("error", result)

    def test_blank_image_is_empty_and_not_an_error(self):
        self.engine.reader.readtext.return_value = []
        result = self.engine.read(self.path)
        self.assertEqual((result["status"], result["text"]), ("empty", ""))
        self.assertNotIn("error", result)

    def test_corrupt_and_missing_images_are_errors(self):
        self.path.write_bytes(b"not an image")
        result = self.engine.read(self.path)
        self.assertEqual(result["status"], "error")
        self.assertIn("error", result)
        self.engine.reader.readtext.assert_not_called()
        self.assertEqual(self.engine.read(self.path.with_name("missing.png"))["status"], "error")

    def test_inference_failure_is_not_a_blank_success(self):
        self.engine.reader.readtext.side_effect = RuntimeError("recognizer failed")
        result = self.engine.read(self.path)
        self.assertEqual(result["status"], "error")
        self.assertIn("recognizer failed", result["error"])

    def test_transparent_image_uses_white_background_and_large_images_are_bounded(self):
        from PIL import Image
        Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(self.path)
        loaded = self.engine._load(self.path)
        self.assertTrue((loaded == 255).all())
        Image.new("RGB", (4000, 1000), "white").save(self.path)
        variants = self.engine._preprocess(self.engine._load(self.path))
        self.assertEqual(variants[0].shape[:2], (600, 2400))
