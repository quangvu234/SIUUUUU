"""Thiết lập database tạm và dữ liệu mẫu dùng chung cho kiểm thử lưu trữ."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from fb_scraper.common.models import Post
from fb_scraper.common.urls import make_post_id
from fb_scraper.storage import database as storage
from fb_scraper.storage.records import post_view


class PersistenceFixture:
    """Chỉ cung cấp dữ liệu/hàm hỗ trợ; các ca kiểm thử nằm trong test_*.py."""
    def assertRetiredStorageAbsent(self, db):
        from fb_scraper.storage.migration_v15 import RETIRED_TABLES
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        self.assertFalse(names.intersection(RETIRED_TABLES))
        self.assertFalse(any(name.startswith('kb_search_') for name in names))
        self.assertNotIn('current_risk_assessments', names)
        self.assertNotIn('current_labels', names)

    def setUp(self):
        # Existing regression fixtures deliberately exercise the historical v3 contract.
        # New-profile tests explicitly enable editorial, independently of this fixture.
        from fb_scraper.analysis.ai import config as ai_config
        legacy_profile = patch.dict(ai_config.DEFAULTS, {'editorial_enabled': False})
        legacy_profile.start()
        self.addCleanup(legacy_profile.stop)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.data = Path(self.temporary.name) / "project" / "data"
        for name, value in {
            "DATA": self.data, "IMG_DIR": self.data / "images",
            "DB_PATH": self.data / "posts.db", "JSONL_PATH": self.data / "posts.jsonl",
        }.items():
            override = patch.object(storage, name, value)
            override.start()
            self.addCleanup(override.stop)

    def persist(self, db, post, source):
        result = post.model_copy(update={
            "post_id": make_post_id(post.url, post.text, post.author), "source": source,
        })
        storage.save_post(db, result.model_dump(exclude_unset=True))
        storage.export_jsonl(db)
        return result

    def rows(self):
        return [post_view(json.loads(line)) for line in storage.JSONL_PATH.read_text(encoding="utf-8").splitlines()]

    def post(self, number=1):
        return Post(
            url=f"https://www.facebook.com/example/posts/{number}",
            author="Tác giả", text="Nội dung bài viết dùng để kiểm tra lưu dữ liệu.",
        )

