"""Render a deck to an editable, native PowerPoint file (python-pptx)."""

from __future__ import annotations

import io
import math
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .themes import get_theme, mix


SW = 13.333333
SH = 7.5
MX = 0.92
CW = SW - MX * 2


def _rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value.strip().lstrip("#"))


def _pt(px: float) -> float:
    """Convert a 1280×720 CSS pixel measure to PowerPoint points."""

    return round(px * 0.75, 1)


def _fit(text: str, bands: list[tuple[int, float]], default: float) -> float:
    length = len((text or "").strip())
    for cutoff, size in bands:
        if length <= cutoff:
            return size
    return default


def _apply_font(run, *, size: float, color: str, latin: str, ea: str, bold: bool = False,
                italic: bool = False, spacing: float | None = None) -> None:
    font = run.font
    font.size = Pt(size)
    font.bold = bold
    font.italic = italic
    font.name = latin
    font.color.rgb = _rgb(color)
    rpr = run._r.get_or_add_rPr()
    ea_el = rpr.find(qn("a:ea"))
    if ea_el is None:
        ea_el = rpr.makeelement(qn("a:ea"), {})
        rpr.append(ea_el)
    ea_el.set("typeface", ea)
    if spacing is not None:
        rpr.set("spc", str(int(spacing * 100)))


def _text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    value: Any,
    *,
    size: float,
    color: str,
    latin: str,
    ea: str,
    bold: bool = False,
    italic: bool = False,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    line_spacing: float = 1.18,
    spacing: float | None = None,
    name: str = "Text",
):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.name = name
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    text = "" if value is None else str(value)
    lines = text.split("\n") or [""]
    for index, line in enumerate(lines):
        paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        paragraph.alignment = align
        paragraph.line_spacing = line_spacing
        paragraph.space_before = Pt(0)
        paragraph.space_after = Pt(0)
        run = paragraph.add_run()
        run.text = line
        _apply_font(run, size=size, color=color, latin=latin, ea=ea, bold=bold, italic=italic, spacing=spacing)
    return box


def _shape(slide, shape_type, x: float, y: float, w: float, h: float, *,
           fill: str | None = None, line: str | None = None, line_width: float = 0.75,
           radius: float | None = None, name: str | None = None, alpha: float | None = None):
    shape = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        shape.name = name
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = _rgb(fill)
        if alpha is not None:
            srgb = shape.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
            if srgb is not None:
                alpha_el = srgb.makeelement(qn("a:alpha"), {"val": str(int(alpha * 100000))})
                srgb.append(alpha_el)
    else:
        shape.fill.background()
    if line:
        shape.line.color.rgb = _rgb(line)
        shape.line.width = Pt(line_width)
    else:
        shape.line.fill.background()
    try:
        shape.shadow.inherit = False
    except Exception:
        pass
    if radius is not None and shape_type == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            shape.adjustments[0] = radius
        except Exception:
            pass
    return shape


def _rect(slide, x, y, w, h, fill, *, radius=None, line=None, line_width=0.75, name="Shape"):
    return _shape(
        slide,
        MSO_SHAPE.ROUNDED_RECTANGLE if radius is not None else MSO_SHAPE.RECTANGLE,
        x, y, w, h, fill=fill, line=line, line_width=line_width, radius=radius, name=name,
    )


def _oval(slide, x, y, w, h, fill, *, line=None, line_width=0.75, name="Decoration"):
    return _shape(slide, MSO_SHAPE.OVAL, x, y, w, h, fill=fill, line=line, line_width=line_width, name=name)


def _set_bg(slide, color: str) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(color)


def _new_slide(prs, theme):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(slide, theme["bg"])
    return slide


def _fonts(theme, heading: bool = False):
    if heading:
        return theme["head_latin"], theme["head_ea"]
    return theme["body_pptx"], theme["body_pptx"]


def _folio(slide, theme, index: int, total: int, *, on_dark: bool = False) -> None:
    color = mix(theme["on_accent"], theme["accent"], 0.46) if on_dark else theme["muted"]
    latin, ea = _fonts(theme)
    _text(
        slide, SW - MX - 1.2, SH - 0.36, 1.2, 0.22, f"{index + 1:02d}  /  {total:02d}",
        size=7.5, color=color, latin=latin, ea=ea, align=PP_ALIGN.RIGHT, spacing=0.6,
        name="Folio",
    )


