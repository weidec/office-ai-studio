"""Persistent document library, chunking, and a small BM25 retriever."""

from __future__ import annotations

import hashlib
import math
import re
import threading
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..storage import new_id, read_json, write_json
from .extract import ExtractedDocument, ExtractionError, extract_document


CJK_RANGE = "\u3400-\u4dbf\u4e00-\u9fff"


def tokenize(text: str) -> list[str]:
    """BM25 tokens: English words/numbers + Chinese unigrams & bigrams.

    Bigrams give Chinese keyword matching without jieba; unigrams improve recall
    for short or rare terms. Titles are repeated before indexing, so a document
    about a term ranks its own chunks higher.
    """

    value = unicodedata.normalize("NFKC", text or "").lower()
    tokens = re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", value)
    for run in re.findall(rf"[{CJK_RANGE}]+", value):
        tokens.extend(list(run))
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return [token for token in tokens if token]


def chunk_text(text: str, *, target: int = 480, overlap: int = 70) -> list[str]:
    """Break text into semantic-ish chunks with boundary-aware overlap."""

    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    if len(text) <= target:
        return [text]
    chunks: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(length, start + target)
        if end < length:
            window = text[start:end]
            boundary = max(
                window.rfind("。"), window.rfind("！"), window.rfind("？"),
                window.rfind("."), window.rfind("!"), window.rfind("?"),
                window.rfind("\n"), window.rfind("；"), window.rfind(";"),
            )
            if boundary >= int(target * 0.55):
                end = start + boundary + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= length:
            break
        start = end - overlap
        if start <= 0:
            start = end
        # Don't start on punctuation or in the middle of a Latin word.
        probe = text[start : start + 49]
        good = re.search(r"[。！？.!?；;\s，,、]", probe)
        if good is not None and re.match(r"[A-Za-z0-9]", probe[: good.start()] or "x"):
            start += good.end()
    return chunks


