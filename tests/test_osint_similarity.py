import unittest
from fb_scraper.analysis.similarity import compare
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture


class SimilarityTests(PersistenceFixture, unittest.TestCase):
    def test_duplicates_limits_and_read_only(self):
        db = storage.init_db()
        self.addCleanup(db.close)
        text = 'Thông báo công khai về việc sửa chữa tuyến đường vào ngày mười tháng hai.'
        for key, content in enumerate((text, text.upper(), 'Thông tin hoàn toàn khác về bảo vệ cây xanh đô thị.', '', 'hi')):
            storage.save_post(db, {'post_id': str(key), 'text': content})
        before = db.total_changes
        report = compare(db)
        self.assertEqual(report['total'], 4)
        self.assertEqual(len(report['groups']), 1)
        self.assertEqual(report['groups'][0]['matches'][0]['similarity'], 1)
        self.assertNotIn('author', report['groups'][0]['items'][0])
        self.assertEqual(db.total_changes, before)
        self.assertTrue(compare(db, limit=2)['truncated'])
        for kwargs in ({'limit': 501}, {'limit': True}, {'threshold': float('nan')}, {'threshold': True}):
            with self.assertRaises(ValueError):
                compare(db, **kwargs)
