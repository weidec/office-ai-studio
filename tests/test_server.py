from __future__ import annotations

import http.client
import json
import shutil
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from officeai.server import make_server


ROOT = Path(__file__).resolve().parent.parent


class ServerTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / "tests" / ".test-tmp"
        root.mkdir(exist_ok=True)
        self.case_dir = root / ("case-" + uuid.uuid4().hex[:12])
        self.case_dir.mkdir()
        self.addCleanup(shutil.rmtree, self.case_dir, True)
        self.server = make_server("127.0.0.1", 0, self.case_dir / "data", ROOT / "examples")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            raw = response.read()
            return response.status, dict(response.getheaders()), raw
        finally:
            connection.close()

    def json_request(self, method, path, payload=None):
        body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        status, headers, raw = self.request(method, path, body, {"Content-Type": "application/json"})
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            data = raw
        return status, data

    def test_static_status_and_404(self):
        status, headers, raw = self.request("GET", "/")
        self.assertEqual(200, status)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn("OfficeAI Studio", raw.decode("utf-8"))
        status, headers, raw = self.request("GET", "/app.css")
        self.assertEqual(200, status)
        self.assertIn("text/css", headers.get("Content-Type", ""))
        status, data = self.json_request("GET", "/api/status")
        self.assertEqual(200, status)
        self.assertEqual("OfficeAI Studio", data["name"])
        self.assertIn("slideloom", data["tools"])
        status, data = self.json_request("GET", "/api/nope")
        self.assertEqual(404, status)
        self.assertIn("error", data)

    def test_keepalive_is_not_desynced_by_ignored_post_bodies(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            payload = json.dumps({}).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            connection.request("POST", "/api/slideloom/sample", body=payload, headers=headers)
            response = connection.getresponse()
            sample = json.loads(response.read().decode("utf-8"))
            self.assertEqual(200, response.status)
            # The next request reuses the same HTTP/1.1 connection. If the
            # sample endpoint had left "{}" in the socket, this would be 501.
            connection.request("GET", sample["preview_url"])
            response = connection.getresponse()
            raw = response.read()
            self.assertEqual(200, response.status)
            self.assertIn(b"<section class=\"slide", raw)

            connection.request("POST", "/api/docatlas/sample", body=payload, headers=headers)
            response = connection.getresponse()
            response.read()
            self.assertEqual(200, response.status)
            connection.request("GET", "/api/docatlas/library")
            response = connection.getresponse()
            library = json.loads(response.read().decode("utf-8"))
            self.assertEqual(200, response.status)
            self.assertEqual(3, library["stats"]["documents"])

            connection.request("POST", "/api/dataprism/sample", body=payload, headers=headers)
            response = connection.getresponse()
            response.read()
            self.assertEqual(200, response.status)
            connection.request("GET", "/api/dataprism/datasets")
            response = connection.getresponse()
            datasets = json.loads(response.read().decode("utf-8"))
            self.assertEqual(200, response.status)
            self.assertEqual(1, len(datasets["datasets"]))
        finally:
            connection.close()

    def test_slideloom_generate_preview_download_and_sample(self):
        outline = "# 测试演示\n\n一句副标题。\n\n## 第一节\n- 第一条要点\n- 第二条要点\n"
        with patch("officeai.server.provider_from_payload", return_value=None):
            status, data = self.json_request("POST", "/api/slideloom/generate", {
                "content": outline, "theme": "celadon", "slide_count": 6,
                "audience": "测试团队", "author": "QA", "provider": {},
            })
        self.assertEqual(200, status, data)
        self.assertEqual("outline", data["mode"])
        self.assertEqual("celadon", data["theme"])
        self.assertGreaterEqual(data["slide_count"], 3)
        preview = self.request("GET", data["preview_url"])
        self.assertEqual(200, preview[0])
        self.assertIn("text/html", preview[1].get("Content-Type", ""))
        self.assertIn("测试演示", preview[2].decode("utf-8"))
        pptx = self.request("GET", data["pptx_url"])
        self.assertEqual(200, pptx[0])
        self.assertTrue(pptx[2].startswith(b"PK"))
        self.assertIn("presentationml", pptx[1].get("Content-Type", ""))
        self.assertIn("attachment", pptx[1].get("Content-Disposition", ""))
        html = self.request("GET", data["html_url"])
        self.assertEqual(200, html[0])
        self.assertIn("<!doctype html>", html[2].decode("utf-8").lower())
        status, data = self.json_request("POST", "/api/slideloom/sample", {})
        self.assertEqual(200, status, data)
        self.assertEqual("sample", data["deck_id"])
        self.assertEqual("sample", data["mode"])
        status, headers, raw = self.request("GET", data["preview_url"])
        self.assertEqual(200, status)
        self.assertIn("AI 办公的临界点", raw.decode("utf-8"))

    def test_docatlas_sample_upload_ask_delete(self):
        status, data = self.json_request("POST", "/api/docatlas/sample", {})
        self.assertEqual(200, status, data)
        self.assertEqual(3, data["added"])
        self.assertEqual(3, data["stats"]["documents"])
        status, headers, raw = self.request("GET", "/api/docatlas/library")
        self.assertEqual(200, status)
        data = json.loads(raw.decode("utf-8"))

        note = "# 蓝鲸笔记\n\n## 结论\n\n这是上传文档的独特结论：蓝鲸有三颗心。\n"
        url = "/api/docatlas/ingest?filename=" + quote("蓝鲸笔记.md")
        status, headers, raw = self.request("POST", url, note.encode("utf-8"), {"Content-Type": "text/markdown"})
        uploaded = json.loads(raw.decode("utf-8"))
        self.assertEqual(200, status, uploaded)
        self.assertFalse(uploaded["duplicate"])
        doc_id = uploaded["document"]["id"]
        self.assertEqual(4, uploaded["stats"]["documents"])
        # Re-uploading identical bytes is idempotent.
        status, headers, raw = self.request("POST", url, note.encode("utf-8"))
        again = json.loads(raw.decode("utf-8"))
        self.assertEqual(200, status)
        self.assertTrue(again["duplicate"])
        self.assertEqual(4, again["stats"]["documents"])

        with patch("officeai.server.provider_from_payload", return_value=None):
            status, data = self.json_request("POST", "/api/docatlas/ask", {"question": "蓝鲸有几颗心？", "provider": {}})
        self.assertEqual(200, status, data)
        self.assertEqual("extractive", data["mode"])
        self.assertIn("三颗心", data["answer"])
        self.assertTrue(data["citations"])
        self.assertEqual("蓝鲸笔记", data["citations"][0]["title"])
        self.assertEqual("结论", data["citations"][0]["location"])

        status, data = self.json_request("DELETE", "/api/docatlas/documents/" + doc_id)
        self.assertEqual(200, status, data)
        self.assertEqual(3, data["stats"]["documents"])
        status, data = self.json_request("DELETE", "/api/docatlas/documents/" + doc_id)
        self.assertEqual(404, status)
        status, data = self.json_request("GET", "/api/docatlas/library")
        self.assertEqual(3, data["stats"]["documents"])

    def test_dataprism_sample_run_and_errors(self):
        status, data = self.json_request("POST", "/api/dataprism/sample", {})
        self.assertEqual(200, status, data)
        dataset = data["dataset"]
        self.assertEqual(387, dataset["rows"])
        self.assertEqual(5, len(data["suggestions"]))
        dataset_id = dataset["id"]
        suggestions = data["suggestions"]

        status, result = self.json_request("POST", "/api/dataprism/run", {
            "dataset_id": dataset_id, "plan": suggestions[0]["plan"], "provider": {},
        })
        self.assertEqual(200, status, result)
        self.assertEqual("line", result["chart"]["type"])
        self.assertEqual(12, len(result["rows"]))
        self.assertEqual("2025-01", result["rows"][0][0])

        status, result = self.json_request("POST", "/api/dataprism/run", {
            "dataset_id": dataset_id, "plan": suggestions[1]["plan"],
        })
        self.assertEqual(200, status, result)
        self.assertEqual("bar", result["chart"]["type"])
        self.assertEqual("华东", result["rows"][0][0])
        self.assertGreater(result["rows"][0][1], 0)

        with patch("officeai.server.provider_from_payload", return_value=None):
            status, error = self.json_request("POST", "/api/dataprism/run", {
                "dataset_id": dataset_id, "question": "销售额最高的是哪个地区？", "provider": {},
            })
        self.assertEqual(400, status)
        self.assertIn("建议问题", error["error"])

        status, error = self.json_request("POST", "/api/dataprism/run", {"dataset_id": "nope", "plan": {}})
        self.assertEqual(404, status)
        status, error = self.json_request("POST", "/api/dataprism/run", {
            "dataset_id": dataset_id,
            "plan": {"group_by": "不存在", "metric": None},
        })
        self.assertEqual(400, status)
        self.assertIn("不存在", error["error"])

        status, headers, raw = self.request("GET", "/api/dataprism/datasets")
        self.assertEqual(200, status)
        self.assertEqual(1, len(json.loads(raw.decode("utf-8"))["datasets"]))
        status, data = self.json_request("DELETE", "/api/dataprism/datasets/" + dataset_id)
        self.assertEqual(200, status)
        self.assertEqual([], data["datasets"])
        status, headers, raw = self.request("GET", "/api/dataprism/datasets")
        self.assertEqual(0, len(json.loads(raw.decode("utf-8"))["datasets"]))


if __name__ == "__main__":
    unittest.main()
