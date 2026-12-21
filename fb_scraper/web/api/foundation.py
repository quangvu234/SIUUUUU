"""API truy vết và dấu vân tay; dùng Host/Origin/token chung của server."""
import re
from fb_scraper.analysis import fingerprints
from fb_scraper.storage.provenance import observations


def get(db, path, params):
    match = re.fullmatch(r'/api/analysis/raw/(\d+)', path)
    if match:
        return {'items': observations(db, int(match[1]))}
    if path == '/api/analysis/fingerprints':
        return fingerprints.matches(db, post_id=int(params['post_id'][0]) if params.get('post_id') else None,
                                    media_id=int(params['media_id'][0]) if params.get('media_id') else None)
    return None
