#!/usr/bin/env python3
"""A small local UI for the verified document review demo.

The point is to make the verifier visible: the page shows the target's
material facts, the source-bound findings, and the quote check that decides
whether each finding can be published. It uses only the standard library and
runs the same deterministic pipeline as the CLI.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .cli import build_result
from .corpus import load_corpus
from .models import PipelineResult

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DEFAULT_CORPUS = Path("data/corpus")


def result_payload(result: PipelineResult, documents: list, elapsed_ms: int) -> dict:
    """Shape the result for the page without hiding rejected evidence."""
    annotations = []
    for annotation in result.annotations:
        row = annotation.model_dump()
        row["publishable"] = annotation.publishable
        annotations.append(row)
    return {
        "documents": [document.model_dump() for document in documents],
        "result": {
            "target_id": result.target_id,
            "premise": result.premise.model_dump(),
            "contexts": [chunk.model_dump() for chunk in result.contexts],
            "annotations": annotations,
        },
        "summary": {
            "proposed": len(result.annotations),
            "publishable": len(result.published),
            "rejected": len(result.rejected),
        },
        "elapsed_ms": elapsed_ms,
    }


def build_payload(corpus_dir: Path) -> dict:
    started = time.perf_counter()
    documents = load_corpus(corpus_dir)
    result = build_result(corpus_dir)
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    return result_payload(result, documents, elapsed_ms)


class Handler(BaseHTTPRequestHandler):
    server_version = "VerifiedReviewUI/1.0"
    corpus_dir = DEFAULT_CORPUS

    def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }.get(path.suffix, "application/octet-stream")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        path = urlparse(self.path).path
        if path in {"/", "/index.html"}:
            self._send_file(STATIC / "index.html")
            return
        if path == "/health":
            self._send_json({"ok": True})
            return
        if path.startswith("/static/"):
            relative = path.removeprefix("/static/")
            target = (STATIC / relative).resolve()
            if STATIC.resolve() not in target.parents and target != STATIC.resolve():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send_file(target)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        path = urlparse(self.path).path
        if path != "/api/run":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 1_000_000:
            self._send_json({"error": "request body too large"}, HTTPStatus.BAD_REQUEST)
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self._send_json({"error": f"invalid JSON: {exc}"}, HTTPStatus.BAD_REQUEST)
            return
        if not isinstance(payload, dict):
            self._send_json({"error": "JSON body must be an object"}, HTTPStatus.BAD_REQUEST)
            return
        try:
            body = build_payload(self.corpus_dir)
        except (OSError, ValueError, StopIteration) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        self._send_json(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib signature
        sys.stderr.write(f"{self.address_string()} - {format % args}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args(argv)

    if not (STATIC / "index.html").exists():
        print(f"Missing UI assets: {STATIC / 'index.html'}", file=sys.stderr)
        return 1
    Handler.corpus_dir = args.corpus
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Verified document review UI: http://{args.host}:{args.port}")
    print(f"Corpus: {args.corpus.resolve()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
