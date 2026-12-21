"""Gateway regression tests: temporary DB, fake keys, no outbound network."""
import io
import json
import os
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from fb_scraper.analysis.ai import batch, client, config, endpoints, inputs, service
from fb_scraper.analysis.ai.contracts import SYSTEM_PROMPT, response_format
from fb_scraper.analysis.ai.responses import catalog
from fb_scraper.storage import database as storage
from tests.persistence_fixtures import PersistenceFixture
from tests.test_ai import KEY, TEXT, completion, fake_response


class GatewayTests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "", "FREELLMAPI_API_KEY": ""}))
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "gateway", "text": TEXT})
        self.transport = self.enterContext(patch.object(client, "build_opener", side_effect=AssertionError("No network")))
        service.TEXT_CACHE.clear()
        self.addCleanup(service.TEXT_CACHE.clear)

    def test_migration_keeps_only_unified_key_and_gateway_preferences(self):
        legacy = self.data / ".groq-config.json"
        legacy.write_text(json.dumps({"provider": "freellmapi", "secret": config.protect(KEY + "-old-groq"),
            "secrets": {"groq": config.protect(KEY + "-old-groq"), "freellmapi": config.protect(KEY)},
            "connections": {"freellmapi": {"model": "auto:scam-fast", "timeout": 70,
                "base_url": endpoints.GATEWAY_URL}}, "max_input_chars": 8000}), encoding="utf-8")
        public = config.public()
        self.assertEqual(config.load()["api_key"], KEY)
        self.assertEqual((public["model"], public["timeout"], public["max_input_chars"]), ("auto:scam-fast", 70, 8000))
        self.assertFalse(legacy.exists())
        self.assertNotIn("connections", public)
        self.assertNotIn(KEY, json.dumps(public))
        saved = json.loads(config._path().read_text(encoding="utf-8"))
        self.assertNotIn("secrets", saved)
        self.assertNotIn("groq", json.dumps(saved))
        config.save({"api_key": ""})
        self.assertEqual(config.load()["api_key"], KEY)
        self.assertFalse(config.clear_key()["configured"])
        self.transport.assert_not_called()

    def test_old_groq_only_credentials_are_never_reused_for_gateway(self):
        legacy = self.data / ".groq-config.json"
        legacy.write_text(json.dumps({"secret": config.protect(KEY), "model": "openai/gpt-oss-120b"}), encoding="utf-8")
        with patch.dict(os.environ, {"GROQ_API_KEY": KEY}):
            public = config.public()
            self.assertFalse(public["configured"])
            self.assertEqual(public["model"], "auto")
        with self.assertRaises(ValueError):
            config.save({"provider": "groq"})
        with self.assertRaises(ValueError):
            client.request("models", {**config.DEFAULTS, "provider": "groq", "api_key": KEY})
        self.transport.assert_not_called()

    def test_invalid_endpoints_rejected_before_network(self):
        for url in ("https://remote.example/v1", "http://127.0.0.1:31415/v1?key=private",
                    "http://user:private@localhost:31415/v1", "http://localhost:99999/v1",
                    "http://localhost/v1", "http://localhost:31415/v1#private",
                    "http://localhost:31415/v1\nprivate", "http://127.0.0.1.evil:31415/v1"):
            with self.subTest(url=url), self.assertRaises(ValueError) as error:
                client.request("models", {**config.DEFAULTS, "provider": "freellmapi", "base_url": url, "api_key": KEY})
            self.assertNotIn("private", str(error.exception))
        self.transport.assert_not_called()
        self.assertEqual(endpoints.base_url("freellmapi", "http://[::1]:31415/v1/"), "http://[::1]:31415/v1")

    def test_queue_migration_preserves_progress_without_calling_ai(self):
        legacy = self.data / ".groq-batch.json"
        original = {"status": "paused", "tokens": 20, "interval": 15,
                    "items": [{"post_id": self.identity, "status": "done", "assessment_id": 34},
                              {"post_id": 99, "status": "pending"}]}
        batch.write(legacy, original)
        queue = batch.BatchQueue()
        with patch.object(service, "analyze", side_effect=AssertionError("No AI")):
            self.assertEqual((queue.state()["processed"], queue.state()["pending"]), (1, 1))
        self.assertEqual(batch.read(self.data / ".ai-batch.json"), original)
        self.assertFalse(legacy.exists())

    def test_gateway_http_contract_and_actual_route(self):
        settings = {**config.DEFAULTS, "provider": "freellmapi", "base_url": endpoints.GATEWAY_URL,
                    "model": "auto", "api_key": KEY}
        segments = [{"source_id": "post", "text": TEXT}]
        response = {"model": "auto", "choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps(completion(segments))}}], "usage": {"total_tokens": 12}}
        transport = MagicMock()
        received = transport.open.return_value.__enter__.return_value
        received.read.return_value = json.dumps(response).encode()
        received.headers = {"X-Routed-Via": "google/gemini-example"}
        self.transport.side_effect = None
        self.transport.return_value = transport
        result = client.analyze(settings, segments)
        request = transport.open.call_args.args[0]
        self.assertEqual(request.full_url, endpoints.GATEWAY_URL + "/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + KEY)
        payload = json.loads(request.data)
        self.assertEqual(payload["max_tokens"], 4096)
        self.assertNotIn("max_completion_tokens", payload)
        self.assertEqual(payload["response_format"], response_format(catalog(segments)))
        handlers = self.transport.call_args.args
        self.assertTrue(any(isinstance(h, client.NoRedirect) for h in handlers))
        self.assertTrue(any(isinstance(h, client.ProxyHandler) and h.proxies == {} for h in handlers))
        self.assertEqual(result["model"], "gemini-example")
        self.assertEqual(result["routing"]["served_provider"], "google")
        self.assertEqual(endpoints.route("bad\nheader", "freellmapi"), {"connection": "freellmapi"})

    def test_connection_uses_models_only_and_does_not_trust_virtual_auto_alone(self):
        with patch.object(client, "request", return_value={"data": [{"id": "auto"}]}) as request:
            settings = {"provider": "freellmapi", "model": "auto"}
            self.assertFalse(client.test_connection(settings)["model_available"])
            request.assert_called_once_with("models?available=true", settings)
            request.return_value["data"].append({"id": "gemini-example"})
            self.assertTrue(client.test_connection(settings)["model_available"])

    def test_cache_preserves_history_and_separates_profiles(self):
        config.save({"api_key": KEY})
        with patch.object(client, "analyze", side_effect=fake_response) as provider:
            old = service.analyze({"post_id": self.identity})
            prepared = inputs.prepare({"post_id": self.identity}, config.load())
            old_settings = {key: config.load()[key] for key in config.DEFAULTS}
            prompt = service.fingerprint({"prompt": SYSTEM_PROMPT, "format": response_format()})
            self.assertEqual(old["cache_key"], service.fingerprint({"input": prepared, "config": old_settings, "prompt": prompt,
                                                                   'evidence_validator':'media-registry-v1'}))
            config.save({"model": "auto:scam-deep"})
            def gateway(settings, segments):
                return {**fake_response(settings, segments), "model": "actual-model",
                        "routing": endpoints.route("google/actual-model", "freellmapi")}
            provider.side_effect = gateway
            new = service.analyze({"post_id": self.identity})
            self.assertFalse(new["cached"])
            self.assertNotEqual(old["cache_key"], new["cache_key"])
            self.assertEqual(new["requested_model"], "auto:scam-deep")
            self.assertEqual(new["config_snapshot"]["routing"]["served_model"], "actual-model")
            self.assertTrue(service.analyze({"post_id": self.identity})["cached"])
            config.save({"model": "auto"})
            self.assertTrue(service.analyze({"post_id": self.identity})["cached"])
            self.assertEqual(provider.call_count, 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM groq_assessments").fetchone()[0], 2)
        self.assertRetiredStorageAbsent(self.db)
        self.assertNotIn(KEY, json.dumps(service.history(self.identity)))

    def test_gateway_503_has_pauseable_code_without_exposing_body(self):
        self.transport.side_effect = HTTPError(endpoints.GATEWAY_URL, 503, "Unavailable", {}, io.BytesIO(b"private"))
        with self.assertRaises(client.AIError) as error:
            client.request("models", {**config.DEFAULTS, "provider": "freellmapi",
                                      "base_url": endpoints.GATEWAY_URL, "api_key": KEY})
        self.assertEqual(error.exception.code, "upstream_unavailable")
        self.assertNotIn("private", str(error.exception))
