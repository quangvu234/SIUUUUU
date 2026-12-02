"""Worker thử nghiệm với thư viện native thật và stdin mở; không truy cập Facebook."""
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fb_scraper.browser import connection
from fb_scraper.common import ocr
from fb_scraper.posts import pipeline
from fb_scraper.storage import database as storage
from fb_scraper.web import worker


def load_native_runtime(**_kwargs):
    import numpy
    import scipy.linalg
    return SimpleNamespace()


@asynccontextmanager
async def browser():
    yield SimpleNamespace(new_page=AsyncMock(return_value=SimpleNamespace(close=AsyncMock())))


async def collect(_page, _context, db, *_args):
    storage.save_post(db, {"post_id": "probe", "text": "Committed after OCR initialization"})
    return {"saved": 1, "seen": 1}


with tempfile.TemporaryDirectory() as temporary:
    folder = Path(temporary)
    with patch.multiple(storage, DATA=folder, IMG_DIR=folder / "images", DB_PATH=folder / "posts.db",
                        JSONL_PATH=folder / "posts.jsonl"), \
         patch.object(connection, "browser_context", browser), \
         patch.object(ocr, "OCREngine", load_native_runtime), \
         patch.object(pipeline, "collect_source_posts", collect), \
         patch.object(worker, "setup_logging"):
        result = worker.main()
        print(f"OCR_PIPE_DONE:{result}", flush=True)
        raise SystemExit(result)
