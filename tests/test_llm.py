from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from officeai.llm import (
    LLMError,
    Provider,
    chat,
    chat_json,
    env_defaults,
    extract_json,
    provider_from_payload,
    test_provider,
)


class MockState:
    def __init__(self):
        self.requests = []
        self.fail_auth = False
        self.reply = "你好，我是模拟模型。"
        self.lock = threading.Lock()


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        state = self.server.state
        with state.lock:
            state.requests.append({"method": "GET", "path": self.path, "headers": dict(self.headers)})
        if self.path == "/v1/models":
            self._json(200, {"object": "list", "data": [{"id": "mock-model"}, {"id": "other-model"}]})
        else:
            self._json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        state = self.server.state
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        with state.lock:
            state.requests.append({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": payload})
        if state.fail_auth:
            self._json(401, {"error": {"message": "invalid api key for test"}})
            return
        if self.path in ("/v1/chat/completions", "/api/chat/completions"):
            self._json(200, {"choices": [{"message": {"role": "assistant", "content": state.reply}}]})
        else:
            self._json(404, {"error": {"message": "wrong path " + self.path}})

class MockServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address):
        self.state = MockState()
        super().__init__(address, MockHandler)


class LLMTests(unittest.TestCase):
    def setUp(self):
        self.server = MockServer(("127.0.0.1", 0))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.port = self.server.server_address[1]

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def test_provider_resolution_with_explicit_values_and_env(self):
        provider = provider_from_payload({"base_url": "https://example.test/v1/", "api_key": "secret", "model": "m1"})
        self.assertEqual("https://example.test/v1", provider.base_url)
        self.assertEqual("secret", provider.api_key)
        self.assertEqual("m1", provider.model)
        with patch.dict("os.environ", {"OPENAI_BASE_URL": "http://localhost:9999/v1", "OPENAI_MODEL": "env-model", "OPENAI_API_KEY": "env-key"}, clear=False):
            resolved = provider_from_payload({})
            self.assertEqual("env-model", resolved.model)
            self.assertEqual("env-key", resolved.api_key)
            self.assertEqual("http://localhost:9999/v1", env_defaults()["base_url"])
        self.assertIsNone(provider_from_payload({"base_url": "http://x"}))

    def test_extract_json_handles_fences_preamble_and_errors(self):
        self.assertEqual({"a": 1}, extract_json('好的，结果如下：\n{"a": 1}'))
        self.assertEqual({"b": [1, 2]}, extract_json('```json\n{"b": [1, 2]}\n```'))
        self.assertEqual([{"a": 1}], extract_json('前缀 [{"a": 1}] 后缀'))
        with self.assertRaises(LLMError):
            extract_json("完全不是 JSON")
        with self.assertRaises(LLMError):
            extract_json("{broken")

    def test_chat_calls_openai_compatible_endpoint(self):
        provider = Provider(f"http://127.0.0.1:{self.port}", "test-key", "mock-model")
        answer = chat([{"role": "user", "content": "hi"}], provider, temperature=0.1, max_tokens=50)
        self.assertEqual("你好，我是模拟模型。", answer)
        self.assertEqual(1, len(self.server.state.requests))
        request = self.server.state.requests[0]
        self.assertEqual("/v1/chat/completions", request["path"])
        self.assertEqual("Bearer test-key", request["headers"].get("Authorization"))
        self.assertEqual("mock-model", request["body"]["model"])
        self.assertFalse(request["body"]["stream"])
        self.assertEqual("hi", request["body"]["messages"][0]["content"])

    def test_chat_json_parses_content_and_retries_alternate_base_path(self):
        self.server.state.reply = '{"answer": 42, "ok": true}'
        provider = Provider(f"http://127.0.0.1:{self.port}/api", "", "mock-model")
        value = chat_json([{"role": "user", "content": "give json"}], provider)
        self.assertEqual({"answer": 42, "ok": True}, value)
        paths = [request["path"] for request in self.server.state.requests]
        self.assertEqual(["/api/v1/chat/completions", "/api/chat/completions"], paths)
        self.assertNotIn("Authorization", self.server.state.requests[0]["headers"])

    def test_test_provider_and_http_error_surface_useful_message(self):
        provider = Provider(f"http://127.0.0.1:{self.port}/v1", "key", "mock-model")
        info = test_provider(provider)
        self.assertTrue(info["ok"])
        self.assertEqual(2, info["model_count"])
        self.assertTrue(info["configured_model_visible"])
        self.assertIn("other-model", info["models"])
        self.server.state.fail_auth = True
        with self.assertRaises(LLMError) as context:
            chat([{"role": "user", "content": "hi"}], provider)
        self.assertIn("401", str(context.exception))
        self.assertIn("invalid api key for test", str(context.exception))

    def test_unreachable_endpoint_raises_llm_error(self):
        provider = Provider("http://127.0.0.1:1/v1", "", "m")
        with self.assertRaises(LLMError):
            chat([{"role": "user", "content": "hi"}], provider)


if __name__ == "__main__":
    unittest.main()
