"""Định vị bằng chứng do backend cấp; không nhận tọa độ/timestamp do model đoán."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from fb_scraper.analysis.fingerprints import normalized


def coverage(db, post_id):
    rows=db.execute("""SELECT m.id,m.media_type,
        (SELECT r.id FROM media_processing_runs r WHERE r.media_id=m.id AND r.file_hash=m.file_hash
         AND r.status='completed' ORDER BY r.id DESC LIMIT 1)
        FROM media m WHERE m.post_id=? AND m.media_type IN ('video','audio') ORDER BY m.id""",(post_id,)).fetchall()
    if not rows:return None
    items=[]
    for identity,kind,run in rows:
        text=bool(run and db.execute("SELECT 1 FROM media_segments WHERE run_id=? AND length(trim(text))>0 LIMIT 1",(run,)).fetchone())
        items.append({'media_id':identity,'kind':kind,'run_id':run,'status':'ready' if text else 'no_text' if run else 'unprocessed'})
    ready=sum(item['status']=='ready' for item in items)
    return {'total':len(items),'with_text':ready,'without_text':len(items)-ready,'items':items}


class MediaEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    media_id: int = Field(ge=1)
    kind: Literal['image', 'audio', 'video_frame']
    file_hash: str | None = None
    run_id: int | None = Field(default=None, ge=1)
    segment_id: int | None = Field(default=None, ge=1)
    frame_index: int | None = Field(default=None, ge=0)
    frame_id: int | None = Field(default=None, ge=1)
    frame_phash: str | None = None
    t_sec: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    end_sec: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    coordinate_space: Literal['display_normalized'] = 'display_normalized'
    scope: Literal['image', 'ocr_regions', 'segment', 'sampled_frame']

    @model_validator(mode='after')
    def geometry(self):
        if self.bbox is not None:
            x1, y1, x2, y2 = self.bbox
            if not all(0 <= value <= 1 for value in self.bbox) or x2 <= x1 or y2 <= y1:
                raise ValueError('BBox phải là [x1,y1,x2,y2] chuẩn hóa trong ảnh hiển thị.')
        if self.end_sec is not None and (self.t_sec is None or self.end_sec < self.t_sec):
            raise ValueError('Khoảng thời gian không hợp lệ.')
        return self


def locate(segment, quote):
    location = segment.get('location')
    if not location:
        return None
    location = dict(location)
    regions = segment.get('regions', [])
    wanted = normalized(quote)
    boxes = [region['bbox'] for region in regions if region.get('bbox') and normalized(region.get('text', ''))
             and (normalized(region['text']) in wanted or wanted in normalized(region['text']))]
    if boxes:
        location['bbox'] = [min(box[0] for box in boxes), min(box[1] for box in boxes),
                            max(box[2] for box in boxes), max(box[3] for box in boxes)]
        location['scope'] = 'ocr_regions'
    return MediaEvidence.model_validate(location)
