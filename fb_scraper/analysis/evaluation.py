"""Hiệu chỉnh ngưỡng bằng dữ liệu thực nghiệm.

Nhãn thật (ground truth) lấy theo thứ tự ưu tiên:
  1. Kết quả duyệt thủ công: CONFIRMED_SCAM = 1, FALSE_POSITIVE = 0 (bảng current_risk_assessments).
  2. Nhãn có sẵn trong dataset đã nhập (posts.metadata.label).
Với mỗi ngưỡng t, bài có risk_score ≥ t được coi là "gắn cờ" và tính precision, recall, F1, FPR.
Ngưỡng gợi ý: medium = ngưỡng có recall ≥ 0,9 cao nhất (sàng lọc rộng), high = ngưỡng có F1 lớn nhất
(ưu tiên kiểm tra trước). Kết quả chỉ có giá trị trên tập đã gán nhãn, cần đủ mẫu mới đáng tin.
"""
import json
from fb_scraper.analysis.sampling import selection_summary


def labeled_scores(db):
    rows = db.execute("SELECT r.post_id,r.risk_score,l.label,l.origin,l.data_split,l.post_version_id "
                      "FROM current_risk_assessments r JOIN current_labels l ON l.post_id=r.post_id").fetchall()
    samples = []
    for post_id, score, label, origin, split, version in rows:
        truth = {"scam": 1, "legit": 0}.get(label)
        source = "review" if origin == "manual" else "dataset"
        # Không dùng nhãn của nội dung cũ khi bài đã sửa chữ (số tương tác đổi không làm nhãn lỗi thời).
        if version is not None:
            old = db.execute("SELECT content_sha256 FROM post_versions WHERE id=?", (version,)).fetchone()
            latest = db.execute("SELECT content_sha256 FROM post_versions WHERE post_id=? ORDER BY id DESC LIMIT 1",
                                (post_id,)).fetchone()
            if old and latest and old[0] != latest[0]:
                continue
        if truth is not None:
            samples.append({"post_id": post_id, "score": score, "label": truth, "source": source, "data_split": split})
    return samples


def metrics_at(samples, threshold):
    tp = sum(1 for item in samples if item["score"] >= threshold and item["label"] == 1)
    fp = sum(1 for item in samples if item["score"] >= threshold and item["label"] == 0)
    fn = sum(1 for item in samples if item["score"] < threshold and item["label"] == 1)
    tn = sum(1 for item in samples if item["score"] < threshold and item["label"] == 0)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(precision, 3),
            "recall": round(recall, 3), "f1": round(f1, 3), "fpr": round(fp / (fp + tn), 3) if fp + tn else 0.0}


def evaluate(db, settings, step=5):
    samples = labeled_scores(db)
    positives = sum(item["label"] for item in samples)
    result = {"samples": len(samples), "positives": positives, "negatives": len(samples) - positives,
              "sources": {key: sum(1 for item in samples if item["source"] == key) for key in ("review", "dataset")},
              "current": settings["risk_thresholds"], "curve": [], "suggested": None, "at_current": {}}
    result["sampling"] = selection_summary(db, [item["post_id"] for item in samples])
    if result["sampling"]["unknown"]:
        result["sampling_note"] = (f"Có {result['sampling']['unknown']} mẫu chưa có cấu hình thu thập để đối chiếu. "
                                   "Cần xác minh dữ liệu đầu vào được lấy khi bộ lọc tắt.")
    filtered = result["sampling"]["filtered_only"]
    if filtered:
        result["note"] = (f"Có {filtered} mẫu chỉ được ghi nhận qua lượt thu thập bật bộ lọc dấu hiệu. "
                          "Chưa tính chỉ số hoặc đề xuất ngưỡng cho tập bị chọn mẫu này. "
                          "Cần thu lại với bộ lọc tắt và gán nhãn cả mẫu bình thường lẫn mẫu lừa đảo.")
        return result
    if not samples or positives in (0, len(samples)):
        result["note"] = "Cần cả mẫu lừa đảo và mẫu bình thường đã gán nhãn để hiệu chỉnh ngưỡng."
        return result
    calibration = [item for item in samples if item.get("data_split") == "val"]
    if not calibration:
        calibration = [item for item in samples if item.get("data_split") is None]
    if not calibration or len({item["label"] for item in calibration}) < 2:
        result["note"] = "Cần cả hai lớp trong tập val để chọn ngưỡng; không chọn ngưỡng từ train/test."
        return result
    result["calibration_split"] = "val" if calibration[0].get("data_split") == "val" else "unassigned"
    curve = [metrics_at(calibration, threshold) for threshold in range(step, 100, step)]
    result["curve"] = curve
    best_f1 = max(curve, key=lambda item: (item["f1"], item["precision"], item["threshold"]))
    recall_ok = [item for item in curve if item["recall"] >= 0.9 and item["threshold"] < best_f1["threshold"]]
    medium = max(recall_ok, key=lambda item: item["threshold"])["threshold"] if recall_ok else \
        max(1, min(best_f1["threshold"] - 1, best_f1["threshold"] - 2 * step))
    result["suggested"] = {"medium": medium, "high": best_f1["threshold"]}
    result["at_current"] = {name: metrics_at(samples, value) for name, value in settings["risk_thresholds"].items()}
    result["by_split"] = {split: {name: metrics_at([item for item in samples if item.get("data_split") == split], value)
                                  for name, value in settings["risk_thresholds"].items()}
                           for split in ("train", "val", "test")}
    result["misclassified_at_high"] = [
        {"post_id": item["post_id"], "score": item["score"], "label": item["label"]} for item in samples
        if (item["score"] >= settings["risk_thresholds"]["high"]) != bool(item["label"])][:30]
    if len(samples) < 30:
        result["note"] = f"Chỉ có {len(samples)} mẫu có nhãn; ngưỡng gợi ý mang tính tham khảo."
    return result


def as_text(result):
    lines = [f"Mẫu có nhãn: {result['samples']} (lừa đảo {result['positives']}, bình thường {result['negatives']})"]
    if result.get("note"):
        lines.append("Lưu ý: " + result["note"])
    if result.get("sampling_note"):
        lines.append(result["sampling_note"])
    if result["curve"]:
        lines.append("Ngưỡng  Precision  Recall  F1     FPR")
        for item in result["curve"]:
            lines.append(f"{item['threshold']:>6}  {item['precision']:>9}  {item['recall']:>6}  {item['f1']:<5}  {item['fpr']}")
        lines.append("Ngưỡng hiện tại: " + json.dumps(result["current"]) +
                     " → gợi ý: " + json.dumps(result["suggested"]))
    return "\n".join(lines)
