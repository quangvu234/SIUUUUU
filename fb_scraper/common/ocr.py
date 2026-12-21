"""OCR: đọc chữ trong ảnh bằng EasyOCR, hỗ trợ tiếng Việt và tiếng Anh.

Cải thiện độ chính xác cho ảnh quảng cáo/tuyển dụng (chữ nhỏ, nền màu):
- phóng to để cạnh dài ≈ 1600 px (tối đa ×3) thay vì luôn ×2;
- thêm bản xám tăng tương phản (CLAHE) và chọn kết quả có tổng độ tin cậy cao hơn;
- ghép các mảnh chữ thành dòng theo vị trí (trên xuống, trái sang phải) để câu không bị đảo thứ tự.
"""
import hashlib
import os
from pathlib import Path
import re
import time

from fb_scraper.common.paths import PROJECT_ROOT

URL_RE = re.compile(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s]*)?", re.I)
PHONE_RE = re.compile(r"(?:\+?84|0)(?:[\s.]?\d){8,10}")
TARGET_SIDE = 1600
MAX_SCALE = 3.0
GOOD_CONFIDENCE = 0.75
OCR_VERSION = "3"


def model_directory():
    path = Path(os.environ.get("OCR_MODEL_DIR", "data/models/easyocr"))
    return path if path.is_absolute() else PROJECT_ROOT / path


def order_lines(detections, min_conf):
    """detections: [(box, text, conf)] → danh sách dòng chữ theo thứ tự đọc, kèm độ tin cậy trung bình."""
    items = []
    for box, text, conf in detections:
        if conf < min_conf or not str(text).strip():
            continue
        ys = [point[1] for point in box]
        xs = [point[0] for point in box]
        items.append({"text": str(text).strip(), "conf": float(conf), "top": min(ys), "bottom": max(ys), "left": min(xs)})
    if not items:
        return [], 0.0
    heights = sorted(item["bottom"] - item["top"] for item in items)
    tolerance = max(4.0, heights[len(heights) // 2] * 0.5)
    lines = []
    for item in sorted(items, key=lambda entry: ((entry["top"] + entry["bottom"]) / 2, entry["left"])):
        center = (item["top"] + item["bottom"]) / 2
        if lines and abs(lines[-1]["center"] - center) <= tolerance:
            lines[-1]["items"].append(item)
        else:
            lines.append({"center": center, "items": [item]})
    texts = [" ".join(entry["text"] for entry in sorted(line["items"], key=lambda entry: entry["left"])) for line in lines]
    return texts, sum(item["conf"] for item in items) / len(items)


class OCREngine:
    """Một engine cho cả lượt; ảnh lỗi trả status=error, ảnh không có chữ trả empty."""
    def __init__(self, langs=("vi", "en"), gpu=False, min_conf=0.35, *, model_dir=None, download=True):
        if not 0 <= min_conf <= 1:
            raise ValueError("Ngưỡng tin cậy OCR phải trong khoảng 0–1.")
        try:
            import easyocr
            import torch
        except (ImportError, OSError) as error:
            raise RuntimeError("Chưa nạp được thư viện OCR. Chạy .\\.venv\\Scripts\\python.exe "
                               "-m pip install -r requirements.txt. Chi tiết: " + str(error)) from error
        self.langs, self.min_conf = tuple(langs), min_conf
        self.model_dir = Path(model_dir) if model_dir else model_directory()
        self.model_dir.mkdir(parents=True, exist_ok=True)
        if not gpu:
            torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
        try:
            self.reader = easyocr.Reader(list(langs), gpu=gpu, verbose=False,
                model_storage_directory=str(self.model_dir),
                user_network_directory=str(self.model_dir / "user_network"), download_enabled=download)
        except Exception as error:
            raise RuntimeError(f"Không nạp được model OCR tại {self.model_dir}. "
                               "Chạy main.py ocr --prepare khi có mạng. Chi tiết: " + str(error)) from error

    @staticmethod
    def _load(path):
        # Pillow mở được đường dẫn tiếng Việt trên Windows và xử lý chiều ảnh EXIF.
        import numpy as np
        from PIL import Image, ImageOps
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image)
            if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGBA", rgba.size, "white")
                image = Image.alpha_composite(background, rgba)
            return np.asarray(image.convert("RGB"))[:, :, ::-1].copy()

    @staticmethod
    def _preprocess(img):
        """Trả về các biến thể ảnh để thử: ảnh màu đã phóng to và bản xám tăng tương phản."""
        import cv2
        height, width = img.shape[:2]
        longest = max(height, width)
        scale = min(MAX_SCALE, TARGET_SIDE / longest) if longest < TARGET_SIDE else min(1.0, 2400 / longest)
        if abs(scale - 1) > 0.05:
            interpolation = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=interpolation)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        contrast = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        return [img, contrast]

    def read(self, path: str) -> dict:
        """Không biến ảnh hỏng hoặc lỗi suy luận thành kết quả 'không có chữ'."""
        started = time.monotonic()
        result = {"text": "", "urls": [], "phones": [], "confidence": 0.0, "status": "error",
                  "engine": "easyocr", "version": OCR_VERSION, "languages": list(self.langs),
                  "min_confidence": self.min_conf}
        try:
            path = Path(path)
            result["file_hash"] = hashlib.sha256(path.read_bytes()).hexdigest()
            image = self._load(path)
            best_lines, best_conf, best_score, best_regions = [], 0.0, -1.0, []
            for variant in self._preprocess(image):
                detections = self.reader.readtext(variant, detail=1, paragraph=False, workers=0, batch_size=1)
                lines, confidence = order_lines(detections, self.min_conf)
                score = confidence * sum(len(line) for line in lines)
                if score > best_score:
                    best_lines, best_conf, best_score = lines, confidence, score
                    height, width = variant.shape[:2]
                    best_regions = []
                    for box, value, conf in detections:
                        if conf >= self.min_conf and str(value).strip():
                            xs, ys = [float(point[0]) / width for point in box], [float(point[1]) / height for point in box]
                            best_regions.append({'text': str(value).strip(), 'bbox': [max(0., min(xs)), max(0., min(ys)),
                                                                                   min(1., max(xs)), min(1., max(ys))]})
                if best_conf >= GOOD_CONFIDENCE and sum(len(line) for line in best_lines) >= 20:
                    break
            text = "\n".join(best_lines)
            phones = {re.sub(r"[\s.]", "", phone.strip()) for phone in PHONE_RE.findall(text)}
            result.update(text=text, urls=sorted(set(URL_RE.findall(text))), phones=sorted(phones),
                          confidence=round(best_conf, 3), status="ok" if text else "empty", regions=best_regions)
        except Exception as error:
            result["error"] = f"{type(error).__name__}: {error}"[:1000]
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        return result
