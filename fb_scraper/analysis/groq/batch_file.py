"""Lưu hàng đợi cục bộ nguyên tử; không chứa key, văn bản bài hoặc phản hồi thô."""
import json
import os
import tempfile


def read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("items"), list):
            raise ValueError()
        return value
    except FileNotFoundError:
        return {"status": "idle", "items": [], "message": "Chưa có lượt phân tích tất cả."}
    except (OSError, ValueError):
        raise ValueError("Không đọc được hàng đợi Groq cục bộ. Chưa bắt đầu yêu cầu AI.") from None


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".groq-batch-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def summary(value):
    items = value["items"]
    counts = {key: sum(item["status"] == key for item in items) for key in ("pending", "done", "cached", "failed")}
    return {**{key: entry for key, entry in value.items() if key != "items"}, **counts,
            "total": len(items), "processed": counts["done"] + counts["cached"] + counts["failed"],
            "errors": [{"post_id": item["post_id"], "error": item.get("error", "")}
                       for item in items if item["status"] == "failed"][-10:]}