def _eyebrow(slide, theme, value: str, x: float, y: float, *, color: str | None = None,
             width: float = 7.5) -> None:
    value = (value or "").strip()
    if not value:
        return
    latin, ea = _fonts(theme)
    accent = color or theme["accent"]
    _rect(slide, x, y + 0.11, 0.28, 0.022, accent, name="Eyebrow rule")
    _text(
        slide, x + 0.4, y, width, 0.28, value.upper(),
        size=8.6, color=accent, latin=latin, ea=ea, bold=True, spacing=1.25,
        name="Eyebrow",
    )


def _content_header(slide, theme, data: dict[str, Any], *, accent_head: bool = False) -> float:
    latin, ea = _fonts(theme)
    head_latin, head_ea = _fonts(theme, heading=True)
    title = str(data.get("title") or "").strip()
    eyebrow = str(data.get("eyebrow") or "").strip()
    subtitle = str(data.get("subtitle") or "").strip()
    if eyebrow:
        _eyebrow(slide, theme, eyebrow, MX, 0.48)
    size = _fit(title, [(12, 42), (18, 38), (26, 34)], 29)
    title_y = 0.88 if eyebrow else 0.64
    _text(
        slide, MX, title_y, CW, 0.86, title,
        size=size, color=theme["ink"], latin=head_latin, ea=head_ea, bold=True,
        line_spacing=1.08, name="Slide title",
    )
    if subtitle:
        _text(
            slide, MX, title_y + 0.86, CW * 0.9, 0.42, subtitle,
            size=13.2, color=theme["muted"], latin=latin, ea=ea, name="Slide subtitle",
        )
        return title_y + 1.44
    return title_y + 1.06


def _notes(slide, data: dict[str, Any]) -> None:
    notes = str(data.get("notes") or "").strip()
    if notes:
        slide.notes_slide.notes_text_frame.text = notes


def _render_cover(slide, theme, data, deck, total):
    _set_bg(slide, theme["bg"])
    _oval(slide, 9.15, -2.25, 5.7, 5.7, mix(theme["accent"], theme["bg"], 0.80), name="Orb 1")
    _oval(slide, 10.35, 4.9, 3.8, 3.8, mix(theme["accent2"], theme["bg"], 0.83), name="Orb 2")
    _oval(slide, 9.75, 0.05, 1.1, 1.1, None, line=mix(theme["accent"], theme["bg"], 0.42), line_width=1.0, name="Ring")
    latin, ea = _fonts(theme)
    hl, he = _fonts(theme, heading=True)
    eyebrow = str(data.get("eyebrow") or deck.get("eyebrow") or "PRESENTATION").strip()
    _oval(slide, 0.95, 0.68, 0.08, 0.08, theme["accent"], name="Eyebrow dot")
    _text(slide, 1.16, 0.57, 8.0, 0.28, eyebrow.upper(), size=8.8, color=theme["accent"],
          latin=latin, ea=ea, bold=True, spacing=1.4, name="Cover eyebrow")
    _text(slide, SW - 2.6, 0.57, 1.7, 0.25, f"{total:02d} SLIDES", size=7.6, color=theme["muted"],
          latin=latin, ea=ea, align=PP_ALIGN.RIGHT, spacing=1.4, name="Cover edition")

    title = str(data.get("title") or deck.get("title") or "未命名演示").strip()
    size = _fit(title, [(8, 84), (13, 73.5), (18, 64.5), (24, 55.5), (32, 48)], 40.5)
    _text(slide, 0.95, 1.72, 11.4, 2.62, title, size=size, color=theme["ink"],
          latin=hl, ea=he, bold=True, line_spacing=1.05, anchor=MSO_ANCHOR.MIDDLE, name="Cover title")
    subtitle = str(data.get("subtitle") or deck.get("subtitle") or "").strip()
    if subtitle:
        _text(slide, 0.97, 4.48, 9.5, 0.95, subtitle, size=18.0, color=theme["muted"],
              latin=latin, ea=ea, line_spacing=1.35, name="Cover subtitle")
    _rect(slide, 0.96, SH - 0.72, 11.42, 0.012, mix(theme["line"], theme["bg"], 0.05), name="Footer rule")
    author = str(deck.get("author") or "").strip() or "OFFICEAI · SLIDELOOM"
    _text(slide, 0.96, SH - 0.55, 5.6, 0.25, author, size=8.6, color=theme["muted"],
          latin=latin, ea=ea, bold=True, spacing=0.9, name="Cover author")
    _text(slide, SW - 5.4, SH - 0.53, 4.45, 0.22, "SLIDELOOM · AI PRESENTATION STUDIO",
          size=7.0, color=theme["muted"], latin=latin, ea=ea, align=PP_ALIGN.RIGHT, spacing=1.1,
          name="Cover product")


