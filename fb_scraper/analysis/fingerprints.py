"""Dấu vân tay để tìm nội dung tái dùng; không tự gộp/xóa các nguồn đăng khác nhau."""
import hashlib
import re
import unicodedata
import wave

from fb_scraper.storage.schema import json_text, now


def normalized(text):
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFC', text or '').casefold()))


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def simhash(text):
    words = normalized(text).split()
    if not words:
        return None
    scores = [0] * 64
    for word in words:
        value = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest(), 'big')
        for bit in range(64):
            scores[bit] += 1 if value >> bit & 1 else -1
    return f'{sum(1 << bit for bit, score in enumerate(scores) if score > 0):016x}'


def put(db, algorithm, value, *, post_id=None, media_id=None, locator='', metadata=None):
    if value is not None:
        db.execute('INSERT OR IGNORE INTO content_fingerprints(post_id,media_id,algorithm,value,locator,metadata,created_at) VALUES(?,?,?,?,?,?,?)',
                   (post_id, media_id, algorithm, value, str(locator), json_text(metadata or {}), now()))


def index_text(db, post_id, text):
    if not text or not text.strip():
        return
    put(db, 'content-sha256-v1', digest(text or ''), post_id=post_id)
    value = normalized(text)
    if value:
        put(db, 'normalized-sha256-v1', digest(value), post_id=post_id)
        put(db, 'simhash64-v1', simhash(value), post_id=post_id)


def phash_image(image):
    import numpy as np
    import cv2
    from PIL import Image, ImageOps
    gray = ImageOps.exif_transpose(image).convert('L').resize((32, 32), Image.Resampling.LANCZOS)
    values = cv2.dct(np.asarray(gray, dtype=np.float32))[:8, :8].flatten()
    threshold = np.median(values[1:])
    bits = values > threshold
    bits[0] = False
    return f'{sum(int(value) << index for index, value in enumerate(bits)):016x}'


def index_image(db, media_id, path, sha256=None):
    from PIL import Image
    from fb_scraper.storage.media_store import file_hash
    put(db, 'file-sha256-v1', sha256 or file_hash(path), media_id=media_id)
    try:
        with Image.open(path) as image:
            value = phash_image(image)
            metadata = {'width': image.width, 'height': image.height}
        put(db, 'phash64-dct-v1', value, media_id=media_id, metadata=metadata)
    except (OSError, ValueError):
        return False
    return True


def index_audio(db, media_id, path):
    """Chữ ký phổ 1 giây phục vụ tìm ứng viên; chưa thay thế Chromaprint."""
    import numpy as np
    with wave.open(str(path), 'rb') as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
            raise ValueError('Fingerprint audio cần WAV mono PCM16 16 kHz.')
        index = 0
        while raw := audio.readframes(16000):
            values = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768
            if len(values) >= 8000 and float(np.sqrt(np.mean(values ** 2))) > .0001:
                spectrum = np.abs(np.fft.rfft(values * np.hanning(len(values)), n=16384)) ** 2
                boundaries = np.geomspace(60, 7500, 65) * 16384 / 16000
                bands = np.array([np.log1p(spectrum[int(a):max(int(a)+1, int(b))].mean()) for a, b in zip(boundaries[:-1], boundaries[1:])])
                bits = bands > np.median(bands)
                fingerprint = f'{sum(int(value) << bit for bit, value in enumerate(bits)):016x}'
                put(db, 'audio-spectral64-v1', fingerprint, media_id=media_id, locator=index * 1000,
                    metadata={'duration_ms': round(len(values) / 16), 'candidate_only': True})
            index += 1


def matches(db, *, post_id=None, media_id=None, max_distance=6):
    if (post_id is None) == (media_id is None):
        raise ValueError('Chọn đúng một bài hoặc media.')
    if type(max_distance) is not int or not 0 <= max_distance <= 12:
        raise ValueError('Khoảng cách từ 0 đến 12 bit.')
    field, identity = ('post_id', post_id) if post_id is not None else ('media_id', media_id)
    originals = db.execute(f'SELECT algorithm,value,locator FROM content_fingerprints WHERE {field}=?', (identity,)).fetchall()
    output = []
    for algorithm, value, locator in originals:
        rows = db.execute(f'SELECT {field},value,locator FROM content_fingerprints WHERE algorithm=? AND {field} IS NOT NULL AND {field}!=? LIMIT 5001', (algorithm, identity)).fetchall()
        for other, compared, location in rows[:5000]:
            distance = (int(value, 16) ^ int(compared, 16)).bit_count() if '64' in algorithm else 0 if value == compared else 999
            if distance <= (max_distance if '64' in algorithm else 0):
                output.append({'owner_id': other, 'algorithm': algorithm, 'distance': distance,
                               'locator': locator, 'matched_locator': location})
                if len(output) >= 500:
                    return {'items': output, 'truncated': True, 'note': 'Ứng viên tương đồng, không chứng minh cùng nguồn hay phối hợp.'}
    return {'items': output, 'truncated': any(db.execute(f'SELECT count(*) FROM content_fingerprints WHERE algorithm=? AND {field} IS NOT NULL AND {field}!=?', (algorithm, identity)).fetchone()[0] > 5000 for algorithm, _, _ in originals),
            'note': 'Không tự gộp bài khác URL. Audio spectral64 là tín hiệu thử nghiệm, cần nghe lại.'}
