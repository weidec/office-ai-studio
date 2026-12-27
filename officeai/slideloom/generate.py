"""Turn messy notes or a topic into a normalized, render-ready deck."""

from __future__ import annotations

import re
from typing import Any, Iterable

from ..llm import LLMError, Provider, chat_json
from .themes import get_theme


class DeckError(ValueError):
    """The supplied content could not become a usable deck."""


LAYOUT_ALIASES = {
    "cover": "cover",
    "title": "cover",
    "section": "section",
    "divider": "section",
    "chapter": "section",
    "bullets": "bullets",
    "bullet": "bullets",
    "list": "bullets",
    "cards": "cards",
    "card": "cards",
    "stats": "stats",
    "stat": "stats",
    "statistics": "stats",
    "quote": "quote",
    "timeline": "timeline",
    "steps": "timeline",
    "closing": "closing",
    "end": "closing",
    "thanks": "closing",
}


def _text(value: Any, limit: int = 1200) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    value = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    value = re.sub(r"^\s*(?:[-*•]|\d+[.)、])\s+", "", value)
    value = re.sub(r"[ \t]+", " ", value)
    return value[:limit].strip()


def _string_list(value: Any, *, limit_count: int = 12, limit_chars: int = 220) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("text") or item.get("content") or item.get("title") or ""
        text = _text(item, limit_chars)
        if text:
            items.append(text)
        if len(items) >= limit_count:
            break
    return items


def _split_label(text: str) -> tuple[str, str]:
    match = re.match(r"^(.{1,24}?)[：:]\s*(.+)$", text)
    if match:
        return _text(match.group(1), 60), _text(match.group(2), 300)
    return _text(text, 60), ""


def _normalize_cards(value: Any, bullets: list[str]) -> list[dict[str, str]]:
    raw_items = value if isinstance(value, list) else []
    cards: list[dict[str, str]] = []
    for item in raw_items:
        if isinstance(item, dict):
            title = _text(item.get("title") or item.get("heading") or item.get("name"), 90)
            body = _text(item.get("body") or item.get("text") or item.get("description"), 300)
        else:
            title, body = _split_label(_text(item, 300))
        if title:
            cards.append({"title": title, "body": body})
        if len(cards) >= 4:
            break
    return cards


_METRIC_RE = re.compile(
    r"^((?:[¥￥$€]\s*)?\d[\d.,]*(?:\s*(?:%|％|万|亿|倍|k|K|M|B|x|X))?\+?)\s*[：:：\-–—]?\s*(.{2,})$"
)
_METRIC_UNIT_RE = re.compile(r"[%％万亿倍kKMxX+¥￥$€]")


def _parse_metric(text: str) -> tuple[str, str] | None:
    match = _METRIC_RE.match(text)
    if not match:
        return None
    value, label = match.group(1).strip(), match.group(2).strip()
    if not _METRIC_UNIT_RE.search(value):
        return None
    return value, label


def _normalize_stats(value: Any, bullets: list[str]) -> list[dict[str, str]]:
    stats: list[dict[str, str]] = []
    raw_items = value if isinstance(value, list) else []
    for item in raw_items:
        if isinstance(item, dict):
            number = _text(item.get("value") or item.get("number") or item.get("stat"), 40)
            label = _text(item.get("label") or item.get("text") or item.get("description"), 120)
        else:
            parsed = _parse_metric(_text(item, 200))
            if parsed is None:
                continue
            number, label = parsed
        if number and label:
            stats.append({"value": number, "label": label})
        if len(stats) >= 3:
            break
    if not stats and bullets:
        for bullet in bullets:
            parsed = _parse_metric(bullet)
            if parsed:
                stats.append({"value": parsed[0], "label": parsed[1]})
    return stats


