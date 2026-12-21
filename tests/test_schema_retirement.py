"""Retirement archives populated old features and preserves every retained row atomically."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

from fb_scraper.storage import database as storage
from fb_scraper.storage.migration_v15 import RETIRED_TABLES, retire_tables
from fb_scraper.storage.schema import SCHEMA_VERSION, TABLES, create_tables
from fb_scraper.web.api import ai
from tests.persistence_fixtures import PersistenceFixture


class SchemaRetirementTests(PersistenceFixture, unittest.TestCase):
    def tables(self, db):
        return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}

    def retained(self, db):
        return {name:db.execute('SELECT * FROM "'+name+'"').fetchall() for name in sorted(TABLES)}

    def legacy(self, version=14):
        db=storage.init_db();self.addCleanup(db.close)
        post=storage.save_post(db,{'post_id':'retirement','text':'Thông báo hoạt động cộng đồng.',
                                 'top_comments':[{'comment_id':'comment-1','text':'Cảm ơn thông tin.'}]})
        with db:
            create_tables(db)
            assessment=db.execute("""INSERT INTO groq_assessments(post_id,data_version,created_at,requested_model,model,
                prompt_version,prompt_hash,input_hash,cache_key,config_snapshot,input_snapshot,result,usage)
                SELECT id,data_version,'2026-12-21','test','test','test-v1','hash','input','cache',
                '{}','{}','{"claims":[]}','{}' FROM posts WHERE id=?""",(post,)).lastrowid
            db.execute("INSERT INTO ai_reviews(assessment_id,verdict,reviewer,note,reviewed_at) VALUES(?,'correct','Reviewer','kept','2026-12-21')",(assessment,))
            db.execute("INSERT INTO risk_assessments(post_id,category,risk_score,risk_level,ruleset_hash,assessed_at) VALUES(?,'OTHER',80,'HIGH','old','2026-12-20')",(post,))
            db.execute("INSERT INTO labels(post_id,label,labeled_at) VALUES(?,'uncertain','2026-12-20')",(post,))
            db.execute("INSERT INTO claim_verifications(assessment_id,claim_index,conclusion,reviewer,note,sources,reviewed_at) VALUES(?,0,'unresolved','Reviewer','old','[]','2026-12-20')",(assessment,))
            document=db.execute("INSERT INTO kb_documents(document_key,created_at) VALUES('test','2026-12-20')").lastrowid
            doc_version=db.execute("INSERT INTO kb_versions(document_id,revision,title,source_url,content,content_sha256,created_at) VALUES(?,1,'Archived','https://example.org','Archived text','digest','2026-12-20')",(document,)).lastrowid
            chunk=db.execute("INSERT INTO kb_chunks(version_id,position,text,text_sha256) VALUES(?,0,'Archived text','digest')",(doc_version,)).lastrowid
            db.execute('INSERT INTO kb_search(rowid,text) VALUES(?,?)',(chunk,'Archived text'))
            db.execute(f'PRAGMA user_version={version}')
        return db

    def test_new_database_and_exports_contain_only_current_tables(self):
        db=storage.init_db();self.addCleanup(db.close)
        self.assertEqual(self.tables(db),set(TABLES));self.assertRetiredStorageAbsent(db)
        self.assertTrue(storage.export_jsonl(db))
        self.assertFalse(any((self.data/(name+'.jsonl')).exists() for name in RETIRED_TABLES))

    def test_v13_and_v14_upgrade_preserve_all_current_data_and_archive_retired_rows(self):
        db=self.legacy();before=self.retained(db)
        upgraded=storage.init_db();self.addCleanup(upgraded.close)
        self.assertEqual(upgraded.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
        self.assertEqual(self.retained(upgraded),before);self.assertRetiredStorageAbsent(upgraded)
        self.assertEqual(upgraded.execute('PRAGMA foreign_key_check').fetchall(),[])
        self.assertEqual(upgraded.execute('PRAGMA quick_check').fetchone()[0],'ok')
        backup,=self.data.glob(f'posts.before-v{SCHEMA_VERSION}-*.db')
        with closing(sqlite3.connect(backup)) as archived:
            self.assertEqual(archived.execute('PRAGMA user_version').fetchone()[0],14)
            for table in ('risk_assessments','labels','kb_versions','claim_verifications'):
                self.assertEqual(archived.execute('SELECT count(*) FROM '+table).fetchone()[0],1)
        # The v13 fast path must also avoid replaying comment/data-version backfills.
        with upgraded:upgraded.execute('PRAGMA user_version=13')
        reopened=storage.init_db();self.addCleanup(reopened.close)
        self.assertEqual(self.retained(reopened),before);self.assertRetiredStorageAbsent(reopened)
        again=storage.init_db();again.close()
        self.assertEqual(len(list(self.data.glob(f'posts.before-v{SCHEMA_VERSION}-*.db'))),2)

    def test_failed_retirement_rolls_back_drops_and_retains_backup(self):
        db=self.legacy();before=self.retained(db)
        def fail(connection):
            retire_tables(connection)
            raise RuntimeError('injected retirement failure')
        with patch('fb_scraper.storage.migration.retire_tables',side_effect=fail),self.assertRaisesRegex(RuntimeError,'injected'):
            storage.init_db()
        self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],14)
        self.assertEqual(self.retained(db),before)
        self.assertEqual(db.execute('SELECT count(*) FROM kb_versions').fetchone()[0],1)
        self.assertEqual(db.execute('SELECT count(*) FROM claim_verifications').fetchone()[0],1)
        self.assertTrue(list(self.data.glob(f'posts.before-v{SCHEMA_VERSION}-*.db')))

    def test_retired_verification_api_cannot_create_database_or_call_model(self):
        with patch.object(ai.service,'analyze',side_effect=AssertionError('No model calls')):
            self.assertEqual(ai.handle_post(ai.PREFIX+'verify',{})[1],404)
        self.assertFalse(storage.DB_PATH.exists())
