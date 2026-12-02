"""Risk Scoring Engine.

Công thức (mọi số hạng đều hiển thị trong phần giải thích):
    1. Mỗi rule kích hoạt có điểm hiệu lực e_r = w_r × m_r × s_r
         m_r = hệ số ngữ cảnh cảnh báo (mặc định 0,3) nếu bài được phân loại là bài CẢNH BÁO,
               hoặc nếu mọi bằng chứng của rule nằm trong câu cảnh báo; ngược lại m_r = 1.
         s_r = 0,7 cho bình luận đã xác nhận là tác giả, 1 cho bài/OCR của bài (cấu hình được).
    2. Chống cộng trùng: các rule cùng nhóm tương đương (dedup_group) chỉ lấy  max(e_r).
    3. Rule kết hợp (COMBO) được xét trên tập nhóm đã kích hoạt rồi cộng như một nhóm riêng.
    4. risk_score = min(100, làm tròn(Σ_nhóm max e_r)).
    5. Mức: LOW < medium ≤ MEDIUM < high ≤ HIGH (ngưỡng cấu hình trong analysis_settings).
Reaction/share/số bình luận KHÔNG tham gia công thức. Điểm là mức ưu tiên kiểm tra,
không phải xác suất bài viết là lừa đảo.
"""
from fb_scraper.analysis.default_rules import MENTION_GROUPS
from fb_scraper.analysis.features import extract
from fb_scraper.analysis.rules import document_context, match_rule, mention_matches

CATEGORY_LABELS = {
    "JOB_SCAM_INDICATORS": "Dấu hiệu lừa đảo tuyển dụng",
    "INVESTMENT_SCAM_INDICATORS": "Dấu hiệu lừa đảo đầu tư",
    "JOB_TO_INVESTMENT_INDICATORS": "Tuyển dụng chuyển hướng sang đầu tư",
    "MIXED_INDICATORS": "Dấu hiệu tuyển dụng và đầu tư",
    "RECOVERY_SCAM_INDICATORS": "Dịch vụ 'lấy lại tiền bị lừa'",
    "OTHER_INDICATORS": "Dấu hiệu chung",
    "WARNING_OR_AWARENESS": "Bài cảnh báo/nâng cao nhận thức",
    "NO_INDICATOR": "Chưa phát hiện dấu hiệu",
}
LEVEL_LABELS = {"LOW": "Thấp", "MEDIUM": "Trung bình", "HIGH": "Cao"}


def risk_level(score, thresholds):
    if score >= thresholds["high"]:
        return "HIGH"
    if score >= thresholds["medium"]:
        return "MEDIUM"
    return "LOW"


def _category(groups, context, combos):
    if context["type"] == "WARNING":
        return "WARNING_OR_AWARENESS"
    if not groups:
        return "NO_INDICATOR"
    if "I07" in combos:
        return "JOB_TO_INVESTMENT_INDICATORS"
    totals = {"JOB": 0.0, "INVESTMENT": 0.0, "COMMON": 0.0}
    shared = []
    for item in groups.values():
        # Nhóm tương đương chứa rule của cả hai loại (J06/I03 "nạp tiền để nhận lại") được quy
        # cho loại đang chiếm ưu thế ở các nhóm còn lại, tránh bài đầu tư bị gắn nhãn tuyển dụng.
        if {"JOB", "INVESTMENT"} <= item.get("categories", set()):
            shared.append(item)
            continue
        totals[item["category"]] = totals.get(item["category"], 0) + item["effective"]
    for item in shared:
        totals["JOB" if totals["JOB"] >= totals["INVESTMENT"] else "INVESTMENT"] += item["effective"]
    if "recovery_scam" in groups and totals["JOB"] < 15 and totals["INVESTMENT"] < 15:
        return "RECOVERY_SCAM_INDICATORS"
    if totals["JOB"] >= 15 and totals["INVESTMENT"] >= 15:
        return "MIXED_INDICATORS"
    if totals["JOB"] == 0 and totals["INVESTMENT"] == 0:
        return "OTHER_INDICATORS"
    return "JOB_SCAM_INDICATORS" if totals["JOB"] >= totals["INVESTMENT"] else "INVESTMENT_SCAM_INDICATORS"


