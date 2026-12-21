"""Hiệu chỉnh có giới hạn và chuẩn hóa tại máy; không gọi API thật."""
import json
import unittest
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, repair, service
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT
from tests.test_ai_validation import envelope, result


def completion(intent="news", **overrides):
    return result("unused", intent=intent, evidence=[{"source_id": "post", "quote_id": "e1"}], **overrides)


def response(value, tokens=10, model="test-model"):
    return envelope(json.dumps(value), usage={"total_tokens": tokens}, model=model)


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.settings = {**config.DEFAULTS, "provider": "freellmapi", "model": "auto:scam-deep", 'audit_calls':False,'editorial_enabled':False}
        self.segments = [{"source_id": "post", "text": TEXT}]

    def test_local_format_normalization_needs_only_one_request_and_preserves_text(self):
        value = completion(intent=" NEWS ")
        value["suggested_label"] = "NEEDS_VERIFICATION"
        value["evidence"] = [{"source_id": " POST ", "quote_id": " E1 "}]
        raw = envelope("```JSON\n" + json.dumps(value) + "\n```", usage={"total_tokens": 15})
        with patch.object(client, "request", return_value=raw) as send:
            checked = client.analyze(self.settings, self.segments)
        send.assert_called_once()
        self.assertEqual(checked["result"]["intent"], "news")
        self.assertEqual(checked["result"]["evidence"], [{"source_id": "post", "quote": TEXT}])
        self.assertEqual(checked["usage"]["total_tokens"], 15)
        self.assertFalse(checked["processing"]["repair_attempted"])
        self.assertIn("intent_format", checked["processing"]["normalized"])

    def test_each_validation_error_gets_one_correction_and_combined_usage(self):
        bad_responses = [response(completion(intent="job_offer")), envelope("not JSON"),
            response(result("invented quote")), response(result("unused", evidence=[{"source_id": "post", "quote_id": "e999"}]))]
        for bad in bad_responses:
            with self.subTest(bad=bad), patch.object(client, "request", side_effect=[bad, response(completion(), 20)]) as send:
                checked = client.analyze(self.settings, self.segments)
                self.assertEqual(send.call_count, 2)
                first, second = [c.args[2] for c in send.call_args_list]
                self.assertEqual(first["response_format"], second["response_format"])
                self.assertEqual(first["messages"], second["messages"][:2])
                feedback = json.loads(second["messages"][-1]["content"])
                self.assertIn(feedback["validation_error"], repair.REPAIRABLE)
                self.assertLessEqual(len(feedback["previous_response"]), 8000)
                self.assertTrue(checked["processing"]["repair_attempted"])
                self.assertEqual(checked["processing"]["request_count"], 2)
                self.assertEqual(checked["usage"]["total_tokens"], (bad.get("usage") or {}).get("total_tokens", 0) + 20)
                self.assertEqual(checked["result"]["suggested_label"], "needs_verification")

    def test_two_invalid_results_still_fail_without_inventing_intent_or_evidence(self):
        bad = response(completion(intent="private-intent-do-not-echo"))
        with patch.object(client, "request", return_value=bad) as send:
            with self.assertRaises(client.AIError) as error:
                client.analyze(self.settings, self.segments)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(error.exception.code, "response_schema")
        self.assertNotIn("private-intent", str(error.exception))

    def test_no_retry_for_auth_quota_network_timeout_refusal_or_truncation(self):
        for code in ("authentication", "rate_limit", "connection", "timeout", "upstream_unavailable"):
            with self.subTest(code=code), patch.object(client, "request", side_effect=client.AIError("Failure", code)) as send:
                with self.assertRaises(client.AIError):
                    client.analyze(self.settings, self.segments)
                send.assert_called_once()
        for finish in ("length", "content_filter"):
            raw = {"choices": [{"finish_reason": finish, "message": {"content": "{}"}}]}
            with patch.object(client, "request", return_value=raw) as send:
                with self.assertRaises(client.AIError):
                    client.analyze(self.settings, self.segments)
                send.assert_called_once()

    def test_disabled_repair_rejects_unknown_intent_on_first_response(self):
        with patch.object(client, "request", return_value=response(completion(intent="job_offer"))) as send:
            with self.assertRaises(client.AIError):
                client.analyze({**self.settings, "auto_repair": False}, self.segments)
            send.assert_called_once()

    def test_missing_usage_is_explicit_and_negative_or_bool_counters_are_not_added(self):
        first = {"usage": {"total_tokens": -1, "prompt_tokens": True}}
        total, metadata = repair.processing([repair.attempt(first, self.settings),
                                             repair.attempt(response(completion(), 20), self.settings)], [])
        self.assertEqual(total, {"total_tokens": 20})
        self.assertFalse(metadata["usage_complete"])

    def test_no_extraction_from_surrounding_prose_or_overwriting_unknown_enum(self):
        raw = envelope("Here is my answer: " + json.dumps(completion(intent="job_offer")))
        with patch.object(client, "request", return_value=raw) as send:
            with self.assertRaises(client.AIError):
                client.analyze(self.settings, self.segments)
            self.assertEqual(send.call_count, 2)


class RepairPersistenceTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "repair", "text": TEXT})
        self.enterContext(patch.object(config, "load", return_value={**config.DEFAULTS, "api_key": KEY}))
        self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No network")))

    def test_only_valid_repaired_result_saved_with_usage_metadata_and_cache(self):
        with patch.object(client, "request", side_effect=[response(completion(intent="job_offer"), 12, "first"),
                                                        response(completion(), 18, "second")]) as send:
            checked = service.analyze({"post_id": self.identity})
            cached = service.analyze({"post_id": self.identity})
        self.assertEqual(send.call_count, 2)
        self.assertTrue(cached["cached"])
        self.assertEqual(checked["model"], "second")
        self.assertEqual(checked["usage"]["total_tokens"], 30)
        metadata = checked["config_snapshot"]["response_processing"]
        self.assertEqual([a["model"] for a in metadata["attempts"]], ["first", "second"])
        self.assertEqual(metadata["attempts"][0]["validation_error"], "response_schema")
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 1)
        self.assertRetiredStorageAbsent(self.db)
        self.assertNotIn(KEY, json.dumps(service.history(self.identity)))

    def test_exhausted_corrections_write_no_ai_result_or_label(self):
        with patch.object(client, "request", return_value=response(completion(intent="job_offer"))) as send:
            with self.assertRaises(client.AIError):
                service.analyze({"post_id": self.identity})
        self.assertEqual(send.call_count, 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 0)
        self.assertRetiredStorageAbsent(self.db)
