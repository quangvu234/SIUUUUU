"""Đối chiếu mẫu có nhãn với cấu hình thu thập đã ghi, không suy đoán dữ liệu thiếu provenance."""


def selection_summary(db, post_ids):
    wanted = set(post_ids)
    result = {"filtered_only": 0, "unfiltered": 0, "mixed": 0, "unknown": len(wanted)}
    if not wanted:
        return result
    rows = db.execute("""SELECT h.post_id,
        max(coalesce(json_extract(r.config,'$.options.scam_filter')=1,0)
            OR coalesce(json_extract(r.config,'$.scam_filter')=1,0)
            OR coalesce(json_type(r.config,'$.filter_snapshot')='object',0)),
        max(json_type(r.config,'$.options.scam_filter')='false'
            OR json_type(r.config,'$.scam_filter')='false')
        FROM post_hits h JOIN crawl_runs r ON r.id=h.run_id GROUP BY h.post_id""")
    for identity, filtered, unfiltered in rows:
        if identity not in wanted:
            continue
        if unfiltered:
            result["unfiltered"] += 1
            result["mixed"] += int(bool(filtered))
        elif filtered:
            result["filtered_only"] += 1
        else:
            continue
        result["unknown"] -= 1
    return result
