"""Nhóm văn bản tương đồng để hỗ trợ đọc đối chiếu, không suy luận về tác giả."""
import re
import unicodedata


def tokens(text):
    return re.findall(r"\w+", unicodedata.normalize("NFC", text or "").casefold())


def compare(db, limit=200, threshold=0.8):
    if type(limit) is not int or not 2 <= limit <= 500:
        raise ValueError("Giới hạn so sánh phải từ 2 đến 500 bài.")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0.5 <= threshold <= 1:
        raise ValueError("Ngưỡng tương đồng phải từ 0,5 đến 1.")
    total = db.execute("SELECT count(*) FROM posts WHERE length(trim(coalesce(content,'')))>0").fetchone()[0]
    rows = db.execute("SELECT id,url,content FROM posts WHERE length(trim(coalesce(content,'')))>0 ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    entries, features = {}, {}
    for identity, url, content in rows:
        words = tokens(content)
        if len(words) < 3:
            continue
        entries[identity] = {"post_id": identity, "url": url, "preview": content[:300]}
        features[identity] = (tuple(words), {tuple(words[i:i + 6]) for i in range(len(words) - 5)})
    edges, neighbors = [], {identity: set() for identity in entries}
    identities = list(entries)
    for i, left in enumerate(identities):
        for right in identities[i + 1:]:
            a, b = features[left], features[right]
            union = a[1] | b[1]
            score = 1.0 if a[0] == b[0] else len(a[1] & b[1]) / len(union) if union else 0.0
            if score >= threshold:
                edges.append({"left": left, "right": right, "similarity": round(score, 4)})
                neighbors[left].add(right)
                neighbors[right].add(left)
    groups, visited = [], set()
    for identity in identities:
        if identity in visited or not neighbors[identity]:
            continue
        pending, group = [identity], set()
        while pending:
            member = pending.pop()
            if member in group:
                continue
            group.add(member)
            pending.extend(neighbors[member] - group)
        visited.update(group)
        groups.append({"id": len(groups) + 1, "items": [entries[key] for key in sorted(group)],
                       "matches": [edge for edge in edges if edge["left"] in group and edge["right"] in group]})
    return {"groups": groups, "scanned": len(rows), "total": total, "truncated": total > len(rows),
            "threshold": threshold, "note": "So sánh nội dung bằng Jaccard trên cụm 6 từ, bỏ qua văn bản dưới 3 từ. "
            "Nhóm gồm các bài có liên kết tương đồng, không có nghĩa mọi cặp trong nhóm đều giống nhau. "
            "Kết quả không chứng minh có sự phối hợp hoặc thông tin sai."}
