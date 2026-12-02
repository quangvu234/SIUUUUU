"""Khoảng ngày thu thập và nguồn dùng chung giữa Dashboard và hàng đợi duyệt."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re


VN = timezone(timedelta(hours=7))
POST_DAY = "date(p.collected_at,'+7 hours')"


@dataclass(frozen=True)
class Scope:
    start: str
    end: str
    origin: str

    @classmethod
    def parse(cls, params):
        def first(key, default=""):
            return params.get(key, [default])[0]

        period = first("period", "7")
        start = end = ""
        if period in {"7", "30"}:
            today = datetime.now(VN).date()
            start = (today - timedelta(days=int(period)-1)).isoformat()
            end = today.isoformat()
        elif period == "custom":
            start, end = first("from"), first("to")
            try:
                if date.fromisoformat(start).isoformat() != start or date.fromisoformat(end).isoformat() != end or start > end:
                    raise ValueError
            except ValueError:
                raise ValueError("Chọn ngày bắt đầu và ngày kết thúc hợp lệ.") from None
        elif period != "all":
            raise ValueError("Khoảng thời gian không hợp lệ.")
        origin = first("origin")
        if origin and not (re.fullmatch(r"s:[1-9][0-9]{0,17}", origin) or origin.startswith("kw:") and len(origin) > 3):
            raise ValueError("Nguồn không hợp lệ.")
        return cls(start, end, origin)

    def dates(self, column):
        return (f"{column} BETWEEN ? AND ?", [self.start, self.end]) if self.start else ("1", [])

    def posts(self):
        clause, values = self.dates(POST_DAY)
        if self.origin.startswith("kw:"):
            clause += " AND EXISTS (SELECT 1 FROM post_hits h WHERE h.post_id=p.id AND h.discovery_key=?)"
            values.append(self.origin)
        elif self.origin:
            source_id = int(self.origin[2:])
            clause += " AND (p.source_id=? OR EXISTS (SELECT 1 FROM post_hits h WHERE h.post_id=p.id AND h.source_id=?))"
            values.extend([source_id, source_id])
        return clause, values


def timeline(days, scope):
    """Gộp các khoảng dài và điền số 0 cho những khoảng trống."""
    known = [day for day in days if day]
    if not scope.start and not known:
        return "day", []
    start = date.fromisoformat(scope.start or min(known))
    end = date.fromisoformat(scope.end or max(known))
    span = (end - start).days + 1
    if span <= 31:
        unit, width = "day", 1
    elif span <= 180:
        unit, width = "week", 7
    elif span <= 915:
        unit, width = "month", 1
    else:
        unit, width = "year", max(1, (end.year - start.year + 31) // 31)
    def index(day):
        if unit == "month":
            return 12 * (day.year - start.year) + day.month - start.month
        if unit == "year":
            return (day.year - start.year) // width
        return (day - start).days // width
    def beginning(i):
        if unit == "month":
            year, month = divmod(start.year * 12 + start.month - 1 + i, 12)
            return date(year, month + 1, 1)
        if unit == "year":
            return date(start.year + width * i, 1, 1)
        return start + timedelta(days=width * i)
    size = index(end) + 1
    buckets = [{"from": max(start, beginning(i)).isoformat(),
                "to": (beginning(i+1) - timedelta(days=1) if i+1 < size else end).isoformat(),
                "posts": 0} for i in range(size)]
    for day in known:
        buckets[index(date.fromisoformat(day))]["posts"] += days[day]
    return unit, buckets