def _normalize_timeline(value: Any) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    raw_items = value if isinstance(value, list) else []
    for index, item in enumerate(raw_items):
        if isinstance(item, dict):
            label = _text(item.get("label") or item.get("time") or item.get("step") or f"{index + 1:02d}", 40)
            title = _text(item.get("title") or item.get("heading") or item.get("name"), 100)
            body = _text(item.get("body") or item.get("text") or item.get("description"), 220)
        else:
            label = f"{index + 1:02d}"
            title, body = _split_label(_text(item, 300))
        if title:
            steps.append({"label": label, "title": title, "body": body})
        if len(steps) >= 5:
            break
    return steps


def _normalize_slide(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    layout_raw = str(raw.get("layout") or raw.get("type") or "").strip().lower().replace("-", "_").replace(" ", "_")
    layout = LAYOUT_ALIASES.get(layout_raw, "")
    common = {
        "title": _text(raw.get("title") or raw.get("heading"), 220),
        "eyebrow": _text(raw.get("eyebrow") or raw.get("kicker"), 90),
        "subtitle": _text(raw.get("subtitle") or raw.get("sub") or raw.get("summary"), 360),
        "notes": _text(raw.get("notes") or raw.get("speaker_notes"), 2000),
    }
    bullets = _string_list(raw.get("bullets") or raw.get("items") or raw.get("points"))
    cards = _normalize_cards(raw.get("cards"), bullets)
    stats = _normalize_stats(raw.get("stats") or raw.get("metrics") or raw.get("numbers"), bullets)
    timeline = _normalize_timeline(raw.get("timeline") or raw.get("steps"))
    quote = _text(raw.get("quote") or raw.get("text") or raw.get("body"), 800)
    attribution = _text(raw.get("attribution") or raw.get("author") or raw.get("source"), 120)

    if not layout:
        # If the model forgot `layout`, infer the most plausible one.
        if stats and len(bullets) <= 3:
            layout = "stats"
        elif cards and len(bullets) <= 4:
            layout = "cards"
        elif timeline:
            layout = "timeline"
        elif quote and not bullets:
            layout = "quote"
        elif bullets:
            layout = "bullets"
        else:
            layout = "section"

    if layout == "bullets" and not bullets:
        if cards:
            layout = "cards"
        elif stats:
            layout = "stats"
        elif quote:
            layout = "quote"
        else:
            return None
    if layout == "cards" and not cards:
        if bullets:
            layout = "bullets"
        else:
            return None
    if layout == "stats" and not stats:
        if bullets:
            layout = "bullets"
        else:
            return None
    if layout == "timeline" and len(timeline) < 2:
        if bullets:
            layout = "bullets"
        elif cards:
            layout = "cards"
        else:
            return None
    if layout == "quote" and not quote:
        if bullets:
            layout = "bullets"
        else:
            return None
    if layout not in {"cover", "section", "bullets", "cards", "stats", "quote", "timeline", "closing"}:
        layout = "bullets"

    slide = {"layout": layout, **common}
    if layout == "bullets":
        slide["bullets"] = bullets[:8]
    elif layout == "cards":
        slide["cards"] = cards[:4]
    elif layout == "stats":
        slide["stats"] = stats[:3]
    elif layout == "timeline":
        slide["timeline"] = timeline[:5]
    elif layout == "quote":
        slide["quote"] = quote
        slide["attribution"] = attribution
    # A cover/section/closing needs at least a title.
    if layout in ("cover", "section", "closing") and not slide["title"]:
        slide["title"] = "未命名" if layout != "closing" else "谢谢"
    return slide


def normalize_deck(
    raw: Any,
    *,
    theme: str = "ink",
    author: str = "",
    eyebrow: str = "",
) -> dict[str, Any]:
    """Validate model/JSON input and fill in a consistent deck shape."""

    if isinstance(raw, list):
        raw = {"slides": raw}
    if not isinstance(raw, dict):
        raise DeckError("演示文稿 JSON 必须是一个对象。")
    raw_slides = raw.get("slides")
    if not isinstance(raw_slides, list) or not raw_slides:
        raise DeckError("演示文稿 JSON 里没有 slides。")
    slides = [slide for slide in (_normalize_slide(item) for item in raw_slides) if slide]
    if not slides:
        raise DeckError("演示文稿里没有可排版的幻灯片。")
    if len(slides) > 32:
        slides = slides[:32]

    title = _text(raw.get("title"), 180)
    subtitle = _text(raw.get("subtitle") or raw.get("summary"), 360)
    if not title:
        for slide in slides:
            if slide["layout"] == "cover" and slide["title"]:
                title = slide["title"]
                break
    if not title:
        for slide in slides:
            if slide["title"]:
                title = slide["title"]
                break
    title = title or "未命名演示"

    if slides[0]["layout"] != "cover":
        slides.insert(
            0,
            {
                "layout": "cover",
                "title": title,
                "subtitle": subtitle,
                "eyebrow": _text(raw.get("eyebrow"), 90) or eyebrow,
                "notes": "",
            },
        )
    if slides[-1]["layout"] != "closing":
        slides.append(
            {
                "layout": "closing",
                "title": "谢谢",
                "subtitle": "Q&A · 欢迎交流",
                "eyebrow": "THANK YOU",
                "notes": "",
            }
        )

    cover = slides[0]
    if not subtitle:
        subtitle = cover.get("subtitle", "")
    if not cover.get("title"):
        cover["title"] = title
    cover["subtitle"] = cover.get("subtitle") or subtitle

    return {
        "title": title,
        "subtitle": subtitle,
        "eyebrow": _text(raw.get("eyebrow"), 90) or eyebrow or cover.get("eyebrow", ""),
        "author": author.strip() or _text(raw.get("author"), 120),
        "theme": get_theme(theme)["id"],
        "slides": slides,
        "meta": {"warnings": []},
    }


# ---------------------------------------------------------------------------
# Outline mode (no model required)
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_BULLET_RE = re.compile(r"^(\s*)(?:[-*+•]|\d+[.)、])\s+(.+)$")
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")


def _clean_inline(text: str, *, strip_dash: bool = True) -> str:
    value = text.strip()
    value = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    value = value.replace("**", "").replace("__", "").replace("`", "")
    if strip_dash:
        value = re.sub(r"^\s*[-–—]\s+", "", value)
    return re.sub(r"[ \t]+", " ", value).strip()


def _sentence_split(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;])\s*|(?<=\.)\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _paragraphs_to_bullets(paragraphs: Iterable[str], limit: int = 6) -> list[str]:
    bullets: list[str] = []
    for paragraph in paragraphs:
        for sentence in _sentence_split(paragraph):
            clipped = _clip(sentence, 96)
            if clipped and clipped not in bullets:
                bullets.append(clipped)
            if len(bullets) >= limit:
                return bullets
    return bullets


