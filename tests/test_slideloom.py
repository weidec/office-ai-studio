from __future__ import annotations

import io
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation

from officeai.llm import LLMError, Provider
from officeai.slideloom.generate import DeckError, build_deck, normalize_deck, outline_deck
from officeai.slideloom.render_html import render_html
from officeai.slideloom.render_pptx import render_pptx


ROOT = Path(__file__).resolve().parent.parent


def sample_deck():
    import json

    return json.loads((ROOT / "examples" / "slideloom" / "sample_deck.json").read_text(encoding="utf-8"))


class SlideLoomOutlineTests(unittest.TestCase):
    def test_outline_markdown_produces_a_designed_deck(self):
        markdown = (ROOT / "examples" / "slideloom" / "outline.md").read_text(encoding="utf-8")
        deck = outline_deck(markdown, theme="ink", audience="产品与运营团队", author="OfficeAI Studio", slide_count=9)
        self.assertEqual(9, len(deck["slides"]))
        self.assertEqual(
            ["cover", "section", "cards", "stats", "cards", "timeline", "quote", "bullets", "closing"],
            [slide["layout"] for slide in deck["slides"]],
        )
        self.assertEqual("2026：AI 办公的临界点", deck["title"])
        self.assertEqual("ink", deck["theme"])
        self.assertEqual("产品与运营团队 · 专题分享", deck["slides"][0]["eyebrow"])
        self.assertEqual("outline", deck["meta"]["mode"])
        self.assertEqual(["87%", "3.2x", "42%"], [stat["value"] for stat in deck["slides"][3]["stats"]])
        self.assertEqual(["Q1", "Q2", "Q3", "Q4"], [step["label"] for step in deck["slides"][5]["timeline"]])
        self.assertEqual("本报告", deck["slides"][6]["attribution"])
        self.assertIn("未来的竞争力", deck["slides"][6]["quote"])
        self.assertEqual(3, len(deck["slides"][7]["bullets"]))

    def test_outline_requires_content_and_falls_back_for_plain_article(self):
        with self.assertRaises(DeckError):
            outline_deck("   ")
        article = (
            "小团队如何用好 AI。\n"
            "先选一个每周都重复的流程。每天记录节省的时间。两周后复盘是否值得推广。\n"
            "只关注能复核的结果。"
        )
        deck = outline_deck(article, theme="celadon")
        self.assertEqual("celadon", deck["theme"])
        self.assertGreaterEqual(len(deck["slides"]), 3)
        self.assertEqual("cover", deck["slides"][0]["layout"])
        self.assertEqual("closing", deck["slides"][-1]["layout"])

    def test_timeline_heuristic_keeps_non_time_labels_as_cards(self):
        markdown = "# T\n\n## 路线\n- Q1：试点｜先做一个小范围\n- Q2：推广｜达到标准再扩大\n- Q3：沉淀｜形成团队模板\n"
        deck = outline_deck(markdown)
        slide = deck["slides"][1]
        self.assertEqual("timeline", slide["layout"])
        self.assertEqual("Q1", slide["timeline"][0]["label"])
        self.assertEqual("试点", slide["timeline"][0]["title"])
        markdown2 = "# T\n\n## 想法\n- 速度：更快\n- 质量：更稳\n- 成本：更低\n"
        deck2 = outline_deck(markdown2)
        self.assertEqual("cards", deck2["slides"][1]["layout"])


