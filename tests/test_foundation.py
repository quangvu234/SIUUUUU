"""Raw, dấu vân tay, bằng chứng media và đánh giá nhãn do người duyệt tạo."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from fb_scraper.analysis import evaluation, fingerprints
from fb_scraper.analysis.ai import config, contracts, inputs, service, client
from fb_scraper.storage import database as storage
from fb_scraper.storage.provenance import observations
from tests.persistence_fixtures import PersistenceFixture


class FoundationTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.text = 'Một nghiên cứu có 200 người tham gia.'
        self.identity = storage.save_post(self.db, {'post_id': 'p1', 'text': self.text,
                                                   '_raw_observation': {'text': self.text, 'labels': ['Public'], 'original': True}})


    def test_raw_is_immutable_and_survives_projection_deletion(self):
        initial = observations(self.db, self.identity)[0]
        self.assertTrue(initial['integrity_ok'])
        self.assertEqual(initial['kind'], 'dom_record')
        self.assertTrue(initial['payload']['original'])
        storage.save_post(self.db, {'post_id': 'p1', 'text': 'Một phiên bản khác dài hơn với 300 người tham gia nghiên cứu.'})
        self.assertEqual(observations(self.db, self.identity)[0], initial)
        for statement in ('UPDATE raw_observations SET payload_path=\'edited\'', 'DELETE FROM raw_observations'):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(statement)
            self.db.rollback()
        with self.db:
            self.db.execute('DELETE FROM post_versions WHERE post_id=?', (self.identity,))
            self.db.execute('DELETE FROM posts WHERE id=?', (self.identity,))
        self.assertEqual(observations(self.db, self.identity)[0]['post_key'], 'p1')

    def test_fingerprints_find_text_and_image_reuse_without_merging_sources(self):
        other = storage.save_post(self.db, {'post_id': 'p2', 'text': self.text.upper()})
        found = fingerprints.matches(self.db, post_id=self.identity)
        self.assertTrue(any(item['owner_id'] == other and item['algorithm'] == 'normalized-sha256-v1' for item in found['items']))
        self.assertEqual(self.db.execute('SELECT count(*) FROM posts').fetchone()[0], 2)
        from PIL import Image, ImageDraw
        first = Image.new('RGB', (200, 100), 'white'); ImageDraw.Draw(first).rectangle((20, 20, 90, 70), fill='black')
        second = first.resize((400, 200))
        self.assertLessEqual((int(fingerprints.phash_image(first), 16) ^ int(fingerprints.phash_image(second), 16)).bit_count(), 4)

    def test_archived_image_bytes_survive_latest_media_update(self):
        from PIL import Image
        from fb_scraper.web import data
        path = storage.IMG_DIR / 'test.png'
        Image.new('RGB', (30, 30), 'red').save(path)
        original = path.read_bytes()
        storage.save_post(self.db, {'post_id': 'p1', 'media': [{'media_type': 'image', 'file_path': str(path)}]})
        identity, digest = self.db.execute('SELECT id,file_hash FROM media').fetchone()
        Image.new('RGB', (30, 30), 'blue').save(path)
        storage.save_post(self.db, {'post_id': 'p1', 'media': [{'media_type': 'image', 'file_path': str(path)}]})
        self.assertEqual(data.media_file(identity, digest)[0], original)
        self.assertNotEqual(data.media_file(identity)[0], original)


    def test_retired_rag_flags_cannot_retrieve_archived_documents_or_block_analysis(self):
        settings = {**config.DEFAULTS, 'max_input_chars': 2000, 'redact_contacts': False,
                    'rag_enabled':True,'require_kb':True}
        self.assertRetiredStorageAbsent(self.db)
        prepared = inputs.prepare({'post_id': self.identity}, settings)
        self.assertNotIn('kb_snapshot',prepared)
        self.assertFalse(any(row['source_id'].startswith('kb:') for row in prepared['segments']))
        self.assertLessEqual(sum(len(item['text']) for item in prepared['segments']), 2000)
        self.assertEqual(prepared['characters'], sum(len(item['text']) for item in prepared['segments']))

    def test_provider_prompt_archive_and_cache_work_without_retired_tables(self):
        settings = {**config.DEFAULTS, 'api_key': 'test-key-only'}
        result = {'intent': 'news', 'suggested_label': 'needs_verification', 'topics': ['science'],
                  'claims': [{'statement': self.text, 'source_id': 'post', 'quote': self.text}],
                  'reason': 'Cần đối chiếu.', 'evidence': [{'source_id': 'post', 'quote': self.text}], 'missing_information': []}
        response = {'model': 'served-model', 'result': result, 'usage': {}, 'routing': {'served_provider': 'test-provider'}}
        with patch.object(config, 'load', return_value=settings), patch.object(client, 'analyze', return_value=response) as upstream:
            first = service.analyze({'post_id': self.identity})
            cached = service.analyze({'post_id': self.identity})
            self.assertTrue(cached['cached'])
            self.assertEqual(first['provider'], 'freellmapi')
            self.assertEqual(first['served_provider'], 'test-provider')
            self.assertEqual(first['prompt_text'], contracts.SYSTEM_PROMPT)
            second = service.analyze({'post_id': self.identity})
            self.assertTrue(second['cached'])
            self.assertEqual(second['id'],first['id'])
            self.assertGreater(self.db.execute('SELECT count(*) FROM analysis_raw_refs WHERE assessment_id=?',(second['id'],)).fetchone()[0],0)
            self.assertEqual(upstream.call_count, 1)
            self.assertEqual(first['input_snapshot'], second['input_snapshot'])

    def test_automatic_gate_does_not_call_model_or_assign_truth_label(self):
        identity = storage.save_post(self.db, {'post_id': 'short', 'text': 'Xin chào'})
        with patch.object(config, 'load', return_value={**config.DEFAULTS, 'api_key': 'test'}), patch.object(client, 'analyze') as upstream:
            result = service.analyze({'post_id': identity, 'automatic': True})
        upstream.assert_not_called()
        self.assertTrue(result['skipped'])
        self.assertNotIn('result', result)
        self.assertEqual(self.db.execute('SELECT decision FROM analysis_gate_events WHERE post_id=?', (identity,)).fetchone()[0], 'skip')


class MediaContractTests(unittest.TestCase):
    def response(self, source, quote):
        return json.dumps({'intent': 'news', 'suggested_label': 'needs_verification', 'topics': ['science'],
                           'claims': [{'statement': quote, 'source_id': source, 'quote': quote}], 'reason': 'Cần đối chiếu.',
                           'evidence': [{'source_id': source, 'quote': quote}], 'missing_information': []})

    def test_image_bbox_and_video_time_are_resolved_from_source_catalog(self):
        quote = 'Nghiên cứu có 200 người.'
        segment = {'source_id': 'ocr:12', 'text': quote,
                   'location': {'kind': 'image', 'media_id': 12, 'scope': 'image'},
                   'regions': [{'text': quote, 'bbox': [.1, .2, .8, .4]}]}
        result = contracts.validate(self.response('ocr:12', quote), [segment])
        self.assertEqual(result['claims'][0]['media']['bbox'], [.1, .2, .8, .4])
        segment = {'source_id': 'transcript:3', 'text': quote, 'location': {
            'kind': 'audio', 'media_id': 12, 'run_id': 2, 'segment_id': 3, 't_sec': 42., 'end_sec': 48., 'scope': 'segment'}}
        result = contracts.validate(self.response('transcript:3', quote), [segment])
        self.assertEqual(result['claims'][0]['media']['t_sec'], 42.)
        bad = json.loads(self.response('transcript:3', quote)); bad['claims'][0]['media'] = {'t_sec': 999}
        with self.assertRaises(contracts.ResponseValidationError):
            contracts.validate(json.dumps(bad), [segment])

    def test_reference_documents_cannot_become_claims_under_review(self):
        with self.assertRaises(contracts.ResponseValidationError):
            contracts.validate(self.response('kb:2', 'Nội dung tài liệu.'), [{'source_id': 'kb:2', 'text': 'Nội dung tài liệu.'}])


class EvaluationTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        storage.save_post(self.db, {'post_id': 'sample', 'text': 'Một nghiên cứu có 200 người tham gia.'})

    def test_sampling_keeps_labels_empty_and_scoring_requires_adjudication(self):
        target = self.data / 'gold.jsonl'
        manifest = evaluation.sample(self.db, 200, target)
        self.assertEqual((manifest['sampled'], manifest['shortfall']), (1, 199))
        row = json.loads(target.read_text(encoding='utf-8'))
        self.assertIsNone(row['label'])
        predictions = self.data / 'predictions.jsonl'; predictions.write_text('', encoding='utf-8')
        with self.assertRaises(ValueError):
            evaluation.score(target, predictions)
        row.update(label='needs_verification', reviewers=['A', 'B'], adjudicated=True)
        target.write_text(json.dumps(row), encoding='utf-8')
        prediction = {'sample_id': row['sample_id'], 'input_sha256': row['input_sha256'], 'label': 'needs_verification',
                      'provider': 'test', 'model': 'test', 'prompt_version': 'test-v1'}
        predictions.write_text(json.dumps(prediction), encoding='utf-8')
        score = evaluation.score(target, predictions)
        self.assertEqual(score['per_class']['needs_verification']['precision'], 1.)
        self.assertEqual(score['per_class']['needs_verification']['recall'], 1.)
        self.assertFalse(score['target_met'])
        row['input_snapshot']['segments'][0]['text'] = 'edited'
        target.write_text(json.dumps(row), encoding='utf-8')
        with self.assertRaises(ValueError):
            evaluation.score(target, predictions)
