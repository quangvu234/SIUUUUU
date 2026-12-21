"""Chọn khung trong các cửa sổ thời gian theo đổi cảnh, biên chữ và pHash."""
import math
from fb_scraper.analysis.fingerprints import phash_image
from fb_scraper.storage.media_store import stored_path


def extract(path, folder, config, metadata, progress):
    import cv2
    import numpy as np
    from fb_scraper.media.engine import open_media, av_module
    duration = metadata['duration_ms'] / 1000
    count = min(config['max_frames'], max(1, math.ceil(duration / config['frame_interval_s'])))
    window = duration / count
    selected, previous, scanned = [], None, 0
    with open_media(path) as container:
        stream = next(s for s in container.streams.video if not s.disposition & av_module().stream.Disposition.attached_pic)
        for slot in range(count):
            best = None
            for offset in (0., 1/3, 2/3):
                target = (slot + offset) * window
                container.seek(round((target+metadata['origin_s']) / float(stream.time_base)), stream=stream)
                for frame in container.decode(stream):
                    if frame.time is None or frame.time-metadata['origin_s']+.001 < target:
                        continue
                    timestamp = max(0, round((frame.time-metadata['origin_s'])*1000))
                    if timestamp >= min(metadata['duration_ms'], round((slot+1)*window*1000)):
                        break
                    image = frame.to_image(); image.thumbnail((1920,1080))
                    small = np.asarray(image.resize((64,64)), dtype=np.float32)
                    gray = cv2.cvtColor(small.astype(np.uint8), cv2.COLOR_RGB2GRAY)
                    edges = float((cv2.Canny(gray,80,180)>0).mean())
                    change = float(np.abs(small-previous).mean()/255) if previous is not None else 1.
                    candidate = {'image':image,'timestamp_ms':timestamp,'small':small,
                                 'score':change+edges,'phash':phash_image(image), 'text_density_proxy':edges}
                    if best is None or candidate['score'] > best['score']:
                        best = candidate
                    scanned += 1
                    break
            if best is not None:
                color = best['small'].mean(axis=(0,1))
                duplicate = next((item for item in selected if
                    (int(item['phash'],16)^int(best['phash'],16)).bit_count()<=3 and
                    float(np.abs(np.asarray(item['mean_color'])-color).mean())<8), None)
                if duplicate is not None:
                    duplicate.setdefault('duplicate_timestamps_ms',[]).append(best['timestamp_ms'])
                else:
                    index = len(selected)
                    image_path = folder / f'frame-{index:04}.jpg'
                    best['image'].save(image_path, quality=90)
                    from PIL import Image
                    with Image.open(image_path) as saved_image:
                        stored_phash=phash_image(saved_image)
                    selected.append({'frame_index':index,'timestamp_ms':best['timestamp_ms'],
                                     'file_path':stored_path(image_path),'phash':stored_phash,
                                     'mean_color':[float(value) for value in color],
                                     'text_density_proxy':best['text_density_proxy']})
                previous = best['small']
            progress('selecting_frames', .75+.05*(slot+1)/count)
    return selected, {'frame_selection':'scene-edge-phash-v1','candidate_frames':scanned,
                      'frame_interval_s':window,'coverage_note':'Chọn mẫu theo cửa sổ; biên ảnh là proxy mật độ chữ, không phải bằng chứng đã xem mọi cảnh.'}
