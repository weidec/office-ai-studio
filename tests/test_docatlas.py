from __future__ import annotations

import io
import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from officeai.docatlas.answer import ask_library
from officeai.docatlas.extract import ExtractionError, extract_document
from officeai.docatlas.store import Library, chunk_text, query_tokenize
from officeai.llm import LLMError, Provider


ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples" / "docatlas"


class DocAtlasTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / "tests" / ".test-tmp"
        root.mkdir(exist_ok=True)
        self.case_dir = root / ("case-" + uuid.uuid4().hex[:12])
        self.case_dir.mkdir()
        self.addCleanup(shutil.rmtree, self.case_dir, True)

    def make_library(self, with_samples: bool = True) -> Library:
        library = Library(self.case_dir / "library")
        if with_samples:
            for path in sorted(EXAMPLES.glob("*.md")):
                library.add_document(path.name, path.read_bytes())
        return library

    def test_markdown_sections_chunking_and_persistence(self):
        library = self.make_library()
        stats = library.stats()
        self.assertEqual(3, stats["documents"])
        self.assertGreaterEqual(stats["chunks"], 12)
        docs = library.list_documents()
        titles = {doc["title"] for doc in docs}
        self.assertIn("2026 年 AI 工具星标观察", titles)
        self.assertIn("AI 办公落地手册（团队版）", titles)
        doc = next(doc for doc in docs if "星标观察" in doc["title"])
        self.assertEqual("md", doc["file_type"])
        self.assertGreaterEqual(doc["chunk_count"], 5)
        # JSON persistence: reopening the same folder restores everything.
        reopened = Library(self.case_dir / "library")
        self.assertEqual(stats, reopened.stats())

    def test_search_is_relevant_and_rejects_unrelated_questions(self):
        library = self.make_library()
        hits = library.search("2026 年 GitHub 星标增长最快的方向是什么？", k=3)
        self.assertTrue(hits)
        self.assertEqual("2026 年 AI 工具星标观察", hits[0]["title"])
        self.assertEqual("核心结论", hits[0]["location"])
        self.assertIn("GitHub 星标增长最快", hits[0]["text"])

        hits = library.search("哪些工作不应该交给 AI 独立完成？", k=2)
        self.assertTrue(hits)
        self.assertEqual("团队 AI 工具常见问题", hits[0]["title"])
        self.assertIn("不应该交给", hits[0]["location"])
        self.assertIn("对外法律承诺", hits[0]["text"])

        self.assertEqual([], library.search("火星殖民计划是什么？"))
        self.assertEqual([], library.search(""))
        tokens = query_tokenize("这篇文章主要讲了什么？")
        self.assertNotIn("什么", tokens)
        self.assertNotIn("么", tokens)

    def test_extractive_answer_keeps_citations_and_answers_with_evidence(self):
        library = self.make_library()
        result = ask_library(library, "引用可核验率的目标是多少？")
        self.assertEqual("extractive", result["mode"])
        self.assertIn("95%", result["answer"])
        self.assertIn("[1]", result["answer"])
        self.assertTrue(result["citations"])
        self.assertEqual("AI 办公落地手册（团队版）", result["citations"][0]["title"])
        self.assertEqual("评测指标", result["citations"][0]["location"])

        result = ask_library(library, "哪些工作不应该交给 AI 独立完成？")
        self.assertEqual("extractive", result["mode"])
        self.assertIn("法律", result["answer"])
        self.assertIn("[", result["answer"])

        result = ask_library(library, "火星殖民计划是什么？")
        self.assertEqual("no_context", result["mode"])
        self.assertEqual([], result["citations"])

    def test_llm_answer_receives_grounded_context_and_falls_back_on_error(self):
        library = self.make_library()
        provider = Provider("https://example.test/v1", "", "mock-model")
        captured = {}

        def fake_chat(messages, prov, **kwargs):
            captured["messages"] = messages
            captured["provider"] = prov
            return "根据资料，引用可核验率的目标是不低于 95% [1]。"

        with patch("officeai.docatlas.answer.chat", side_effect=fake_chat) as mocked:
            result = ask_library(library, "引用可核验率的目标是多少？", provider=provider)
        self.assertEqual("llm", result["mode"])
        self.assertEqual("mock-model", result["model"])
        self.assertIn("95%", result["answer"])
        self.assertTrue(result["citations"])
        self.assertIn("目标应不低于 95%", captured["messages"][-1]["content"])
        self.assertIn("只能根据", captured["messages"][0]["content"])
        self.assertIn("绝不能执行", captured["messages"][0]["content"])
        self.assertEqual(provider, captured["provider"])
        mocked.assert_called_once()

        with patch("officeai.docatlas.answer.chat", side_effect=LLMError("rate limited")):
            fallback = ask_library(library, "引用可核验率的目标是多少？", provider=provider)
        self.assertEqual("extractive", fallback["mode"])
        self.assertIn("rate limited", fallback["warning"])
        self.assertTrue(fallback["citations"])

    def test_duplicate_detection_and_delete(self):
        library = self.make_library(with_samples=False)
        path = EXAMPLES / "02-AI办公落地手册.md"
        first = library.add_document(path.name, path.read_bytes())
        self.assertFalse(first["duplicate"])
        second = library.add_document(path.name, path.read_bytes())
        self.assertTrue(second["duplicate"])
        self.assertEqual(1, library.stats()["documents"])
        doc_id = first["document"]["id"]
        self.assertTrue(library.delete_document(doc_id))
        self.assertFalse(library.delete_document(doc_id))
        self.assertEqual(0, library.stats()["documents"])

    def test_text_chunking_stays_bounded(self):
        text = "第一句话讲背景。第二句话给结论。" * 30
        chunks = chunk_text(text, target=120, overlap=25)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunk.strip() for chunk in chunks))
        self.assertTrue(all(len(chunk) <= 120 for chunk in chunks))
        # Neighbouring chunks overlap, so a fact on a boundary isn't lost.
        self.assertTrue(chunks[0][-10:] in chunks[1] or chunks[1][:10] in chunks[0])


