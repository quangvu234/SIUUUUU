"""API truy vết: lượt cào, lịch sử dự đoán, nhãn độc lập và thực thể."""
from fb_scraper.storage import crawl_store, entity_store, label_store


def get(db, path, params):
    first = lambda key, default="": params.get(key, [default])[0]
    if path == "/api/analysis/runs":
        return {"runs": crawl_store.list_runs(db, int(first("limit", "50")))}
    if path == "/api/analysis/labels":
        if "split" in params:
            raise ValueError("Chức năng chia tập dữ liệu đã được bỏ; chỉ còn kết quả duyệt bài.")
        return {"labels": label_store.list_labels(db)}
    if path == "/api/analysis/entities":
        return {"entities": entity_store.list_entities(db, first("type") or None,
                    first("value") or None, int(first("limit", "200")))}
    if path.startswith("/api/analysis/history/"):
        post_id = int(path.rsplit("/", 1)[-1])
        return {"assessments": crawl_store.assessment_history(db, post_id), "labels": label_store.history(db, post_id)}
    return None


def post(db, payload):
    if "data_split" in payload:
        raise ValueError("Chức năng chia tập dữ liệu đã được bỏ; chỉ còn kết quả duyệt bài.")
    return label_store.set_label(db, int(payload["post_id"]), payload.get("label"),
        labeler=payload.get("labeler", "local"), guideline_ver=payload.get("guideline_ver", "1"),
        note=(payload.get("note") or "")[:1000] or None)
