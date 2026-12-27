"""Local web server and JSON API for OfficeAI Studio."""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .dataprism import (
    DataPrismError,
    DatasetError,
    DatasetStore,
    ask_data,
    build_suggestions,
    execute_plan,
)
from .dataprism.planner import normalize_plan
from .docatlas import ExtractionError, Library, ask_library
from .llm import LLMError, env_defaults, provider_from_payload, test_provider
from .slideloom.generate import DeckError, build_deck, normalize_deck
from .slideloom.render_html import render_html
from .slideloom.render_pptx import render_pptx
from .slideloom.themes import THEMES
from .storage import ensure_dir, new_id, read_json, write_json


PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_JSON = 2_000_000
MAX_UPLOAD = 30_000_000


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class AppState:
    def __init__(self, data_dir: str | Path, examples_dir: str | Path | None = None):
        self.data_dir = Path(data_dir).expanduser().resolve()
        ensure_dir(self.data_dir)
        self.decks_dir = ensure_dir(self.data_dir / "slideloom" / "decks")
        self.docatlas = Library(self.data_dir / "docatlas")
        self.dataprism = DatasetStore(self.data_dir / "dataprism")
        self.examples_dir = Path(examples_dir).resolve() if examples_dir else PROJECT_ROOT / "examples"
        self._deck_lock = threading.Lock()
        self._sample_lock = threading.Lock()

    # -- SlideLoom -------------------------------------------------------

    def _deck_dir(self, deck_id: str) -> Path:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", deck_id or ""):
            raise ApiError(404, "演示不存在。")
        return self.decks_dir / deck_id

    def deck_dir(self, deck_id: str) -> Path:
        return self._deck_dir(deck_id)

    def save_deck(self, deck: dict[str, Any], deck_id: str | None = None) -> dict[str, Any]:
        with self._deck_lock:
            deck = dict(deck)
            deck["id"] = deck_id or deck.get("id") or new_id("deck_")
            deck.setdefault("created_at", _now())
            directory = ensure_dir(self._deck_dir(deck["id"]))
            write_json(directory / "deck.json", deck)
            (directory / "deck.html").write_text(render_html(deck), encoding="utf-8", newline="\n")
            (directory / "deck.pptx").write_bytes(render_pptx(deck))
            return deck

    def load_deck(self, deck_id: str) -> dict[str, Any]:
        directory = self._deck_dir(deck_id)
        deck = read_json(directory / "deck.json")
        if not isinstance(deck, dict):
            raise ApiError(404, "演示不存在。")
        return deck

    def sample_deck(self) -> dict[str, Any]:
        with self._sample_lock:
            path = self._deck_dir("sample")
            existing = read_json(path / "deck.json")
            if isinstance(existing, dict):
                return existing
            sample_file = self.examples_dir / "slideloom" / "sample_deck.json"
            raw = read_json(sample_file)
            if raw is None:
                raise ApiError(500, "示例演示文件缺失，请重新安装完整交付包。")
            deck = normalize_deck(raw, theme=raw.get("theme", "ink"), author=raw.get("author", ""), eyebrow=raw.get("eyebrow", ""))
            deck["meta"]["mode"] = "sample"
            deck["meta"]["warnings"] = []
            return self.save_deck(deck, deck_id="sample")

    def sample_outline(self) -> dict[str, Any]:
        folder = self.examples_dir / "slideloom"
        outline_file = folder / "outline.md"
        if not outline_file.exists():
            raise ApiError(404, "示例大纲不存在。")
        meta = read_json(folder / "outline.json", {}) or {}
        return {
            "content": outline_file.read_text(encoding="utf-8"),
            "audience": meta.get("audience", "产品团队"),
            "author": meta.get("author", "OfficeAI Studio"),
            "slide_count": meta.get("slide_count", 8),
            "theme": meta.get("theme", "ink"),
        }

    @staticmethod
    def deck_response(deck: dict[str, Any]) -> dict[str, Any]:
        deck_id = deck["id"]
        return {
            "deck_id": deck_id,
            "title": deck.get("title", "未命名演示"),
            "theme": deck.get("theme", "ink"),
            "slide_count": len(deck.get("slides", [])),
            "mode": deck.get("meta", {}).get("mode", ""),
            "model": deck.get("meta", {}).get("model"),
            "warnings": deck.get("meta", {}).get("warnings", []),
            "preview_url": f"/api/slideloom/decks/{deck_id}/preview",
            "pptx_url": f"/api/slideloom/decks/{deck_id}/download.pptx",
            "html_url": f"/api/slideloom/decks/{deck_id}/download.html",
        }

    # -- DocAtlas --------------------------------------------------------

    def docatlas_response(self) -> dict[str, Any]:
        return {"documents": self.docatlas.list_documents(), "stats": self.docatlas.stats()}

    def docatlas_samples(self) -> dict[str, Any]:
        folder = self.examples_dir / "docatlas"
        if not folder.exists():
            raise ApiError(404, "没有找到 DocAtlas 示例资料。")
        added = duplicates = 0
        errors: list[str] = []
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            try:
                result = self.docatlas.add_document(path.name, path.read_bytes())
                if result["duplicate"]:
                    duplicates += 1
                else:
                    added += 1
            except ExtractionError as exc:
                errors.append(f"{path.name}: {exc}")
        payload = self.docatlas_response()
        payload.update({"added": added, "duplicates": duplicates, "errors": errors})
        return payload

    # -- DataPrism -------------------------------------------------------

    def dataprism_response(self, item: dict[str, Any]) -> dict[str, Any]:
        _, frame = self.dataprism.get(item["id"])
        return {
            "dataset": item,
            "suggestions": build_suggestions(frame, item["profile"]),
        }

    def dataprism_sample(self) -> dict[str, Any]:
        folder = self.examples_dir / "dataprism"
        candidates = sorted(folder.glob("*.csv")) + sorted(folder.glob("*.xlsx"))
        if not candidates:
            raise ApiError(404, "示例数据缺失。")
        path = candidates[0]
        data = path.read_bytes()
        with self._sample_lock:
            for item in list(self.dataprism.items):
                if item.get("filename") == path.name and item.get("bytes") == len(data):
                    return self.dataprism_response(item)
            item = self.dataprism.add(path.name, data)
            return self.dataprism_response(item)


class OfficeAIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], app: AppState):
        self.app = app
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "OfficeAI/" + __version__

    @property
    def app(self) -> AppState:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        # Keep the local console calm; unexpected errors are printed by _dispatch.
        pass

    # -- response helpers -------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _read(self, max_bytes: int) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if not raw_length:
            return b""
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ApiError(400, "Content-Length 无效。") from exc
        if length < 0:
            raise ApiError(400, "Content-Length 无效。")
        if length > max_bytes:
            self.close_connection = True
            raise ApiError(413, f"请求太大（上限 {max_bytes // 1_000_000} MB）。")
        return self.rfile.read(length)

    def _json_body(self) -> dict[str, Any]:
        raw = self._read(MAX_JSON)
        if not raw:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, "请求 JSON 无法解析。") from exc
        if not isinstance(value, dict):
            raise ApiError(400, "请求 JSON 必须是对象。")
        return value

    @staticmethod
    def _provider(body: dict[str, Any]):
        payload = body.get("provider") if isinstance(body.get("provider"), dict) else body
        return provider_from_payload(payload)

    @staticmethod
    def _filename(query: dict[str, list[str]]) -> str:
        raw = (query.get("filename") or [""])[0]
        raw = unquote(str(raw)).strip()
        if not raw:
            raise ApiError(400, "缺少文件名。")
        # Keep only the base name; the browser's path is irrelevant.
        name = Path(raw.replace("\\", "/")).name
        if not name or name in (".", ".."):
            raise ApiError(400, "文件名无效。")
        return name[:180]

    # -- static files -----------------------------------------------------

    def _static(self, requested: str) -> None:
        relative = requested.lstrip("/") or "index.html"
        candidate = (STATIC_DIR / relative).resolve()
        try:
            candidate.relative_to(STATIC_DIR.resolve())
        except ValueError:
            self._error(404, "Not found")
            return
        if not candidate.is_file():
            self._error(404, "Not found")
            return
        mime = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".json": "application/json; charset=utf-8",
            ".ico": "image/x-icon",
        }.get(candidate.suffix.lower(), "application/octet-stream")
        self._send(200, candidate.read_bytes(), mime)

    # -- verb entry points ------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if not path.startswith("/api/"):
                if method == "GET":
                    self._static(path)
                else:
                    self._error(404, "Not found")
                return
            self._api(method, path, query)
        except ApiError as exc:
            self._error(exc.status, exc.message)
        except (DeckError, DataPrismError, DatasetError, ExtractionError, LLMError) as exc:
            self._error(400, str(exc))
        except KeyError as exc:
            self._error(404, str(exc).strip("'") or "Not found")
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc(file=sys.stderr)
            self._error(500, f"内部错误：{type(exc).__name__}")

    # -- API --------------------------------------------------------------

    def _api(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        app = self.app
        # ----- global -----
        if method == "GET" and path == "/api/status":
            self._json(
                200,
                {
                    "name": "OfficeAI Studio",
                    "version": __version__,
                    "provider_env": {"configured": bool(provider_from_payload({})), **env_defaults()},
                    "tools": ["slideloom", "docatlas", "dataprism"],
                },
            )
            return
        if method == "POST" and path == "/api/provider/test":
            provider = self._provider(self._json_body())
            if provider is None:
                raise ApiError(400, "请先填写 Base URL 和模型名称。")
            self._json(200, {"provider": provider.public_dict(), **test_provider(provider)})
            return

        # ----- SlideLoom -----
        if method == "GET" and path == "/api/slideloom/themes":
            self._json(
                200,
                {"themes": [
                    {"id": theme["id"], "name": theme["name"], "tagline": theme["tagline"],
                     "bg": theme["bg"], "accent": theme["accent"], "ink": theme["ink"], "dark": theme["dark"]}
                    for theme in THEMES.values()
                ]},
            )
            return
        if method == "GET" and path == "/api/slideloom/examples":
            self._json(200, app.sample_outline())
            return
        if method == "POST" and path == "/api/slideloom/generate":
            body = self._json_body()
            provider = self._provider(body)
            deck = build_deck(
                str(body.get("content") or ""),
                provider=provider,
                theme=str(body.get("theme") or "ink"),
                slide_count=body.get("slide_count") or 8,
                audience=str(body.get("audience") or ""),
                author=str(body.get("author") or ""),
            )
            saved = app.save_deck(deck)
            self._json(200, app.deck_response(saved))
            return
        if method == "POST" and path == "/api/slideloom/sample":
            self._json_body()  # consume the body so the keep-alive connection stays in sync
            deck = app.sample_deck()
            self._json(200, app.deck_response(deck))
            return
        match = re.fullmatch(r"/api/slideloom/decks/([A-Za-z0-9_-]+)/(preview|download\.pptx|download\.html|deck\.json)", path)
        if method == "GET" and match:
            deck_id, action = match.group(1), match.group(2)
            deck = app.load_deck(deck_id)
            directory = app.deck_dir(deck_id)
            if action == "preview":
                self._send(200, render_html(deck).encode("utf-8"), "text/html; charset=utf-8")
            elif action == "download.html":
                self._send(
                    200, (directory / "deck.html").read_bytes(), "text/html; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="slideloom-{deck_id}.html"'},
                )
            elif action == "download.pptx":
                self._send(
                    200, (directory / "deck.pptx").read_bytes(),
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    {"Content-Disposition": f'attachment; filename="slideloom-{deck_id}.pptx"'},
                )
            else:
                self._json(200, deck)
            return

        # ----- DocAtlas -----
        if method == "GET" and path == "/api/docatlas/library":
            self._json(200, app.docatlas_response())
            return
        if method == "POST" and path == "/api/docatlas/ingest":
            filename = self._filename(query)
            data = self._read(MAX_UPLOAD)
            if len(data) > MAX_UPLOAD:
                raise ApiError(413, "文件太大。")
            result = app.docatlas.add_document(filename, data)
            self._json(200, {**result, **app.docatlas_response()})
            return
        if method == "POST" and path == "/api/docatlas/ask":
            body = self._json_body()
            if app.docatlas.stats()["documents"] == 0:
                raise ApiError(400, "资料库还是空的，先上传文档或载入示例资料。")
            result = ask_library(
                app.docatlas,
                str(body.get("question") or ""),
                provider=self._provider(body),
                history=body.get("history") if isinstance(body.get("history"), list) else [],
            )
            self._json(200, result)
            return
        if method == "POST" and path == "/api/docatlas/sample":
            self._json_body()
            self._json(200, app.docatlas_samples())
            return
        match = re.fullmatch(r"/api/docatlas/documents/([A-Za-z0-9_-]+)", path)
        if method == "DELETE" and match:
            if not app.docatlas.delete_document(match.group(1)):
                raise ApiError(404, "文档不存在。")
            self._json(200, app.docatlas_response())
            return

        # ----- DataPrism -----
        if method == "GET" and path == "/api/dataprism/datasets":
            self._json(200, {"datasets": app.dataprism.list()})
            return
        if method == "POST" and path == "/api/dataprism/upload":
            filename = self._filename(query)
            data = self._read(MAX_UPLOAD)
            if len(data) > MAX_UPLOAD:
                raise ApiError(413, "文件太大。")
            item = app.dataprism.add(filename, data)
            self._json(200, app.dataprism_response(item))
            return
        if method == "POST" and path == "/api/dataprism/sample":
            self._json_body()
            self._json(200, app.dataprism_sample())
            return
        if method == "POST" and path == "/api/dataprism/run":
            body = self._json_body()
            dataset_id = str(body.get("dataset_id") or "")
            if not dataset_id:
                raise ApiError(400, "缺少 dataset_id。")
            try:
                _, frame = app.dataprism.get(dataset_id)
            except KeyError as exc:
                raise ApiError(404, str(exc).strip("'")) from exc
            item, frame = app.dataprism.get(dataset_id)
            if isinstance(body.get("plan"), dict):
                result = execute_plan(frame, body["plan"])
            elif str(body.get("question") or "").strip():
                result = ask_data(
                    str(body["question"]),
                    frame,
                    item["profile"],
                    self._provider(body),
                )
            else:
                raise ApiError(400, "请提供问题或分析计划。")
            self._json(200, result)
            return
        match = re.fullmatch(r"/api/dataprism/datasets/([A-Za-z0-9_-]+)", path)
        if match:
            dataset_id = match.group(1)
            if method == "GET":
                try:
                    item, _ = app.dataprism.get(dataset_id)
                except KeyError as exc:
                    raise ApiError(404, str(exc).strip("'")) from exc
                self._json(200, app.dataprism_response(item))
                return
            if method == "DELETE":
                if not app.dataprism.remove(dataset_id):
                    raise ApiError(404, "数据集不存在。")
                self._json(200, {"datasets": app.dataprism.list()})
                return

        raise ApiError(404, "接口不存在。")


def make_server(host: str = "127.0.0.1", port: int = 0, data_dir: str | Path | None = None,
                examples_dir: str | Path | None = None) -> OfficeAIServer:
    data_path = Path(data_dir) if data_dir is not None else Path.cwd() / ".officeai"
    app = AppState(data_path, examples_dir)
    return OfficeAIServer((host, port), app)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="officeai",
        description="OfficeAI Studio — local-first AI workbench for slides, documents and spreadsheets.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8770, help="port (default: 8770; 0 picks a free port)")
    parser.add_argument("--data-dir", default=None, help="local data directory (default: ./.officeai)")
    parser.add_argument("--no-open", action="store_true", help="don't open the browser automatically")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0 <= args.port <= 65535:
        print("officeai: error: port must be between 0 and 65535", file=sys.stderr)
        return 2
    try:
        server = make_server(args.host, args.port, args.data_dir)
    except OSError as exc:
        print(f"officeai: error: cannot start server ({exc})", file=sys.stderr)
        return 2
    port = server.server_address[1]
    url = f"http://{args.host if ':' not in args.host else '[' + args.host + ']'}:{port}/"
    print(f"OfficeAI Studio {__version__} · 本地 AI 办公工作台", flush=True)
    print(f"  → {url}", flush=True)
    print(f"  数据目录：{server.app.data_dir}", flush=True)
    print("  按 Ctrl+C 停止。", flush=True)
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
