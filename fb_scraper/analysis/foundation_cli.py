"""Provenance, fingerprint và đánh giá; adversarial-probe gọi model tối đa 10 ca."""
import argparse
import json
from pathlib import Path

from fb_scraper.analysis import evaluation, fingerprints
from fb_scraper.storage import database as storage
from fb_scraper.storage.media_store import absolute_path, file_hash
from fb_scraper.storage.provenance import observations


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest='command', required=True)
    commands.add_parser('status')
    raw = commands.add_parser('raw'); raw.add_argument('post_id', type=int)
    trace=commands.add_parser('trace'); trace.add_argument('assessment_id',type=int)
    matches = commands.add_parser('matches')
    owner = matches.add_mutually_exclusive_group(required=True)
    owner.add_argument('--post', type=int); owner.add_argument('--media', type=int)
    matches.add_argument('--distance', type=int, default=6)
    commands.add_parser('backfill')
    commands.add_parser('verify-media')
    sample = commands.add_parser('sample'); sample.add_argument('--count', type=int, default=200)
    sample.add_argument('--output', type=Path, required=True)
    sample = commands.add_parser('sample-media'); sample.add_argument('--count',type=int,default=20)
    sample.add_argument('--output',type=Path,required=True)
    score = commands.add_parser('score'); score.add_argument('--gold', required=True)
    score.add_argument('--predictions', required=True); score.add_argument('--task', choices=list(evaluation.TASKS), default='triage')
    baseline = commands.add_parser('baseline')
    baseline.add_argument('--dataset', required=True); baseline.add_argument('--output', required=True)
    baseline.add_argument('--predictions'); baseline.add_argument('--media-dataset')
    lexicon = commands.add_parser('queries'); lexicon.add_argument('--lexicon')
    routes = commands.add_parser('routes'); routes.add_argument('--configure',type=Path)
    commands.add_parser('model-metrics')
    probe=commands.add_parser('adversarial-probe'); probe.add_argument('--output',required=True)
    backup=commands.add_parser('backup'); backup.add_argument('--destination',required=True)
    triage=commands.add_parser('triage-sample');triage.add_argument('--count',type=int,default=400);triage.add_argument('--output',required=True)
    triage=commands.add_parser('triage-score');triage.add_argument('--dataset',required=True);triage.add_argument('--predictions');triage.add_argument('--split',choices=['dev','test'],default='test');triage.add_argument('--output',required=True)
    feedback=commands.add_parser('feedback-export');feedback.add_argument('--output',required=True)
    training=commands.add_parser('triage-training-export');training.add_argument('--dataset',action='append',required=True);training.add_argument('--output',required=True)
    assignment=commands.add_parser('triage-annotation-export');assignment.add_argument('--dataset',required=True);assignment.add_argument('--reviewer',required=True);assignment.add_argument('--output',required=True)
    merge=commands.add_parser('triage-annotation-merge');merge.add_argument('--dataset',required=True);merge.add_argument('--first',required=True);merge.add_argument('--second',required=True);merge.add_argument('--output',required=True)
    return root


