"""OCR độc lập và thu bù ảnh trong database; CPU mặc định."""
import argparse
import importlib.util
import json

from fb_scraper.common.ocr import OCREngine, model_directory


def run_cli(argv=None):
    parser = argparse.ArgumentParser(description="Đọc chữ tiếng Việt/Anh trong ảnh bằng EasyOCR.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--image", metavar="PATH", help="đọc một ảnh, không thay đổi database")
    action.add_argument("--pending", action="store_true", help="OCR ảnh đã tải trong database và chấm lại bài")
    action.add_argument("--prepare", action="store_true", help="tải và kiểm tra model OCR")
    action.add_argument("--check", action="store_true", help="kiểm tra thư viện, không tải model")
    parser.add_argument("--post", help="chỉ OCR ảnh của post_key này khi dùng --pending")
    parser.add_argument("--force", action="store_true", help="đọc lại cả ảnh đã OCR")
    parser.add_argument("--gpu", action="store_true", help="yêu cầu EasyOCR sử dụng GPU")
    args = parser.parse_args(argv)
    if (args.post or args.force) and not args.pending:
        parser.error("--post và --force chỉ dùng cùng --pending.")
    if args.check:
        modules = {name: importlib.util.find_spec(name) is not None for name in ("easyocr", "torch", "cv2", "numpy", "PIL")}
        print(json.dumps({"dependencies": modules, "model_directory": str(model_directory()),
                          "models": [path.name for path in model_directory().glob("*.pth")]}, ensure_ascii=False, indent=2))
        raise SystemExit(0 if all(modules.values()) else 1)
    try:
        print("Đang nạp OCR tiếng Việt/Anh…", flush=True)
        engine = OCREngine(gpu=args.gpu)
        if args.prepare:
            print(f"OCR sẵn sàng. Model: {engine.model_dir}")
        elif args.image:
            result = engine.read(args.image)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result["status"] == "error":
                raise SystemExit(1)
        else:
            from fb_scraper.analysis.pipeline import run_analysis
            from fb_scraper.ocr.service import process_media
            from fb_scraper.storage import database as storage
            db = storage.init_db()
            try:
                stats = process_media(db, engine, post_key=args.post, force=args.force)
                stats["analysis"] = run_analysis(db, post_ids=stats["post_ids"])
                storage.export_jsonl(db)
                print(json.dumps(stats, ensure_ascii=False, indent=2))
            finally:
                db.close()
            if stats["errors"]:
                raise SystemExit(1)
    except (RuntimeError, OSError, ValueError) as error:
        parser.exit(1, f"LỖI OCR: {error}\n")