def _render_section(slide, theme, data, index, total):
    _set_bg(slide, theme["accent"])
    _oval(slide, -1.8, 4.2, 6.4, 6.4, mix(theme["on_accent"], theme["accent"], 0.12), name="Section glow")
    hl, he = _fonts(theme, heading=True)
    latin, ea = _fonts(theme)
    number = str(data.get("number") or f"{index:02d}").strip()
    _text(slide, 8.15, 3.55, 5.25, 4.15, number, size=235, color=mix(theme["on_accent"], theme["accent"], 0.86),
          latin=hl, ea=he, bold=True, align=PP_ALIGN.RIGHT, line_spacing=0.85, name="Section number")
    _eyebrow(slide, theme, str(data.get("eyebrow") or f"SECTION {number}"), 0.98, 0.86,
             color=theme["on_accent"], width=8.0)
    title = str(data.get("title") or "章节").strip()
    size = _fit(title, [(10, 78), (16, 69), (22, 60), (30, 51)], 42)
    _text(slide, 0.98, 2.02, 10.1, 2.35, title, size=size, color=theme["on_accent"],
          latin=hl, ea=he, bold=True, line_spacing=1.07, anchor=MSO_ANCHOR.MIDDLE, name="Section title")
    subtitle = str(data.get("subtitle") or "").strip()
    if subtitle:
        _text(slide, 1.0, 4.62, 8.2, 1.1, subtitle, size=17.0,
              color=mix(theme["on_accent"], theme["accent"], 0.18), latin=latin, ea=ea,
              line_spacing=1.3, name="Section subtitle")
    _folio(slide, theme, index, total, on_dark=True)


def _render_bullets(slide, theme, data, index, total):
    top = _content_header(slide, theme, data)
    _oval(slide, 10.45, -1.8, 4.7, 4.7, mix(theme["accent"], theme["bg"], 0.91), name="Soft orb")
    bullets = [str(item) for item in (data.get("bullets") or [])]
    latin, ea = _fonts(theme)
    hl, he = _fonts(theme, heading=True)
    n = max(1, len(bullets))
    start = top + 0.28
    bottom = SH - 0.55
    row_h = max(0.55, (bottom - start) / n)
    if n >= 5:
        body_size = 17.0
    elif n <= 2:
        body_size = 24.0
    else:
        body_size = 21.0
    longest = max((len(item) for item in bullets), default=0)
    if longest > 42:
        body_size -= 2.0
    if longest > 70:
        body_size -= 2.0
    for position, item in enumerate(bullets):
        y = start + position * row_h
        if position > 0:
            _rect(slide, MX, y, CW, 0.009, theme["line"], name="Bullet separator")
        _text(slide, MX, y, 0.5, row_h, f"{position + 1:02d}", size=11.0 if n < 5 else 9.5,
              color=theme["accent"], latin=hl, ea=he, bold=True, anchor=MSO_ANCHOR.MIDDLE,
              name="Bullet number")
        _text(slide, MX + 0.52, y + 0.02, CW - 0.58, row_h - 0.04, item, size=body_size,
              color=theme["ink"], latin=latin, ea=ea, line_spacing=1.22,
              anchor=MSO_ANCHOR.MIDDLE, name="Bullet")
    _folio(slide, theme, index, total)


def _render_cards(slide, theme, data, index, total):
    top = _content_header(slide, theme, data)
    _oval(slide, 10.45, -1.8, 4.7, 4.7, mix(theme["accent"], theme["bg"], 0.91), name="Soft orb")
    cards = data.get("cards") or []
    n = max(1, len(cards))
    gap = 0.22
    start_y = top + 0.24
    bottom = SH - 0.55
    card_h = bottom - start_y
    card_w = (CW - gap * (n - 1)) / n
    title_size = {2: 23.0, 3: 20.0, 4: 17.2}.get(n, 18.0)
    body_size = {2: 15.0, 3: 13.2, 4: 11.8}.get(n, 12.5)
    latin, ea = _fonts(theme)
    hl, he = _fonts(theme, heading=True)
    for position, card in enumerate(cards):
        x = MX + position * (card_w + gap)
        _rect(slide, x, start_y, card_w, card_h, theme["card"], radius=0.06,
              line=theme["line"], line_width=0.8, name="Card")
        _rect(slide, x + 0.28, start_y + 0.34, 0.36, 0.045, theme["accent"], name="Card mark")
        _text(slide, x + card_w - 0.65, start_y + 0.28, 0.38, 0.22, f"{position + 1:02d}",
              size=7.5, color=theme["muted"], latin=latin, ea=ea, bold=True,
              align=PP_ALIGN.RIGHT, spacing=1.2, name="Card index")
        _text(slide, x + 0.28, start_y + 0.68, card_w - 0.52, 0.95, card.get("title") or "",
              size=title_size, color=theme["ink"], latin=hl, ea=he, bold=True,
              line_spacing=1.14, name="Card title")
        if card.get("body"):
            _text(slide, x + 0.28, start_y + 1.62, card_w - 0.52, card_h - 1.85, card.get("body") or "",
                  size=body_size, color=theme["muted"], latin=latin, ea=ea, line_spacing=1.3,
                  name="Card body")
    _folio(slide, theme, index, total)


