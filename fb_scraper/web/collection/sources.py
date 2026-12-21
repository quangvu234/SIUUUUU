"""Kiểm tra đầu vào và phân loại nguồn của giao diện."""
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Literal

from fb_scraper.common.urls import canonical_entity_url, canonical_post_url, FACEBOOK_HOSTS


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sources: str = Field(min_length=1, max_length=16000)
    mode: Literal["auto", "keyword", "profile", "page", "group", "post"] = "auto"
    max_posts: int = Field(default=20, ge=1, le=500)
    max_comments: int = Field(default=10, ge=0, le=5000)
    all_comments: bool = False
    ocr: bool = False
    recent_first: bool = False
    video_text: bool = False
    video_frame_ocr: bool = False
    crawler: Literal["dom", "browser_use"] = "dom"
    browser_use_model: str | None = Field(default=None, min_length=1, max_length=150)
    browser_use_profile_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,64}$')
    browser_use_max_steps: int = Field(default=20, ge=5, le=200)
    analysis_mode: Literal["ai", "none"] = "ai"
    ai_model: str | None = Field(default=None, min_length=1, max_length=150)
    ai_profile_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,64}$')

    @field_validator("ai_model", "browser_use_model")
    @classmethod
    def validate_ai_model(cls, value):
        from fb_scraper.analysis.ai.endpoints import model_id
        return model_id("freellmapi", value) if value is not None else None


def build_plan(request):
    plan, seen = [], set()
    lines = [line.strip() for line in request.sources.splitlines() if line.strip()]
    if len(lines) > 50:
        raise ValueError("Mỗi lượt nhận tối đa 50 nguồn. Hãy chia thành nhiều lượt.")
    for line in lines:
        mode = request.mode
        candidate = line
        if line.lower().startswith(tuple(host + "/" for host in FACEBOOK_HOSTS)):
            candidate = "https://" + line
        parsed = urlparse(candidate)
        is_url = parsed.scheme in {"http", "https"} or "://" in candidate
        if mode == "auto":
            mode = "keyword"
            if is_url:
                if parsed.hostname not in FACEBOOK_HOSTS:
                    raise ValueError(f"URL phải thuộc Facebook: {line}")
                mode = 'post' if canonical_post_url(candidate) else "group" if parsed.path.startswith("/groups/") else "profile"
        kind = "profile" if mode == "page" else mode
        value = line
        if kind=='post':
            value=canonical_post_url(candidate)
            if not value:raise ValueError('Hãy nhập URL bài viết/video Facebook cụ thể.')
            if request.crawler!='dom':raise ValueError('Bài viết cụ thể hiện dùng công cụ Playwright · DOM.')
        elif kind != "keyword":
            value = canonical_entity_url(candidate, kind)
            if not value:
                raise ValueError(f"URL {mode} không hợp lệ: {line}")
        elif is_url:
            raise ValueError("Đang chọn Từ khóa nhưng đầu vào là URL. Hãy chọn Tự nhận diện hoặc loại URL.")
        key = (kind, value)
        if key not in seen:
            seen.add(key)
            plan.append({"kind": kind, "mode": mode, "value": value})
    if not plan:
        raise ValueError("Hãy nhập ít nhất một từ khóa hoặc URL Facebook.")
    if request.mode=='post' and len(plan)!=1:raise ValueError('Chế độ Một bài viết chỉ nhận một URL mỗi lượt.')
    return plan
