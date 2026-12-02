"""Đối chiếu trích dẫn, chỉ bỏ khác biệt trình bày và luôn trả đoạn từ nguồn gốc."""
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