def _select_groups(triggered):
    groups, suppressed = {}, []
    for item in sorted(triggered, key=lambda entry: (-entry["effective"], entry["rule"]["priority"])):
        rule = item["rule"]
        if rule["group"] in groups:
            suppressed.append({"rule_id": rule["rule_id"], "kept": groups[rule["group"]]["rule_id"],
                               "group": rule["group"]})
            groups[rule["group"]]["categories"].add(rule["category"])
            continue
        groups[rule["group"]] = {"rule_id": rule["rule_id"], "category": rule["category"],
            "categories": {rule["category"]}, "effective": item["effective"],
            "source_multiplier": item["source_multiplier"], "evidence": item["evidence"]}
    return groups, suppressed


def assess(segments, features, rules, settings):
    """Gộp tối đa một đóng góp mỗi rule/nhóm; bình luận tác giả dùng hệ số riêng."""
    factor = settings["warning_context_factor"]
    comment_factor = settings.get("author_comment_factor", 0.7)
    if comment_factor <= 0:
        segments = [item for item in segments if item.get("comment_id") is None]
    context = document_context(segments, features)
    max_evidence = settings.get("max_evidence_per_rule", 3)
    main = [item for item in segments if item.get("comment_id") is None]
    comments = {}
    for item in segments:
        if item.get("comment_id") is not None:
            comments.setdefault(item["comment_id"], []).append(item)
    candidates = [(main, features, 1.0)]
    candidates.extend((items, extract("\n".join(item["text"] for item in items)), comment_factor)
                      for items in comments.values())
    triggered = []
    for rule in rules:
        if rule["category"] == "COMBO":
            continue
        best = None
        for items, observed, source_factor in candidates:
            if not items or source_factor <= 0:
                continue
            evidence = match_rule(rule, items, observed, settings, max_evidence)
            if not evidence:
                continue
            warning_factor = 1.0
            if not rule.get("ignore_warning_context") and (
                    context["type"] == "WARNING" or all(item["warning"] for item in evidence)):
                warning_factor = factor
            multiplier = warning_factor * source_factor
            evidence = [{**item, "source_multiplier": source_factor} for item in evidence]
            if items[0].get("comment_id") is not None:
                for item in evidence:
                    item["comment_id"] = items[0]["comment_id"]
                    if item["source"] == "features":
                        item["source"] = "author_comment"
            entry = {"rule": rule, "evidence": evidence, "multiplier": multiplier,
                     "source_multiplier": source_factor, "context_multiplier": warning_factor,
                     "effective": rule["weight"] * multiplier}
            if best is None or entry["effective"] > best["effective"]:
                best = entry
        if best is not None:
            triggered.append(best)

    groups, _ = _select_groups(triggered)
    present = {key: entry["source_multiplier"] for key, entry in groups.items()}
    mentions = mention_matches(segments, MENTION_GROUPS)
    for key, items in mentions.items():
        reliability = max(comment_factor if item.get("comment_id") is not None else 1.0 for item in items)
        if reliability > 0:
            present[key] = max(present.get(key, 0), reliability)
    combos = {}
    for rule in rules:
        if rule["category"] != "COMBO":
            continue
        choices = [clause["groups"] & present.keys() for clause in rule["_clauses"] if clause["kind"] == "groups"]
        if not choices or not all(choices):
            continue
        selected = [max(sorted(options), key=lambda key: (present[key], key in groups)) for options in choices]
        source_factor = min(present[key] for key in selected)
        warning_factor = factor if context["type"] == "WARNING" else 1.0
        evidence = []
        for key in dict.fromkeys(selected):
            if key in groups:
                evidence.extend(groups[key]["evidence"])
            else:
                segment = max(mentions[key], key=lambda item: comment_factor if item.get("comment_id") is not None else 1.0)
                evidence.append({"source": segment["source"], "text": segment["text"][:500],
                                 "terms": [], "warning": segment["warning"], "comment_id": segment.get("comment_id")})
        contributors = sorted(groups[key]["rule_id"] for key in set(selected) & groups.keys())
        evidence.insert(0, {"source": "rules", "text": "Kết hợp: " + ", ".join(contributors),
                           "terms": contributors, "warning": False, "source_multiplier": source_factor})
        multiplier = source_factor * warning_factor
        combos[rule["rule_id"]] = True
        triggered.append({"rule": rule, "evidence": evidence, "multiplier": multiplier,
                          "source_multiplier": source_factor, "context_multiplier": warning_factor,
                          "effective": rule["weight"] * multiplier})

    groups, suppressed = _select_groups(triggered)
    score = min(100, round(sum(item["effective"] for item in groups.values())))
    level = risk_level(score, settings["risk_thresholds"])
    category = _category({key: value for key, value in groups.items() if value["category"] != "COMBO"},
                         context, combos)
    counted = {entry["rule_id"] for entry in groups.values()}
    matches = [{"rule_id": item["rule"]["rule_id"], "name": item["rule"]["name"],
                "category": item["rule"]["category"], "group": item["rule"]["group"],
                "weight": item["rule"]["weight"], "multiplier": item["multiplier"],
                "source_multiplier": item["source_multiplier"], "context_multiplier": item["context_multiplier"],
                "points": round(item["effective"], 1) if item["rule"]["rule_id"] in counted else 0,
                "counted": item["rule"]["rule_id"] in counted,
                "reason": item["rule"]["description"], "evidence": item["evidence"]}
               for item in sorted(triggered, key=lambda entry: entry["rule"]["rule_id"])]
    return {"risk_score": score, "risk_level": level, "category": category,
            "matched_rules": [item["rule_id"] for item in matches],
            "matches": matches, "suppressed": suppressed, "context": context,
            "explanation": explain(score, level, category, matches, suppressed, context, settings)}