def _render_stats(slide, theme, data, index, total):
    top = _content_header(slide, theme, data)
    _oval(slide, 10.45, -1.8, 4.7, 4.7, mix(theme["accent"], theme["bg"], 0.91), name="Soft orb")
    stats = data.get("stats") or []
    n = max(1, len(stats))
    gap = 0.22
    start_y = top + 0.34
    bottom = SH - 0.65
    stat_h = min(3.35, bottom - start_y)
    stat_w = (CW - gap * (n - 1)) / n
    latin, ea = _fonts(theme)
    hl, he = _fonts(theme, heading=True)
    accents = [theme["accent"], theme["accent2"], theme["muted"]]
    for position, stat in enumerate(stats):
        x = MX + position * (stat_w + gap)
        _rect(slide, x, start_y, stat_w, stat_h, theme["soft"], radius=0.06, name="Stat block")
        _rect(slide, x, start_y, 0.055, stat_h, accents[position % 3], name="Stat accent")
        value = str(stat.get("value") or "")
        value_size = _fit(value, [(3, 82), (5, 68), (7, 54)], 42)
        _text(slide, x + 0.36, start_y + 0.28, stat_w - 0.55, 1.25, value, size=value_size,
              color=accents[position % 3], latin=hl, ea=he, bold=True, line_spacing=1.0,
              anchor=MSO_ANCHOR.MIDDLE, name="Stat value")
        _text(slide, x + 0.36, start_y + 1.62, stat_w - 0.55, stat_h - 1.8, stat.get("label") or "",
              size=13.5, color=theme["muted"], latin=latin, ea=ea, line_spacing=1.3,
              name="Stat label")
    _folio(slide, theme, index, total)


def _render_quote(slide, theme, data, index, total):
    _set_bg(slide, theme["soft"])
    _oval(slide, 9.7, 4.15, 5.7, 5.7, mix(theme["accent2"], theme["soft"], 0.86), name="Quote glow")
    hl, he = _fonts(theme, heading=True)
    latin, ea = _fonts(theme)
    title = str(data.get("title") or data.get("eyebrow") or "IN THEIR WORDS").strip()
    _eyebrow(slide, theme, title, 1.02, 0.72)
    _text(slide, 0.98, 1.12, 2.1, 1.5, "“", size=115, color=theme["accent"], latin="Georgia", ea="Georgia",
          bold=True, line_spacing=0.8, name="Quote mark")
    quote = str(data.get("quote") or "").strip()
    size = 34.5 if len(quote) <= 70 else (30.0 if len(quote) <= 120 else 26.0)
    _text(slide, 1.12, 2.12, 10.9, 2.95, quote, size=size, color=theme["ink"], latin=hl, ea=he,
          bold=True, line_spacing=1.34, anchor=MSO_ANCHOR.MIDDLE, name="Quote text")
    attribution = str(data.get("attribution") or "").strip()
    if attribution:
        _text(slide, 1.13, 5.46, 9.6, 0.4, "— " + attribution, size=13.5, color=theme["muted"],
              latin=latin, ea=ea, name="Quote attribution")
    _folio(slide, theme, index, total)