_TIME_LABEL_RE = re.compile(
    r"^(?:Q[1-4]|第.{1,4}(?:阶段|步|季度|年)|阶段\s*\d+|\d{4}(?:年)?|\d+月|P[1-4]|Phase\s*\d+|Now|Next|Later)$",
    re.IGNORECASE,
)


def _timeline_item(text: str) -> dict[str, str] | None:
    match = re.match(r"^(.{1,12}?)[：:]\s*([^｜|]+?)(?:\s*[｜|]\s*(.+))?$", text)
    if not match:
        return None
    label = match.group(1).strip()
    if not _TIME_LABEL_RE.match(label):
        return None
    return {"label": label, "title": match.group(2).strip(), "body": (match.group(3) or "").strip()}


def _slides_from_items(
    heading: str,
    items: list[str],
    *,
    subtitle: str = "",
    notes: str = "",
) -> list[dict[str, Any]]:
    title = _clean_inline(heading) or "要点"
    items = [_clip(_clean_inline(item), 160) for item in items if _clean_inline(item)]
    if not items:
        return []

    # 3-5 time-labelled items ("Q1：试点｜…") become a timeline.
    if 3 <= len(items) <= 5:
        timeline = [_timeline_item(item) for item in items]
        if all(item is not None for item in timeline):
            return [
                {
                    "layout": "timeline",
                    "title": title,
                    "eyebrow": "",
                    "subtitle": subtitle,
                    "notes": notes,
                    "timeline": [item for item in timeline if item is not None],
                }
            ]

    # 2-3 number-led items become a stats slide.
    metrics = [_parse_metric(item) for item in items]
    if 2 <= len(items) <= 3 and all(metrics):
        return [
            {
                "layout": "stats",
                "title": title,
                "eyebrow": "",
                "subtitle": subtitle,
                "notes": notes,
                "stats": [{"value": value, "label": label} for value, label in metrics if value and label],
            }
        ]

    # 2-4 "label：body" items become a cards slide.
    if 2 <= len(items) <= 4:
        cards: list[dict[str, str]] = []
        for item in items:
            match = re.match(r"^(.{1,18}?)[：:]\s*(.+)$", item)
            if match and match.group(2).strip():
                cards.append({"title": match.group(1).strip(), "body": match.group(2).strip()})
        if len(cards) == len(items):
            return [
                {
                    "layout": "cards",
                    "title": title,
                    "eyebrow": "",
                    "subtitle": subtitle,
                    "notes": notes,
                    "cards": cards,
                }
            ]

    slides: list[dict[str, Any]] = []
    chunk_size = 6
    for index in range(0, len(items), chunk_size):
        chunk = items[index : index + chunk_size]
        slides.append(
            {
                "layout": "bullets",
                "title": title if index == 0 else title + "（续）",
                "eyebrow": "",
                "subtitle": subtitle if index == 0 else "",
                "notes": notes if index == 0 else "",
                "bullets": chunk,
            }
        )
    return slides