class Library:
    """JSON-backed document library with an in-memory BM25 index."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "library.json"
        self._lock = threading.RLock()
        state = read_json(self.path, {"documents": []}) or {"documents": []}
        self.documents: list[dict[str, Any]] = state.get("documents", []) if isinstance(state, dict) else []
        self._chunks: list[dict[str, Any]] = []
        self._index: list[dict[str, Any]] = []
        self._df: Counter[str] = Counter()
        self._avg_len = 1.0
        self._rebuild()

    # -- index ------------------------------------------------------------

    def _rebuild(self) -> None:
        self._chunks = []
        for document in self.documents:
            for chunk in document.get("chunks", []):
                self._chunks.append(
                    {
                        "chunk_id": chunk["id"],
                        "doc_id": document["id"],
                        "title": document.get("title") or document.get("filename") or "未命名",
                        "location": chunk.get("location", ""),
                        "text": chunk.get("text", ""),
                    }
                )
        self._index = []
        self._df = Counter()
        total_length = 0
        for chunk in self._chunks:
            # Repeat the title twice to give it a gentle boost over body text.
            tokens = tokenize(chunk["title"] + " " + chunk["title"] + "\n" + chunk["text"])
            frequencies = Counter(tokens)
            self._index.append({"tf": frequencies, "length": len(tokens)})
            total_length += len(tokens)
            for token in frequencies:
                self._df[token] += 1
        self._avg_len = (total_length / len(self._index)) if self._index else 1.0

    def _save(self) -> None:
        write_json(self.path, {"version": 1, "documents": self.documents})

    # -- document management -------------------------------------------

    def list_documents(self) -> list[dict[str, Any]]:
        with self._lock:
            result = []
            for document in self.documents:
                first_text = ""
                chunks = document.get("chunks", [])
                if chunks:
                    first_text = re.sub(r"\s+", " ", chunks[0].get("text", ""))[:150]
                result.append(
                    {
                        "id": document["id"],
                        "title": document.get("title") or document.get("filename"),
                        "filename": document.get("filename"),
                        "file_type": document.get("file_type"),
                        "bytes": document.get("bytes", 0),
                        "chunk_count": len(chunks),
                        "pages": document.get("pages_total", 1),
                        "created_at": document.get("created_at"),
                        "snippet": first_text,
                    }
                )
            return result

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "documents": len(self.documents),
                "chunks": len(self._chunks),
                "characters": sum(len(chunk["text"]) for chunk in self._chunks),
            }

    def add_document(self, filename: str, data: bytes, *, allow_duplicate: bool = False) -> dict[str, Any]:
        with self._lock:
            digest = hashlib.sha256(data).hexdigest()
            if not allow_duplicate:
                for document in self.documents:
                    if document.get("sha256") == digest:
                        return {"document": self._summary(document), "duplicate": True}
            extracted: ExtractedDocument = extract_document(filename, data)
            doc_id = new_id("doc_")
            chunks: list[dict[str, Any]] = []
            for location, page_text in extracted.pages:
                for piece in chunk_text(page_text):
                    chunks.append(
                        {
                            "id": new_id("chk_"),
                            "location": location,
                            "text": piece,
                        }
                    )
            if not chunks:
                raise ExtractionError("没有从文件里切出任何可检索文本。")
            document = {
                "id": doc_id,
                "title": extracted.title,
                "filename": Path(filename).name,
                "file_type": extracted.file_type,
                "bytes": len(data),
                "sha256": digest,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                "pages_total": extracted.pages_total,
                "chunks": chunks,
            }
            self.documents.append(document)
            self._save()
            self._rebuild()
            return {"document": self._summary(document), "duplicate": False}

    def delete_document(self, doc_id: str) -> bool:
        with self._lock:
            before = len(self.documents)
            self.documents = [document for document in self.documents if document["id"] != doc_id]
            if len(self.documents) == before:
                return False
            self._save()
            self._rebuild()
            return True

    @staticmethod
    def _summary(document: dict[str, Any]) -> dict[str, Any]:
        chunks = document.get("chunks", [])
        return {
            "id": document["id"],
            "title": document.get("title") or document.get("filename"),
            "filename": document.get("filename"),
            "file_type": document.get("file_type"),
            "chunk_count": len(chunks),
            "pages": document.get("pages_total", 1),
            "bytes": document.get("bytes", 0),
            "created_at": document.get("created_at"),
        }

    # -- retrieval --------------------------------------------------------

    def search(self, query: str, k: int = 6) -> list[dict[str, Any]]:
        with self._lock:
            if not self._index or not query.strip():
                return []
            tokens = query_tokenize(query)
            if not tokens:
                return []
            query_counts = Counter(tokens)
            total_docs = len(self._index)
            k1, b = 1.5, 0.75
            idf_by_token = {
                token: math.log(1 + (total_docs - self._df.get(token, 0) + 0.5) / (self._df.get(token, 0) + 0.5))
                for token in query_counts
            }
            total_idf = sum(weight * idf_by_token[token] for token, weight in query_counts.items())
            scored: list[tuple[float, int]] = []
            for position, item in enumerate(self._index):
                score = 0.0
                matched_idf = 0.0
                tf = item["tf"]
                length = item["length"]
                for token, weight in query_counts.items():
                    frequency = tf.get(token, 0)
                    if not frequency:
                        continue
                    idf = idf_by_token[token]
                    matched_idf += weight * idf
                    denominator = frequency + k1 * (1 - b + b * length / self._avg_len)
                    score += weight * idf * (frequency * (k1 + 1) / denominator)
                # The query must actually be covered by the document, not just
                # share one generic word like "什么" or "计划".
                coverage = matched_idf / total_idf if total_idf > 0 else 0.0
                if score > 0 and coverage >= MIN_QUERY_COVERAGE:
                    scored.append((score, position))
            scored.sort(key=lambda pair: (-pair[0], pair[1]))
            results: list[dict[str, Any]] = []
            chosen_texts: list[str] = []
            for score, position in scored:
                chunk = self._chunks[position]
                # Near-duplicate chunks from overlapping windows shouldn't eat
                # the whole context budget.
                if any(_too_similar(chunk["text"], previous) for previous in chosen_texts):
                    continue
                chosen_texts.append(chunk["text"])
                results.append({**chunk, "score": round(score, 4)})
                if len(results) >= max(1, k):
                    break
            return results


# Query-side stopwords: stripping these before n-gramming avoids generating
# cross-boundary noise like "具的" or matching only "什么".
_CJK_STOP_CHARS = set(
    "的了吗呢吧啊呀哦嘛是在有和与及哪些什么怎么如何为何为什么多少哪这那份个里中"
    "对我你他她它们我们你们他们请把被给让可以能会要应该需从到就都也还而并但或者"
    "请问一下告诉之"
)
_EN_STOPWORDS = {
    "the", "a", "an", "of", "to", "and", "or", "is", "are", "was", "were", "be", "been",
    "in", "on", "for", "with", "about", "from", "as", "at", "by", "it", "this", "that",
    "these", "those", "what", "which", "who", "how", "why", "when", "where", "does", "do",
    "did", "can", "could", "would", "should", "i", "you", "we", "they", "he", "she", "me",
}
MIN_QUERY_COVERAGE = 0.22


def query_tokenize(query: str) -> list[str]:
    """Tokens used for a user question (content words only)."""

    value = unicodedata.normalize("NFKC", query or "").lower()
    tokens: list[str] = []
    for run in re.findall(rf"[{CJK_RANGE}]+", value):
        cleaned = "".join(char for char in run if char not in _CJK_STOP_CHARS)
        tokens.extend(list(cleaned))
        tokens.extend(cleaned[i : i + 2] for i in range(len(cleaned) - 1))
    for word in re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", value):
        if word not in _EN_STOPWORDS:
            tokens.append(word)
    return [token for token in tokens if token]


def _too_similar(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if len(left) > len(right):
        left, right = right, left
    if left in right:
        return True
    a = set(left[i : i + 5] for i in range(max(0, len(left) - 4)))
    b = set(right[i : i + 5] for i in range(max(0, len(right) - 4)))
    if not a or not b:
        return False
    return len(a & b) / len(a | b) > 0.72