def _render_timeline(slide, theme, data, index, total):
    top = _content_header(slide, theme, data)
    _oval(slide, 10.45, -1.8, 4.7, 4.7, mix(theme["accent"], theme["bg"], 0.91), name="Soft orb")
    steps = data.get("timeline") or []
    n = max(1, len(steps))
    gap = 0.22
    start_y = top + 0.38
    step_w = (CW - gap * (n - 1)) / n
    line_y = start_y + 0.18
    _rect(slide, MX, line_y, CW, 0.011, theme["line"], name="Timeline line")
    latin, ea = _fonts(theme)
    hl, he = _fonts(theme, heading=True)
    label_size = 8.6 if n >= 4 else 9.2
    step_title_size = {2: 20.0, 3: 18.0, 4: 15.6, 5: 14.0}.get(n, 16.0)
    body_size = {2: 14.0, 3: 12.6, 4: 11.4, 5: 10.6}.get(n, 11.5)
    for position, step in enumerate(steps):
        x = MX + position * (step_w + gap)
        dot = _oval(slide, x, start_y, 0.38, 0.38, theme["bg"], line=theme["accent"], line_width=1.5,
                    name="Timeline dot")
        tf = dot.text_frame
        tf.clear()
        tf.margin_left = 0
        tf.margin_right = 0
        tf.margin_top = 0
        tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = f"{position + 1:02d}"
        _apply_font(run, size=7.5, color=theme["accent"], latin=latin, ea=ea, bold=True)
        body_y = start_y + 0.82
        _text(slide, x, body_y, step_w - 0.08, 0.25, str(step.get("label") or "").upper(),
              size=label_size, color=theme["accent"], latin=latin, ea=ea, bold=True, spacing=1.0,
              name="Timeline label")
        _text(slide, x, body_y + 0.32, step_w - 0.08, 0.72, step.get("title") or "",
              size=step_title_size, color=theme["ink"], latin=hl, ea=he, bold=True,
              line_spacing=1.12, name="Timeline title")
        if step.get("body"):
            _text(slide, x, body_y + 1.12, step_w - 0.1, 2.5, step.get("body") or "",
                  size=body_size, color=theme["muted"], latin=latin, ea=ea, line_spacing=1.3,
                  name="Timeline body")
    _folio(slide, theme, index, total)


def _render_closing(slide, theme, data, deck, total):
    _set_bg(slide, theme["deep"])
    _oval(slide, 9.7, -2.1, 5.7, 5.7, mix(theme["accent"], theme["deep"], 0.78), name="Closing orb 1")
    _oval(slide, 10.4, 4.8, 3.9, 3.9, mix(theme["accent2"], theme["deep"], 0.80), name="Closing orb 2")
    hl, he = _fonts(theme, heading=True)
    latin, ea = _fonts(theme)
    eyebrow = str(data.get("eyebrow") or "THANK YOU").strip()
    _eyebrow(slide, theme, eyebrow, 0.98, 2.22, color=theme["accent"])
    title = str(data.get("title") or "谢谢").strip()
    size = 99.0 if len(title) <= 4 else _fit(title, [(8, 72), (14, 58)], 46)
    _text(slide, 0.98, 2.6, 10.8, 1.62, title, size=size, color=theme["on_deep"],
          latin=hl, ea=he, bold=True, line_spacing=1.0, name="Closing title")
    subtitle = str(data.get("subtitle") or "").strip()
    if subtitle:
        _text(slide, 1.0, 4.46, 9.2, 0.55, subtitle, size=18.0,
              color=mix(theme["on_deep"], theme["deep"], 0.18), latin=latin, ea=ea,
              name="Closing subtitle")
    _rect(slide, 1.0, 5.3, 0.62, 0.032, theme["accent"], name="Closing rule")


def render_pptx(deck: dict[str, Any]) -> bytes:
    """Render ``deck`` and return the .pptx binary."""

    theme = get_theme(deck.get("theme"))
    slides = deck.get("slides") or []
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    prs.core_properties.title = str(deck.get("title") or "SlideLoom 演示")
    prs.core_properties.author = str(deck.get("author") or "OfficeAI SlideLoom")
    prs.core_properties.subject = "AI-generated presentation"
    prs.core_properties.comments = "Generated locally by OfficeAI Studio · SlideLoom"

    total = len(slides)
    for index, data in enumerate(slides):
        slide = _new_slide(prs, theme)
        layout = data.get("layout") or "bullets"
        if layout == "cover":
            _render_cover(slide, theme, data, deck, total)
        elif layout == "section":
            _render_section(slide, theme, data, index, total)
        elif layout == "bullets":
            _render_bullets(slide, theme, data, index, total)
        elif layout == "cards":
            _render_cards(slide, theme, data, index, total)
        elif layout == "stats":
            _render_stats(slide, theme, data, index, total)
        elif layout == "quote":
            _render_quote(slide, theme, data, index, total)
        elif layout == "timeline":
            _render_timeline(slide, theme, data, index, total)
        elif layout == "closing":
            _render_closing(slide, theme, data, deck, total)
        else:
            _content_header(slide, theme, data)
            _folio(slide, theme, index, total)
        _notes(slide, data)

    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()