def outline_deck(
    source_text: str,
    *,
    theme: str = "ink",
    audience: str = "",
    author: str = "",
    slide_count: int | None = None,
) -> dict[str, Any]:
    """Convert a Markdown outline/article into a designed deck without any LLM."""

    raw = (source_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise DeckError("请输入大纲或正文，或配置模型后直接输入一个主题。")
    lines = raw.split("\n")
    title: str | None = None
    preface: list[str] = []
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    in_fence = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            heading_text = _clean_inline(heading.group(2))
            if level == 1 and title is None and not sections and current is None:
                title = heading_text
                continue
            current = {"heading": heading_text, "bullets": [], "paragraphs": [], "quote_lines": []}
            sections.append(current)
            continue
        bullet = _BULLET_RE.match(line)
        quote = _QUOTE_RE.match(line)
        if current is None:
            if bullet:
                current = {"heading": "", "bullets": [], "paragraphs": [], "quote_lines": []}
                sections.append(current)
                current["bullets"].append(_clean_inline(bullet.group(2)))
            elif quote:
                current = {"heading": "", "bullets": [], "paragraphs": [], "quote_lines": []}
                sections.append(current)
                current["quote_lines"].append(_clean_inline(quote.group(1), strip_dash=False))
            else:
                preface.append(_clean_inline(stripped))
            continue
        if bullet:
            current["bullets"].append(_clean_inline(bullet.group(2)))
        elif quote:
            current["quote_lines"].append(_clean_inline(quote.group(1), strip_dash=False))
        elif stripped.startswith("|") and stripped.endswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if cells and all(set(cell) <= set("-: ") for cell in cells):
                continue
            meaningful = [_clean_inline(cell) for cell in cells if cell.strip()]
            if meaningful:
                current["paragraphs"].append(" · ".join(meaningful))
        else:
            current["paragraphs"].append(_clean_inline(stripped))

    # Leading paragraph(s) before the first section usually hold the subtitle.
    subtitle = ""
    if preface:
        if len(preface[0]) <= 120:
            subtitle = preface.pop(0)
        else:
            sentences = _sentence_split(preface[0])
            if sentences:
                subtitle = _clip(sentences[0], 110)
                rest = " ".join(sentences[1:]).strip()
                if rest:
                    preface.insert(0, rest)

    if title is None:
        if preface:
            title = _clip(preface.pop(0), 56).rstrip("。；;，,")
        elif sections and sections[0]["heading"]:
            title = sections[0]["heading"]
            sections.pop(0)
        else:
            raise DeckError("没有找到可用的标题或内容。")
    if not sections and preface:
        # Plain article without Markdown headings: one paragraph → one slide.
        for paragraph in preface:
            sentences = _sentence_split(paragraph)
            if len(sentences) >= 2:
                heading_text = _clip(sentences[0].rstrip("。！？!?；;，,"), 28)
                paragraph_bullets = sentences[1:]
            else:
                heading_text = "要点"
                paragraph_bullets = [paragraph]
            sections.append(
                {
                    "heading": heading_text,
                    "bullets": [],
                    "paragraphs": paragraph_bullets,
                    "quote_lines": [],
                }
            )
    elif sections and preface:
        intro_items = _paragraphs_to_bullets(preface, limit=6)
        if intro_items:
            sections.insert(
                0,
                {"heading": "导读", "bullets": intro_items, "paragraphs": [], "quote_lines": []},
            )

    if not sections:
        raise DeckError("离线排版需要更完整的大纲：至少包含一个标题和若干要点；配置模型后可以直接输入一个主题生成。")

    slides: list[dict[str, Any]] = []
    for section in sections:
        heading = section["heading"] or "要点"
        bullets = section["bullets"]
        paragraphs = section["paragraphs"]
        quote_lines = section["quote_lines"]

        if quote_lines and not bullets:
            attribution = ""
            maybe_attr = re.match(r"^(?:—|–|--|-|——)\s*(.+)$", quote_lines[-1])
            if maybe_attr and len(quote_lines) > 1:
                attribution = maybe_attr.group(1)
                quote_lines = quote_lines[:-1]
            slides.append(
                {
                    "layout": "quote",
                    "title": heading,
                    "eyebrow": "",
                    "subtitle": "",
                    "notes": " ".join(paragraphs)[:800],
                    "quote": " ".join(quote_lines),
                    "attribution": attribution,
                }
            )
            continue

        if bullets:
            notes = " ".join(paragraphs)[:900]
            sub = paragraphs[0] if len(paragraphs) == 1 and len(paragraphs[0]) <= 100 else ""
            slides.extend(_slides_from_items(heading, bullets, subtitle=sub, notes=notes))
            continue

        if paragraphs:
            items = _paragraphs_to_bullets(paragraphs)
            slides.extend(_slides_from_items(heading, items, notes=" ".join(paragraphs)[:900]))
            continue

        slides.append(
            {
                "layout": "section",
                "title": _clip(heading, 60),
                "eyebrow": "",
                "subtitle": "",
                "notes": "",
            }
        )

    if not slides:
        raise DeckError("没有从内容里解析出任何要点。")

    eyebrow = f"{audience.strip()} · 专题分享" if audience.strip() else "专题分享"
    raw_deck = {
        "title": title,
        "subtitle": subtitle,
        "eyebrow": eyebrow,
        "author": author.strip(),
        "slides": [
            {
                "layout": "cover",
                "title": title,
                "subtitle": subtitle,
                "eyebrow": eyebrow,
                "notes": "",
            },
            *slides,
            {
                "layout": "closing",
                "title": "谢谢",
                "subtitle": "Q&A · 欢迎交流",
                "eyebrow": "THANK YOU",
                "notes": "",
            },
        ],
    }
    deck = normalize_deck(raw_deck, theme=theme, author=author, eyebrow=eyebrow)
    deck["meta"]["mode"] = "outline"
    deck["meta"]["slides_requested"] = slide_count
    return deck


# ---------------------------------------------------------------------------
# LLM deck generation
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """你是一位顶级的演示文稿策划师和信息设计师。请把用户给的材料变成一份可以直接排版的演示文稿 JSON。

只输出一个 JSON 对象，不要 Markdown 代码块，不要解释。结构：
{
  "title": "整份演示的标题",
  "subtitle": "一句副标题",
  "eyebrow": "封面眉题，可留空",
  "slides": [ ... ]
}

每页必须有 "layout" 和 "title"（quote 页也请给 title，可为空）。可用版式及字段：
- cover: title, subtitle, eyebrow
- section: title, subtitle, number（可选）
- bullets: title, bullets（2-6 条短句，每条 ≤ 38 字）, eyebrow（可选）, subtitle（可选）
- cards: title, cards（2-4 项，每项 {"title","body"}，title ≤ 12 字，body ≤ 60 字）, subtitle（可选）
- stats: title, stats（2-3 项，每项 {"value","label"}，value 如 "87%" / "3.2x" / "¥1.2亿"）, subtitle（可选）
- quote: title（简短主题）, quote, attribution
- timeline: title, timeline（3-5 项，每项 {"label","title","body"}）, subtitle（可选）
- closing: title, subtitle

硬性要求：
1. 第一页必须是 cover，最后一页必须是 closing。
2. 页数约 {slide_count} 页（含封面、封底）。至少使用 3 种版式，避免全是 bullets。
3. 中文为主，专有名词可保留英文；每页只讲一个观点，标题短而有力。
4. 只基于材料。材料里没有的数字、引语、人名不要编。若用户只给了主题，可以搭建合理框架和通用观点，但不要伪造统计数据。
5. 每页写 "notes"（演讲备注，40-100 字，像真的在台上说的话）。
6. 不要空话套话（如“让我们一起开启新篇章”），像顶级产品发布会或咨询报告一样克制、具体。
7. 输出必须能被 JSON.parse 解析；字符串内使用中文引号「」或“”，不要出现未转义的英文双引号。"""


def _provider_messages(content: str, *, slide_count: int, audience: str, author: str) -> list[dict[str, str]]:
    trimmed = content[:28000]
    if len(content) > len(trimmed):
        trimmed += "\n\n[内容过长，已截取前 28000 字]"
    system = _SYSTEM_PROMPT.replace("{slide_count}", str(slide_count))
    extra = []
    if audience.strip():
        extra.append(f"目标受众：{audience.strip()}")
    if author.strip():
        extra.append(f"署名：{author.strip()}")
    user_text = "\n".join(
        [
            *extra,
            f"目标页数：{slide_count}",
            "以下是用户提供的主题或材料：",
            "-----",
            trimmed,
            "-----",
            "记住：只输出 JSON 对象。",
        ]
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user_text}]


