"""Chuẩn hóa phản hồi AI, chia đoạn có mã và đối chiếu bằng chứng."""
import json
import re
import unicodedata


# Không xóa chữ, dấu tiếng Việt, chữ số, dấu âm/dương hoặc dấu câu trong bằng chứng.
INVISIBLE_FORMATTING = {"\u200b", "\u2060", "\ufeff"}


def _canonical(text):
    """Chuẩn hóa Unicode/khoảng trắng kèm ánh xạ về vị trí trong văn bản gốc."""
    chars, spans = [], []
    start = 0
    while start < len(text):
        end = start + 1
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        for char in unicodedata.normalize("NFKC", text[start:end]):
            if char in INVISIBLE_FORMATTING:
                continue
            if char.isspace():
                if chars and chars[-1] == " ":
                    spans[-1] = (spans[-1][0], end)
                    continue
                char = " "
            chars.append(char)
            spans.append((start, end))
        start = end
    return "".join(chars), spans


def source_quote(quote, text):
    """Không dùng fuzzy matching: đổi từ, số, phủ định hoặc sai nguồn đều bị từ chối."""
    quote = quote.strip()
    if not quote:
        return None
    if quote in text:
        return quote
    wanted, _ = _canonical(quote)
    wanted = wanted.strip()
    if not wanted:
        return None
    canonical, spans = _canonical(text)
    offset = 0
    while True:
        found = canonical.find(wanted, offset)
        if found < 0:
            return None
        stop = found + len(wanted)
        # Không khớp một phần ký tự mở rộng (ví dụ 'f' bên trong chữ ghép 'ﬀ').
        begins = found == 0 or spans[found - 1] != spans[found]
        ends = stop == len(spans) or spans[stop - 1] != spans[stop]
        if begins and ends:
            return text[spans[found][0]:spans[stop - 1][1]]
        offset = found + 1


CHUNK_SIZE = 400


def catalog(segments):
    """Mỗi quote là lát cắt liên tục từ đúng nguồn, không viết lại hoặc bỏ phủ định."""
    result = []
    for segment in segments:
        text, start = segment["text"], 0
        while start < len(text):
            end = min(start + CHUNK_SIZE, len(text))
            if end < len(text):
                # Ưu tiên hết dòng/câu, sau đó khoảng trắng; không cắt đôi từ dài thường gặp.
                boundaries = list(re.finditer(r"\n|(?<=[.!?。！？])\s+", text[start:end]))
                if boundaries and boundaries[-1].start() >= CHUNK_SIZE // 3:
                    end = start + boundaries[-1].end()
                else:
                    boundary = text.rfind(" ", start + CHUNK_SIZE // 2, end)
                    if boundary >= 0:
                        end = boundary + 1
            quote = text[start:end].strip()
            if quote:
                result.append({"quote_id": f"e{len(result) + 1}",
                               "source_id": segment["source_id"], "quote": quote})
            start = end
    return result


def wire_segments(segments, quotes):
    """Gửi toàn bộ văn bản một lần dưới dạng đoạn có mã, giữ thứ tự nguồn/đoạn."""
    grouped = {}
    for item in quotes:
        grouped.setdefault(item["source_id"], []).append({"quote_id": item["quote_id"], "text": item["quote"]})
    return [{"source_id": segment["source_id"], "excerpts": grouped[segment["source_id"]]}
            for segment in segments if segment["source_id"] in grouped]


def normalize(raw, segments, quotes):
    if not isinstance(raw, str):
        return raw, []
    changes = []
    stripped = raw.strip()
    fence = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", stripped, re.IGNORECASE)
    if fence:
        stripped = fence[1]
        changes.append("json_fence")
    try:
        value = json.loads(stripped)
    except (ValueError, RecursionError):
        return raw, []
    if not isinstance(value, dict):
        return raw, []
    allowed = {"intent": {"news", "opinion", "quotation", "satire", "call_to_action", "other", "mixed_unknown"},
               "suggested_label": {"needs_verification", "no_claims", "insufficient_data"}}
    for key, options in allowed.items():
        item = value.get(key)
        if isinstance(item, str) and item.strip().lower() in options and item != item.strip().lower():
            value[key] = item.strip().lower()
            changes.append(key + "_format")
    sources = {item["source_id"] for item in segments}
    identities = {item["quote_id"] for item in quotes}
    for field in ("evidence", "claims"):
        if not isinstance(value.get(field), list):
            continue
        for item in value[field]:
            if not isinstance(item, dict):
                continue
            for key, options in (("source_id", sources), ("quote_id", identities)):
                original = item.get(key)
                canonical = original.strip().lower() if isinstance(original, str) else None
                if canonical in options and canonical != original:
                    item[key] = canonical
                    changes.append(key + "_format")
    return (json.dumps(value, ensure_ascii=False), list(dict.fromkeys(changes))) if changes else (raw, [])
