"""Backup SQLite nhất quán cùng các tệp được tham chiếu, có manifest SHA-256."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import absolute_path
from fb_scraper.storage.schema import now


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def create(destination):
    root=Path(destination).resolve()
    source_root=storage.DATA.resolve()
    if root.is_relative_to(source_root) or source_root.is_relative_to(root):
        raise ValueError('Backup phải nằm ngoài vùng DATA và không là thư mục cha của DATA.')
    root.mkdir(parents=True,exist_ok=False)
    target_db=root/storage.DB_PATH.name
    with closing(sqlite3.connect(storage.DB_PATH)) as source,closing(sqlite3.connect(target_db)) as target:
        source.backup(target)
    references={}
    raw_hashes={}
    with closing(sqlite3.connect(target_db)) as db:
        for path,expected in db.execute('SELECT file_path,file_hash FROM media WHERE file_path IS NOT NULL'):
            references[path]=expected
        for path,expected in db.execute('SELECT file_path,file_hash FROM media_blobs'):
            references[path]=expected
        for path,expected in db.execute('SELECT payload_path,payload_sha256 FROM raw_observations'):
            references[path]=None
            raw_hashes[path]=expected
        for (path,) in db.execute('SELECT file_path FROM media_frames'):
            references[path]=None
        for (raw,) in db.execute('SELECT result_metadata FROM media_processing_runs'):
            metadata=json.loads(raw)
            if metadata.get('audio_path'): references[metadata['audio_path']]=None
            for frame in metadata.get('frames',[]): references[frame['file_path']]=None
    manifest={'created_at':now(),'database':target_db.name,'database_sha256':digest(target_db),'files':[],
              'status':'complete','excluded':['API keys','browser profile','model caches']}
    for stored,expected in references.items():
        path=absolute_path(stored).resolve()
        entry={'source':stored,'expected_sha256':expected}
        if not path.is_relative_to(source_root):
            entry['status']='outside_data'
        elif not path.is_file():
            entry['status']='missing'
        else:
            relative=path.relative_to(source_root)
            target=root/'files'/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            before=digest(path)
            shutil.copy2(path,target)
            actual=digest(target)
            entry.update(path=('files'/relative).as_posix(),sha256=actual,
                         status='ok' if before==actual==digest(path) and (not expected or expected==actual) else 'changed_or_corrupt')
            if stored in raw_hashes:
                from fb_scraper.storage.provenance import read_blob
                try: read_blob(stored,raw_hashes[stored])
                except (ValueError,OSError): entry['status']='corrupt_raw'
        if entry['status']!='ok': manifest['status']='incomplete'
        manifest['files'].append(entry)
    (root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'destination':str(root),'status':manifest['status'],'files':len(manifest['files']),
            'errors':sum(row['status']!='ok' for row in manifest['files'])}
