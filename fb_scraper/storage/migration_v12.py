"""Thêm provenance rõ ràng; không suy đoán provider lịch sử bị thiếu."""
from fb_scraper.storage.schema import columns


def extend_assessments(db):
    existing = columns(db, 'groq_assessments')
    for name in ('provider', 'served_provider', 'prompt_text'):
        if name not in existing:
            db.execute(f'ALTER TABLE groq_assessments ADD COLUMN {name} TEXT')
    db.execute("UPDATE groq_assessments SET provider=json_extract(config_snapshot,'$.provider') "
               "WHERE provider IS NULL AND json_valid(config_snapshot)")
    db.execute("UPDATE groq_assessments SET served_provider=json_extract(config_snapshot,'$.routing.served_provider') "
               "WHERE served_provider IS NULL AND json_valid(config_snapshot)")