class SlideLoomNormalizationTests(unittest.TestCase):
    def test_normalize_inserts_cover_and_closing_and_sanitizes_layouts(self):
        raw = {
            "title": "一个测试",
            "slides": [
                {"layout": "bullets", "title": "要点", "bullets": ["第一点", "第二点"]},
                {"layout": "unknown", "title": "未知版式", "bullets": ["会被当成 bullet"]},
                {"layout": "cards", "title": "空卡片", "bullets": ["回退到 bullets"]},
                {"layout": "stats", "title": "指标", "stats": [{"value": "42%", "label": "测试指标"}]},
                {"layout": "timeline", "title": "路线", "timeline": [
                    {"label": "Q1", "title": "试点", "body": "小范围"},
                    {"label": "Q2", "title": "推广", "body": "扩大"},
                ]},
                {"layout": "quote", "quote": "一句话", "attribution": "匿名"},
            ],
        }
        deck = normalize_deck(raw, theme="dusk")
        self.assertEqual("cover", deck["slides"][0]["layout"])
        self.assertEqual("closing", deck["slides"][-1]["layout"])
        self.assertEqual("dusk", deck["theme"])
        self.assertEqual("bullets", deck["slides"][2]["layout"])
        self.assertEqual("bullets", deck["slides"][3]["layout"])
        self.assertEqual("stats", deck["slides"][4]["layout"])
        self.assertEqual("timeline", deck["slides"][5]["layout"])
        self.assertEqual("quote", deck["slides"][6]["layout"])
        with self.assertRaises(DeckError):
            normalize_deck({"slides": []})
        with self.assertRaises(DeckError):
            normalize_deck("not a deck")  # type: ignore[arg-type]

    def test_model_build_uses_ai_mode_and_fallbacks_on_error(self):
        provider = Provider("https://example.test/v1", "k", "mock-model")
        raw = {
            "title": "AI 生成的演示",
            "subtitle": "副标题",
            "slides": [
                {"layout": "cover", "title": "AI 生成的演示", "subtitle": "副标题", "eyebrow": "AI"},
                {"layout": "bullets", "title": "要点", "bullets": ["一", "二"], "notes": "备注"},
                {"layout": "closing", "title": "谢谢", "subtitle": "Q"},
            ],
        }
        with patch("officeai.slideloom.generate.chat_json", return_value=raw) as mocked:
            deck = build_deck("一个主题", provider=provider, theme="aurora", slide_count=8, audience="团队")
        self.assertEqual("ai", deck["meta"]["mode"])
        self.assertEqual("mock-model", deck["meta"]["model"])
        self.assertEqual("aurora", deck["theme"])
        self.assertEqual(3, len(deck["slides"]))
        mocked.assert_called_once()

        with patch("officeai.slideloom.generate.chat_json", side_effect=LLMError("接口超时")):
            fallback = build_deck(
                "# 标题\n\n## 一节\n- 要点一\n- 要点二\n",
                provider=provider,
                theme="ink",
            )
        self.assertEqual("outline", fallback["meta"]["mode"])
        self.assertTrue(fallback["meta"]["warnings"])
        self.assertIn("接口超时", fallback["meta"]["warnings"][0])
        # Without an outline and with a failing model there is nothing useful to render.
        with patch("officeai.slideloom.generate.chat_json", side_effect=LLMError("接口超时")):
            with self.assertRaises(DeckError):
                build_deck("只是一个主题", provider=provider)

    def test_missing_user_content_raises(self):
        with self.assertRaises(DeckError):
            build_deck("   ", provider=None)


class SlideLoomRenderTests(unittest.TestCase):
    def test_html_is_standalone_themed_and_escaped(self):
        deck = normalize_deck(sample_deck(), theme="aurora")
        deck["slides"][0]["title"] = '<script>alert("x")</script> 题目'
        html = render_html(deck)
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertEqual(deck["slides"].__len__(), html.count('<section class="slide'))
        self.assertIn("--accent:#63E6C5", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn('<script>alert("x")</script>', html)
        self.assertIn("id=\"stage\"", html)
        self.assertIn("ArrowRight", html)
        self.assertNotIn("https://", html.replace("http://www.w3.org", ""))
        self.assertIn("page-break-after", html)

    def test_pptx_is_editable_with_notes_and_expected_layouts(self):
        deck = sample_deck()
        payload = render_pptx(deck)
        self.assertTrue(payload.startswith(b"PK"))
        presentation = Presentation(io.BytesIO(payload))
        self.assertEqual(len(deck["slides"]), len(presentation.slides))
        self.assertAlmostEqual(13.333333, presentation.slide_width / 914400, places=2)
        self.assertAlmostEqual(7.5, presentation.slide_height / 914400, places=2)
        first_slide_text = "\n".join(
            shape.text_frame.text for shape in presentation.slides[0].shapes if shape.has_text_frame
        )
        self.assertIn("AI 办公的临界点", first_slide_text)
        # Speaker notes are carried into PowerPoint's notes pages.
        self.assertIn("开场先抛问题", presentation.slides[0].notes_slide.notes_text_frame.text)
        self.assertGreaterEqual(sum(1 for shape in presentation.slides[2].shapes if shape.has_text_frame), 3)
        # Native shapes, not a screenshot: every slide has editable shapes.
        self.assertTrue(all(len(slide.shapes) > 0 for slide in presentation.slides))

    def test_all_four_themes_render(self):
        from officeai.slideloom.themes import THEMES

        for theme in THEMES:
            deck = normalize_deck(sample_deck(), theme=theme)
            html = render_html(deck)
            self.assertIn("<!doctype html>", html)
            self.assertIn("--accent:" + THEMES[theme]["accent"], html)
            self.assertEqual(theme, deck["theme"])
            self.assertTrue(render_pptx(deck).startswith(b"PK"))


if __name__ == "__main__":
    unittest.main()