def explain(score, level, category, matches, suppressed, context, settings):
    if not matches:
        text = "Không có rule nào kích hoạt."
    else:
        parts = []
        for item in matches:
            if not item["counted"]:
                continue
            factors = []
            if item.get("context_multiplier", 1) != 1:
                factors.append(f"×{item['context_multiplier']:g} ngữ cảnh cảnh báo")
            if item.get("source_multiplier", 1) != 1:
                factors.append(f"×{item['source_multiplier']:g} bình luận tác giả")
            suffix = ", " + ", ".join(factors) if factors else ""
            parts.append(f"{item['rule_id']} {item['name']} (+{item['points']:g}{suffix})")
        text = f"Điểm {score} = " + " + ".join(parts)
        if score == 100:
            text += " (giới hạn tối đa 100)"
        text += "."
    if suppressed:
        text += " Không cộng trùng: " + "; ".join(
            f"{item['rule_id']} (cùng nhóm '{item['group']}' với {item['kept']})" for item in suppressed) + "."
    if context["type"] == "WARNING":
        text += (f" Bài được nhận diện là nội dung CẢNH BÁO (từ cảnh báo: {', '.join(context['warning_terms'][:5])}); "
                 f"điểm các rule bị nhân {settings['warning_context_factor']:g}.")
    thresholds = settings["risk_thresholds"]
    text += (f" Mức {LEVEL_LABELS[level]} theo ngưỡng {thresholds['medium']}/{thresholds['high']}."
             f" Phân loại: {CATEGORY_LABELS[category]}."
             " Điểm là mức ưu tiên kiểm tra thủ công, không phải xác suất bài viết là lừa đảo;"
             " reaction/share/số bình luận không được dùng để tính điểm.")
    return text