def dispatch(db, args):
    if args.command=='triage-annotation-export':
        from fb_scraper.analysis.triage_annotation import export
        return export(args.dataset,args.reviewer,args.output)
    if args.command=='triage-annotation-merge':
        from fb_scraper.analysis.triage_annotation import merge
        return merge(args.dataset,args.first,args.second,args.output)
    if args.command=='triage-sample':
        from fb_scraper.analysis.triage_dataset import sample
        return sample(db,args.count,args.output)
    if args.command=='triage-score':
        from fb_scraper.analysis.triage_evaluation import report
        return report(args.dataset,args.output,args.predictions,args.split)
    if args.command=='feedback-export':
        from fb_scraper.analysis.triage_dataset import feedback
        return feedback(db,args.output)
    if args.command=='triage-training-export':
        from fb_scraper.analysis.triage_evaluation import training_export
        return training_export(args.dataset,args.output)
    if args.command=='adversarial-probe':
        from fb_scraper.analysis.security_probe import run
        from fb_scraper.analysis.ai.config import load
        return run(load(),args.output)
    if args.command=='trace':
        cursor=db.execute('SELECT id,post_id,provider,served_provider,requested_model,model,prompt_version,prompt_hash,prompt_text,lexicon_version,kb_snapshot,supersedes_id FROM groq_assessments WHERE id=?',(args.assessment_id,))
        row=cursor.fetchone()
        if row is None: raise ValueError('Không tìm thấy lần phân tích.')
        record=dict(zip([field[0] for field in cursor.description],row)); record['kb_snapshot']=json.loads(record['kb_snapshot'])
        cursor=db.execute('SELECT r.id,r.kind,r.collected_at,r.payload_path,r.payload_sha256 FROM raw_observations r JOIN analysis_raw_refs a ON a.observation_id=r.id WHERE a.assessment_id=? ORDER BY r.id',(args.assessment_id,))
        record['raw']=[dict(zip([field[0] for field in cursor.description],row)) for row in cursor]
        record['raw_coverage']='linked' if record['raw'] else 'unavailable_historical_or_adhoc'
        return record
    if args.command=='backup':
        from fb_scraper.storage.backup import create
        return create(args.destination)
    if args.command == 'queries':
        from fb_scraper.analysis.search_strategy import load,queries
        return queries(load(args.lexicon))
    if args.command == 'routes':
        from fb_scraper.analysis.ai import routing
        return routing.configure(json.loads(args.configure.read_text(encoding='utf-8'))) if args.configure else routing.public()
    if args.command == 'model-metrics':
        cursor = db.execute('SELECT day,route_id,status,count(*) AS calls,sum(total_tokens) AS known_tokens,sum(estimated_cost) AS estimated_cost FROM model_calls GROUP BY day,route_id,status')
        return {'items':[dict(zip([field[0] for field in cursor.description],row)) for row in cursor],
                'note':'Chi phí null nghĩa là chưa có bảng giá hoặc số liệu; không mặc định là miễn phí.'}
    if args.command == 'baseline':
        from fb_scraper.analysis.baseline import report
        return report(args.dataset, args.output, args.predictions, args.media_dataset)
    if args.command == 'status':
        return {'schema': db.execute('PRAGMA user_version').fetchone()[0],
                'posts': db.execute('SELECT count(*) FROM posts').fetchone()[0],
                'raw_observations': db.execute('SELECT count(*) FROM raw_observations').fetchone()[0],
                'fingerprints': db.execute('SELECT count(*) FROM content_fingerprints').fetchone()[0]}
    if args.command == 'raw':
        return {'items': observations(db, args.post_id)}
    if args.command == 'matches':
        return fingerprints.matches(db, post_id=args.post, media_id=args.media, max_distance=args.distance)
    if args.command == 'sample':
        return evaluation.sample(db, args.count, args.output)
    if args.command == 'sample-media':
        return evaluation.sample_media(db,args.count,args.output)
    if args.command == 'score':
        return evaluation.score(args.gold, args.predictions, task=args.task)
    if args.command == 'verify-media':
        items = []
        for identity, path, expected in db.execute('SELECT id,file_path,file_hash FROM media WHERE file_path IS NOT NULL'):
            actual = file_hash(path)
            items.append({'media_id': identity, 'status': 'missing' if actual is None else 'unknown_hash' if not expected else 'ok' if actual == expected else 'corrupt',
                          'expected_sha256': expected, 'actual_sha256': actual})
        for identity, path, expected in db.execute('SELECT media_id,file_path,file_hash FROM media_blobs'):
            actual = file_hash(path)
            items.append({'media_id': identity, 'archived': True, 'status': 'missing' if actual is None else 'ok' if actual == expected else 'corrupt',
                          'expected_sha256': expected, 'actual_sha256': actual})
        return {'items': items}
    if args.command == 'backfill':
        posts = media = 0
        # Không tạo giả raw DOM từ projection của dữ liệu lịch sử.
        with db:
            for identity, text in db.execute('SELECT id,content FROM posts').fetchall():
                fingerprints.index_text(db, identity, text or '')
                posts += 1
            for identity,text in db.execute('SELECT id,content FROM comments').fetchall():
                if text and text.strip():
                    from fb_scraper.storage.schema import now
                    values=[('content-sha256-v1',fingerprints.digest(text))]
                    normalized=fingerprints.normalized(text)
                    if normalized:
                        values.extend([('normalized-sha256-v1',fingerprints.digest(normalized)),('simhash64-v1',fingerprints.simhash(normalized))])
                    for algorithm,value in values:
                        db.execute('INSERT OR IGNORE INTO comment_fingerprints VALUES(?,?,?,?)',(identity,algorithm,value,now()))
            for identity, kind, path, expected in db.execute('SELECT id,media_type,file_path,file_hash FROM media WHERE file_path IS NOT NULL').fetchall():
                actual = file_hash(path)
                if not actual or (expected and actual != expected):
                    continue
                if kind in {'image', 'gif'}:
                    from fb_scraper.storage.provenance import preserve_image
                    preserve_image(db, identity, absolute_path(path), actual)
                    fingerprints.index_image(db, identity, absolute_path(path), actual)
                else:
                    fingerprints.put(db, 'file-sha256-v1', actual, media_id=identity)
                media += 1
        return {'posts_indexed': posts, 'media_indexed': media, 'historical_raw_reconstructed': False}
    raise ValueError('Lệnh không được hỗ trợ.')


def run_cli(argv=None):
    root = parser()
    args = root.parse_args(argv)
    db = storage.init_db()
    try:
        print(json.dumps(dispatch(db, args), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        root.exit(1, str(error) + '\n')
    finally:
        db.close()
