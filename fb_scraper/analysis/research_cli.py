"""Lệnh truy vết dự đoán, nhãn và thực thể; không thay đổi thuật toán chấm điểm."""
import csv
import json
from pathlib import Path

from fb_scraper.storage import crawl_store, entity_store, label_store


def add_parsers(sub):
    item = sub.add_parser("history", help="lịch sử dự đoán và nhãn của bài")
    item.add_argument("post")
    item = sub.add_parser("label", help="gán nhãn độc lập và cố định train/val/test")
    item.add_argument("post")
    item.add_argument("--label", choices=("scam", "legit", "uncertain"), required=True)
    item.add_argument("--labeler", default="local")
    item.add_argument("--guideline-ver", default="1")
    item.add_argument("--split", choices=("train", "val", "test"))
    item.add_argument("--note")
    item = sub.add_parser("labels", help="liệt kê hoặc xuất nhãn hiện hành")
    item.add_argument("--split", choices=("train", "val", "test"))
    item.add_argument("--export", dest="export_file")
    item = sub.add_parser("entities", help="tìm thực thể đã chuẩn hóa")
    item.add_argument("--type", choices=("phone", "url", "domain", "bank_account", "zalo", "telegram"))
    item.add_argument("--value")


def dispatch(db, args, resolve):
    if args.command == "history":
        identity = resolve(db, args.post)
        result = {"assessments": crawl_store.assessment_history(db, identity), "labels": label_store.history(db, identity)}
    elif args.command == "label":
        identity = resolve(db, args.post)
        result = {"id": label_store.set_label(db, identity, args.label, labeler=args.labeler,
                   guideline_ver=args.guideline_ver, data_split=args.split, note=args.note)}
    elif args.command == "labels":
        result = label_store.list_labels(db, split=args.split)
        if args.export_file:
            with Path(args.export_file).open("w", encoding="utf-8-sig", newline="") as output:
                fields = ("id", "post_id", "post_version_id", "label", "labeler", "guideline_ver", "data_split", "origin", "note", "labeled_at")
                writer = csv.DictWriter(output, fieldnames=fields)
                writer.writeheader()
                writer.writerows(result)
    elif args.command == "entities":
        result = entity_store.list_entities(db, args.type, args.value)
    else:
        return False
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return True