def build_deck(
    content: str,
    *,
    provider: Provider | None = None,
    theme: str = "ink",
    slide_count: int = 8,
    audience: str = "",
    author: str = "",
) -> dict[str, Any]:
    """Generate a deck via a model, falling back to outline layout when possible."""

    content = (content or "").strip()
    if not content:
        raise DeckError("请输入要转成演示文稿的内容或主题。")
    try:
        slide_count = max(3, min(20, int(slide_count)))
    except (TypeError, ValueError):
        slide_count = 8

    if provider is None:
        return outline_deck(content, theme=theme, audience=audience, author=author, slide_count=slide_count)

    warnings: list[str] = []
    try:
        raw = chat_json(
            _provider_messages(content, slide_count=slide_count, audience=audience, author=author),
            provider,
            temperature=0.55,
            max_tokens=6500,
        )
        deck = normalize_deck(raw, theme=theme, author=author)
        if not deck.get("eyebrow"):
            deck["eyebrow"] = audience.strip() + " · 专题分享" if audience.strip() else ""
        cover = deck["slides"][0]
        if not cover.get("eyebrow"):
            cover["eyebrow"] = deck.get("eyebrow", "")
        if audience.strip():
            deck["meta"]["audience"] = audience.strip()
        deck["meta"]["mode"] = "ai"
        deck["meta"]["model"] = provider.model
        deck["meta"]["slides_requested"] = slide_count
        return deck
    except (LLMError, DeckError) as exc:
        warnings.append(f"AI 生成未完成（{exc}）。已尝试按大纲离线排版。")

    try:
        fallback = outline_deck(content, theme=theme, audience=audience, author=author, slide_count=slide_count)
    except DeckError as exc:
        raise DeckError("AI 生成失败，且离线排版也无法解析内容：" + str(exc)) from exc
    fallback["meta"]["warnings"] = warnings
    return fallback
