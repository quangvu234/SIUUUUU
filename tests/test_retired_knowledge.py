"""Retired KB cannot be reopened through routes, CLI or old settings."""
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import config
from fb_scraper.analysis.foundation_cli import parser
from fb_scraper.storage import database as storage
from fb_scraper.web.api import analysis
from tests.persistence_fixtures import PersistenceFixture


class RetiredKnowledgeTests(PersistenceFixture,unittest.TestCase):
    def test_old_api_routes_return_404_without_opening_a_writable_database(self):
        with patch.object(analysis,'writable',side_effect=AssertionError('No database mutation')):
            for path in ('/api/analysis/kb','/api/analysis/kb/search','/api/analysis/kb/import','/api/analysis/kb/review'):
                self.assertEqual(analysis.handle_get(path,{})[1],404)
                self.assertEqual(analysis.handle_post(path,{},None)[1],404)
        self.assertFalse(storage.DB_PATH.exists())

    def test_old_saved_or_submitted_flags_are_forced_off(self):
        self.data.mkdir(parents=True)
        config._write({'rag_enabled':True,'require_kb':True})
        self.assertFalse(config.load()['rag_enabled']);self.assertFalse(config.load()['require_kb'])
        current=config.save({'rag_enabled':True,'require_kb':True})
        self.assertFalse(current['rag_enabled']);self.assertFalse(current['require_kb'])

    def test_knowledge_commands_are_no_longer_exposed(self):
        commands=parser()._subparsers._group_actions[0].choices
        self.assertFalse({'kb-import','kb-review','kb-list','kb-search'}&set(commands))