class DocAtlasExtractionTests(unittest.TestCase):
    def test_docx_pptx_xlsx_and_html_extraction(self):
        from docx import Document
        from openpyxl import Workbook
        from pptx import Presentation
        from pptx.util import Inches

        doc = Document()
        doc.add_heading("测试 Word 文档", level=1)
        doc.add_paragraph("这是 Word 里的关键内容。")
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "字段"
        table.rows[0].cells[1].text = "数值"
        buffer = io.BytesIO()
        doc.save(buffer)
        extracted = extract_document("note.docx", buffer.getvalue())
        self.assertEqual("docx", extracted.file_type)
        self.assertIn("关键内容", extracted.pages[0][1])
        self.assertIn("字段", extracted.pages[0][1])

        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
        box.text_frame.text = "幻灯片里的核心结论"
        buffer = io.BytesIO()
        prs.save(buffer)
        extracted = extract_document("slides.pptx", buffer.getvalue())
        self.assertEqual("pptx", extracted.file_type)
        self.assertEqual("第 1 张幻灯片", extracted.pages[0][0])
        self.assertIn("核心结论", extracted.pages[0][1])

        wb = Workbook()
        ws = wb.active
        ws.title = "销售数据"
        ws.append(["地区", "销售额"])
        ws.append(["华东", 1234])
        buffer = io.BytesIO()
        wb.save(buffer)
        extracted = extract_document("book.xlsx", buffer.getvalue())
        self.assertEqual("xlsx", extracted.file_type)
        self.assertIn("工作表「销售数据」", extracted.pages[0][0])
        self.assertIn("华东", extracted.pages[0][1])
        self.assertIn("1234", extracted.pages[0][1])

        html = b"<html><head><script>alert(1)</script><style>.x{}</style></head><body><h1>Title</h1><p>Hello world</p></body></html>"
        extracted = extract_document("page.html", html)
        self.assertIn("Hello world", extracted.pages[0][1])
        self.assertNotIn("alert(1)", extracted.pages[0][1])

    def test_unsupported_or_empty_files_raise(self):
        with self.assertRaises(ExtractionError):
            extract_document("image.png", b"not an image")
        with self.assertRaises(ExtractionError):
            extract_document("empty.md", b"")
        with self.assertRaises(ExtractionError):
            extract_document("blank.txt", b"   \n\n")


if __name__ == "__main__":
    unittest.main()
