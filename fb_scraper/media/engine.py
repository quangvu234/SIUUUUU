"""Giải mã bằng PyAV/FFmpeg, phiên âm cục bộ và OCR khung hình lấy mẫu."""
import math
import os
import wave

from fb_scraper.common.paths import PROJECT_ROOT
from fb_scraper.media.store import MAX_DURATION


def av_module():
    try:
        import av
        return av
    except ImportError:
        raise RuntimeError('Chưa cài audio/video. Chạy python -m pip install -r requirements-media.txt.') from None


def open_media(path):
    # Không cho container/playlist tham chiếu HTTP, SMB hoặc tài nguyên bên ngoài.
    return av_module().open(str(path), options={
        'protocol_whitelist': 'file,pipe', 'enable_drefs': '0',
        'format_whitelist': 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,mp3,aac,ogg,flac,avi'})


def probe(path):
    with open_media(path) as container:
        duration = float(container.duration / av_module().time_base) if container.duration is not None else None
        audio, video = list(container.streams.audio), [s for s in container.streams.video
                                                      if not s.disposition & av_module().stream.Disposition.attached_pic]
        if not audio and not video:
            raise ValueError('Tệp không có luồng âm thanh hoặc video có thể đọc.')
        if duration is None:
            durations = [float(s.duration * s.time_base) for s in audio + video if s.duration is not None and s.time_base]
            duration = max(durations) if durations else None
        if duration is None or not math.isfinite(duration) or duration <= 0:
            raise ValueError('Không xác định được thời lượng tệp; hãy chuyển sang MP4 hoặc WAV.')
        if duration > MAX_DURATION:
            raise ValueError('Bản hiện tại xử lý tối đa 30 phút mỗi tệp.')
        if video and video[0].codec_context.width * video[0].codec_context.height > 3840 * 2160:
            raise ValueError('Video vượt giới hạn độ phân giải 4K.')
        return {'duration_ms': round(duration * 1000), 'has_audio': bool(audio), 'has_video': bool(video),
                'audio_tracks': len(audio), 'audio_track_selected': 0 if audio else None,
                'video_codec': video[0].codec_context.name if video else None,
                'audio_codec': audio[0].codec_context.name if audio else None,
                'origin_s': float((container.start_time or 0) / av_module().time_base)}


def extract_audio(path, output, metadata, progress):
    """WAV mono 16 kHz, giữ khoảng trống theo PTS để timestamp khớp tệp gốc."""
    av = av_module()
    count, rate = 0, 16000
    with open_media(path) as container, wave.open(str(output), 'wb') as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(rate)
        resampler = av.AudioResampler(format='s16', layout='mono', rate=rate)

        def write(frame):
            nonlocal count
            position = max(0, round((float(frame.pts * frame.time_base) - metadata['origin_s']) * rate)) if frame.pts is not None else count
            if position > MAX_DURATION * rate or count + frame.samples > MAX_DURATION * rate + rate:
                raise ValueError('Luồng âm thanh vượt giới hạn 30 phút.')
            gap = position - count
            while gap > 0:
                size = min(gap, rate)
                target.writeframesraw(b'\0\0' * size)
                count += size
                gap -= size
            values = frame.to_ndarray().reshape(-1)
            skip = min(len(values), max(0, count - position))
            target.writeframesraw(values[skip:].astype('<i2', copy=False).tobytes())
            count += len(values) - skip

        for index, frame in enumerate(container.decode(audio=0)):
            for converted in resampler.resample(frame):
                write(converted)
            if index % 100 == 0:
                progress('extracting_audio', min(.2, .2 * count / max(1, metadata['duration_ms'] * 16)))
        for converted in resampler.resample(None):
            write(converted)
    return round(count / rate * 1000)


def transcribe(path, config, duration_ms, progress):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError('Chưa cài nhận dạng lời nói. Chạy python -m pip install -r requirements-media.txt.') from None
    progress('loading_model', .2)
    cache = PROJECT_ROOT / 'data' / 'models' / 'whisper'
    # Chạy CPU mặc định để tương thích Windows không có CUDA/cuDNN.
    model = WhisperModel(config['model'], device='cpu', compute_type='int8',
                         cpu_threads=max(1, min(4, os.cpu_count() or 1)), download_root=str(cache))
    progress('transcribing', .25)
    # WAV đã được chuẩn hóa; truyền samples để tránh giải mã lần hai và khác biệt API PyAV.
    import numpy as np
    with wave.open(str(path), 'rb') as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
            raise ValueError('Đầu vào phiên âm phải là WAV mono PCM16 16 kHz.')
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2').astype(np.float32) / 32768
    segments, info = model.transcribe(samples, language=None if config['language'] == 'auto' else config['language'],
                                      vad_filter=True, beam_size=5, condition_on_previous_text=False)
    output = []
    for segment in segments:
        start = max(0, min(duration_ms, round(segment.start * 1000)))
        end = max(start, min(duration_ms, round(segment.end * 1000)))
        if segment.text.strip() and end > start:
            output.append({'kind': 'transcript', 'start_ms': start, 'end_ms': end, 'text': segment.text.strip(),
                           'metadata': {'avg_logprob': segment.avg_logprob, 'no_speech_prob': segment.no_speech_prob}})
        progress('transcribing', .25 + .5 * end / max(1, duration_ms))
    return output, {'language': info.language, 'language_probability': info.language_probability,
                    'engine': 'faster-whisper', 'model': config['model'], 'device': 'cpu', 'compute_type': 'int8'}


def scan_frames(path, folder, config, metadata, progress):
    from fb_scraper.common.ocr import OCREngine, OCR_VERSION
    engine = OCREngine()
    from fb_scraper.media.frame_sampling import extract
    from fb_scraper.storage.media_store import absolute_path
    frames, selection = extract(path, folder, config, metadata, progress)
    segments = []
    for index, frame in enumerate(frames):
        result = engine.read(absolute_path(frame['file_path']))
        if result.get('status') == 'error':
            raise RuntimeError('Không OCR được khung hình tại ' + str(frame['timestamp_ms']) + ' ms.')
        if result.get('text','').strip():
            segments.append({'kind':'frame_ocr','start_ms':frame['timestamp_ms'],'end_ms':frame['timestamp_ms'],
                             'text':result['text'].strip(),'metadata':{'frame_index':frame['frame_index'],
                             'frame_path':frame['file_path'],'ocr_version':OCR_VERSION,'regions':result.get('regions',[])}})
        progress('frame_ocr',.8+.15*(index+1)/max(1,len(frames)))
    return segments, {'frames':frames, **selection, 'ocr_version':OCR_VERSION}


def fingerprint_video(db, media_id, path, metadata, progress):
    from fb_scraper.analysis.fingerprints import phash_image, put
    duration = metadata['duration_ms'] / 1000
    count = min(60, max(1, math.ceil(duration / 2)))
    with open_media(path) as container:
        stream = next(s for s in container.streams.video
                      if not s.disposition & av_module().stream.Disposition.attached_pic)
        for index in range(count):
            target = index * duration / count
            container.seek(round((target + metadata['origin_s']) / float(stream.time_base)), stream=stream)
            for frame in container.decode(stream):
                if frame.time is None or frame.time - metadata['origin_s'] + .05 < target:
                    continue
                timestamp = max(0, round((frame.time - metadata['origin_s']) * 1000))
                put(db, 'video-frame-phash64-v1', phash_image(frame.to_image()), media_id=media_id,
                    locator=timestamp, metadata={'sampled': True, 'frame_index': index})
                break
            db.commit()
            progress('fingerprinting', .95 + .02 * (index + 1) / count)
