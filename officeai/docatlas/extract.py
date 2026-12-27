"""Extract readable text from the document types people actually have."""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ExtractionError(ValueError):
    """A file could not be read as a supported text document."""


@dataclass
class ExtractedDocument:
    title: str
    file_type: str
    pages: list[tuple[str, str]]
    pages_total: int = 0


SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md", ".markdown", ".html", ".htm",
    ".csv", ".tsv", ".json", ".jsonl", ".log", ".rst", ".yml", ".yaml", ".xml",
}


def _decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "gb18030", "big5", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return html.unescape(text)


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _clean_markdown(text: str) -> str:
    """Keep the words, drop syntax that gets in the way of retrieval snippets."""

    value = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    value = re.sub(r"^\s*[-*+•]\s+", "", value, flags=re.MULTILINE)
    value = value.replace("**", "").replace("__", "").replace("`", "")
    value = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    return value


def _markdown_sections(text: str) -> tuple[str | None, list[tuple[str, str]]]:
    """Split a Markdown document at headings so citations point at sections."""

    lines = text.splitlines()
    title: str | None = None
    sections: list[dict[str, Any]] = []
    preface: list[str] = []
    current: dict[str, Any] | None = None
    for line in lines:
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading:
            level = len(heading.group(1))
            heading_text = heading.group(2).strip()
            if level == 1 and title is None:
                title = heading_text
                continue
            current = {"heading": heading_text, "lines": []}
            sections.append(current)
        elif current is not None:
            current["lines"].append(line)
        elif line.strip():
            preface.append(line)

    pages: list[tuple[str, str]] = []
    preface_text = _clean_text("\n".join(preface))
    if preface_text:
        pages.append(("概述", _clean_markdown(preface_text)))
    for section in sections:
        heading = _clean_markdown(section["heading"]).strip() or "正文"
        body = _clean_markdown(_clean_text("\n".join(section["lines"])))
        full = (heading + "\n\n" + body).strip()
        if full:
            pages.append((heading[:80], full))
    return title, pages


def _title_from_name(filename: str) -> str:
    stem = Path(filename).stem.strip() or "未命名文档"
    return stem[:120]


def _extract_pdf(data: bytes, title: str, filename: str) -> ExtractedDocument:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency declared in pyproject
        raise ExtractionError("读取 PDF 需要 pypdf：pip install pypdf") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(f"PDF 解析失败：{exc}") from exc
    pages: list[tuple[str, str]] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        text = _clean_text(text)
        if text:
            pages.append((f"第 {number} 页", text))
    if not pages:
        raise ExtractionError("这份 PDF 没有可提取的文本（可能是扫描件）。")
    return ExtractedDocument(title=title, file_type="pdf", pages=pages, pages_total=len(reader.pages))


def _extract_docx(data: bytes, title: str, filename: str) -> ExtractedDocument:
    try:
        from docx import Document
    except ImportError as exc:
        raise ExtractionError("读取 DOCX 需要 python-docx：pip install python-docx") from exc
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(f"DOCX 解析失败：{exc}") from exc
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    text = _clean_text("\n".join(parts))
    if not text:
        raise ExtractionError("这份 DOCX 没有可用文字。")
    return ExtractedDocument(title=title, file_type="docx", pages=[("", text)], pages_total=1)


def _extract_pptx(data: bytes, title: str, filename: str) -> ExtractedDocument:
    try:
        from pptx import Presentation
    except Exception as exc:
        raise ExtractionError(f"读取 PPTX 失败：{exc}") from exc
    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(f"PPTX 解析失败：{exc}") from exc
    pages: list[tuple[str, str]] = []
    for number, slide in enumerate(presentation.slides, start=1):
        lines: list[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                text = shape.text_frame.text.strip()
                if text:
                    lines.append(text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                    if any(cells):
                        lines.append(" | ".join(cells))
        text = _clean_text("\n".join(lines))
        if text:
            pages.append((f"第 {number} 张幻灯片", text))
    if not pages:
        raise ExtractionError("这份 PPTX 里没有可提取的文字。")
    return ExtractedDocument(title=title, file_type="pptx", pages=pages, pages_total=len(presentation.slides))


def _extract_xlsx(data: bytes, title: str, filename: str) -> ExtractedDocument:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ExtractionError("读取 XLSX 需要 openpyxl：pip install openpyxl") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ExtractionError(f"XLSX 解析失败：{exc}") from exc
    pages: list[tuple[str, str]] = []
    try:
        for sheet in workbook.worksheets:
            rows: list[str] = []
            for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if not any(value is not None and str(value).strip() for value in row):
                    continue
                values = ["" if value is None else str(value).strip() for value in row]
                rows.append(" | ".join(values))
                if row_index > 5000 or len("\n".join(rows)) > 120_000:
                    break
            if rows:
                pages.append((f"工作表「{sheet.title}」", _clean_text("\n".join(rows))))
    finally:
        workbook.close()
    if not pages:
        raise ExtractionError("这份 XLSX 里没有可提取的内容。")
    return ExtractedDocument(title=title, file_type="xlsx", pages=pages, pages_total=len(pages))


def extract_document(filename: str, data: bytes) -> ExtractedDocument:
    """Extract text from bytes, preserving a human-meaningful location label."""

    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ExtractionError(
            f"暂不支持 {suffix or '该格式'}。支持 PDF、DOCX、PPTX、XLSX、TXT、Markdown、HTML、CSV、JSON 等。"
        )
    if not data:
        raise ExtractionError("文件是空的。")
    title = _title_from_name(filename)
    if suffix == ".pdf":
        return _extract_pdf(data, title, filename)
    if suffix == ".docx":
        return _extract_docx(data, title, filename)
    if suffix == ".pptx":
        return _extract_pptx(data, title, filename)
    if suffix == ".xlsx":
        return _extract_xlsx(data, title, filename)

    text = _decode_text(data)
    if suffix in (".html", ".htm", ".xml"):
        text = _strip_html(text)
    text = _clean_text(text)
    if not text:
        raise ExtractionError("文件里没有可提取的文字。")
    if suffix in (".md", ".markdown"):
        markdown_title, pages = _markdown_sections(text)
        if not pages:
            raise ExtractionError("文件里没有可提取的文字。")
        if markdown_title:
            title = re.sub(r"\s+", " ", markdown_title).strip()[:120] or title
        return ExtractedDocument(title=title, file_type=suffix.lstrip("."), pages=pages, pages_total=1)
    return ExtractedDocument(title=title, file_type=suffix.lstrip("."), pages=[("", text)], pages_total=1)
