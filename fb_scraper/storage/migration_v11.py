"""Mở rộng loại media, giữ ID, dữ liệu, index và trigger của phiên bản cũ."""


def allow_audio(db):
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='media'").fetchone()
    if not row or "'audio'" in row[0]:
        return
    objects = db.execute("SELECT sql FROM sqlite_master WHERE tbl_name='media' "
                         "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
    definition = row[0].replace("'gif'", "'gif', 'audio'")
    if definition == row[0]:
        raise RuntimeError("Không nhận diện được ràng buộc loại media; giữ database để kiểm tra.")
    # Dùng tên bảng mới, không rename bảng gốc để tránh SQLite sửa tham chiếu FK.
    opening = definition.index("(")
    db.execute("CREATE TABLE media_v11 " + definition[opening:])
    columns = [item[1] for item in db.execute("PRAGMA table_info(media)")]
    fields = ",".join('"' + name + '"' for name in columns)
    has_sequence = db.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone()
    sequence = db.execute("SELECT seq FROM sqlite_sequence WHERE name='media'").fetchone() if has_sequence else None
    db.execute(f"INSERT INTO media_v11({fields}) SELECT {fields} FROM media")
    db.execute("DROP TABLE media")
    db.execute("ALTER TABLE media_v11 RENAME TO media")
    if sequence:
        db.execute("UPDATE sqlite_sequence SET seq=max(seq,?) WHERE name='media'", sequence)
    for (sql,) in objects:
        db.execute(sql)
