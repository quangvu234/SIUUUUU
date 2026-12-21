"""Đọc dữ liệu và kết quả AI; phân tích AI được thực hiện trên giao diện /analysis/ai."""
import argparse
import json
from fb_scraper.analysis import importer, store
from fb_scraper.storage import database as storage
from fb_scraper.storage import entity_store
from fb_scraper.analysis.ai import service

def build_parser():
    parser = argparse.ArgumentParser(prog='main.py analyze', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    item = commands.add_parser('list', help='liệt kê bài đã có kết quả AI')
    item.add_argument('--limit', type=int, default=20)
    item = commands.add_parser('show', help='xem kết quả AI mới nhất')
    item.add_argument('post', type=int)
    item = commands.add_parser('history', help='xem lịch sử AI')
    item.add_argument('post', type=int)
    commands.add_parser('report', help='thống kê AI và dữ liệu đã thu thập')
    item = commands.add_parser('similar', help='nhóm văn bản tương đồng, không suy luận về người đăng')
    item.add_argument('--limit', type=int, default=200)
    item.add_argument('--threshold', type=float, default=0.8)
    item = commands.add_parser('keywords', help='quản lý từ khóa tìm kiếm, không phải luật đánh giá')
    item.add_argument('--add')
    item.add_argument('--category', choices=sorted(store.CATEGORIES), default='OTHER')
    item.add_argument('--remove')
    item.add_argument('--enable', action='append')
    item.add_argument('--disable', action='append')
    item = commands.add_parser('import')
    item.add_argument('file')
    item.add_argument('--format')
    item.add_argument('--table')
    item.add_argument('--dataset')
    item = commands.add_parser('entities')
    item.add_argument('--type')
    item.add_argument('--value')
    return parser

def dispatch(db, args):
    if args.command == 'similar':
        from fb_scraper.analysis.similarity import compare
        return compare(db, args.limit, args.threshold)
    if args.command == 'keywords':
        store.ensure_defaults(db)
        if args.add:
            store.add_keyword(db, args.add, args.category)
        if args.remove:
            store.remove_keyword(db, args.remove)
        for value in args.enable or []:
            store.set_keyword_enabled(db, int(value), True)
        for value in args.disable or []:
            store.set_keyword_enabled(db, int(value), False)
        return store.list_keywords(db)
    if args.command == 'import':
        return importer.import_file(db, args.file, file_format=args.format, table=args.table, dataset=args.dataset)
    if args.command == 'entities':
        return entity_store.list_entities(db, args.type, args.value)
    if args.command == 'history':
        return service.history(args.post)
    if args.command == 'show':
        items = service.history(args.post)['items']
        return items[0] if items else {'message': 'Bài chưa có kết quả AI.'}
    if args.command == 'list':
        identities = [row[0] for row in db.execute('SELECT DISTINCT post_id FROM groq_assessments ORDER BY post_id DESC LIMIT ?', (max(1, min(args.limit, 1000)),))]
        return [service.history(identity)['items'][0] for identity in identities]
    from fb_scraper.web.dashboard.service import dashboard
    return dashboard({'period': ['all']})

def run_cli(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    db = storage.init_db()
    try:
        print(json.dumps(dispatch(db, args), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f'LỖI: {error}\n')
    finally:
        db.close()
