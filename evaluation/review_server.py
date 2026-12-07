"""Local M0 human annotation UI; no model calls or automatic human approvals."""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from evaluation.contracts import (
    ParsingPageGroup,
    Question,
    validate_partition,
    validate_source_bounds,
)

MODELS = {"questions": Question, "parsing": ParsingPageGroup}
EDITABLE = {
    "questions": {
        "question",
        "report_policy",
        "required_scope",
        "ground_truth",
        "preparation_notes",
    },
    "parsing": {"expected_text", "structural_assertions", "difficulty_tags", "selection_reason"},
}
CHECKS = {"question", "answer", "evidence", "reasoning", "behavior"}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


class ReviewStore:
    """Append-only full revision journal is authoritative; exports are derived views."""

    def __init__(
        self,
        questions: Path,
        parsing: Path,
        registry: Path,
        work_dir: Path,
        materials: Path | None = None,
    ):
        self.lock = threading.Lock()
        self._closed = False
        self.work_dir = work_dir
        work_dir.mkdir(parents=True, exist_ok=True)
        self._writer_lock = (work_dir / ".writer.lock").open("a+b")
        try:
            fcntl.flock(self._writer_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            self._writer_lock.close()
            self._closed = True
            raise ValueError("review work directory already has an active writer") from exc
        try:
            self._load(questions, parsing, registry, materials)
        except BaseException:
            self.close()
            raise

    def _load(self, questions, parsing, registry, materials):
        rows = read_jsonl(registry)
        self.registry = {row["document_version_id"]: row for row in rows}
        if len(rows) != len(self.registry):
            raise ValueError("duplicate source version")
        self.records = {}
        self.materials = {}
        if materials:
            for row in read_jsonl(materials):
                key = row.get("question_id") or row.get("group_id") or row.get("identifier")
                if key:
                    self.materials[key] = row
        self.opened = {}
        self.journal = self.work_dir / "review-history.jsonl"
        for kind, path in (("questions", questions), ("parsing", parsing)):
            records = [MODELS[kind].model_validate(row) for row in read_jsonl(path)]
            if kind == "questions" and any(r.split != "dev" for r in records):
                raise ValueError(
                    "M0 review UI accepts Dev questions only; held-out questions isolated"
                )
            validate_partition(records)
            validate_source_bounds(records, self.registry)
            for record in records:
                identifier = record.question_id if kind == "questions" else record.group_id
                self.records[(kind, identifier)] = record
        if self.journal.exists():
            for event in read_jsonl(self.journal):
                key = (event["kind"], event["identifier"])
                if key not in self.records:
                    raise ValueError("review journal does not match selected input records")
                previous = self.records[key]
                if previous.content_hash() != event["previous_hash"]:
                    raise ValueError("review journal/input hash mismatch; restore original inputs")
                record = MODELS[key[0]].model_validate(event["record"])
                validate_source_bounds([record], self.registry)
                self.records[key] = record
        self.export()

    def _ensure_open(self):
        if self._closed:
            raise ValueError("review store is closed")

    def close(self):
        with self.lock:
            if not self._closed:
                self._closed = True
                fcntl.flock(self._writer_lock, fcntl.LOCK_UN)
                self._writer_lock.close()

    def export(self):
        self._ensure_open()
        for kind in MODELS:
            path = self.work_dir / f"{kind}-reviewed.jsonl"
            temp = path.with_suffix(".tmp")
            temp.write_text(
                "".join(
                    r.model_dump_json() + "\n" for (k, _), r in self.records.items() if k == kind
                )
            )
            temp.replace(path)

    def listing(self):
        return [
            {
                "kind": kind,
                "identifier": identifier,
                "version": r.version,
                "status": r.annotation_status,
                "label": r.question
                if kind == "questions"
                else f"{r.group_id} · PDF页 {', '.join(str(i + 1) for i in r.page_indices)} · {r.split}",
            }
            for (kind, identifier), r in self.records.items()
        ]

    def get(self, kind: str, identifier: str):
        record = self.records[(kind, identifier)]
        ticket = secrets.token_urlsafe(24)
        self.opened[ticket] = (kind, identifier, record.content_hash(), time.monotonic())
        return {
            "record": record.model_dump(mode="json"),
            "content_hash": record.content_hash(),
            "ticket": ticket,
            "editable": sorted(EDITABLE[kind]),
            "schema": MODELS[kind].model_json_schema(),
            "materials": self.materials.get(identifier),
        }

    def save(self, kind: str, identifier: str, body: dict):
        with self.lock:
            self._ensure_open()
            previous = self.records[(kind, identifier)]
            if body.get("expected_hash") != previous.content_hash():
                raise ValueError("stale record; reload before saving")
            action = body.get("action")
            if action not in {"draft", "uncertain", "confirm"}:
                raise ValueError("one explicit record action is required")
            changes = body.get("changes", {})
            if not isinstance(changes, dict) or not set(changes) <= EDITABLE[kind]:
                raise ValueError("identity, sources, split and audit fields cannot be rewritten")
            payload = previous.model_dump(mode="json")
            payload.update(changes)
            payload["version"] = previous.version + 1
            payload["annotation_status"] = "uncertain" if action == "uncertain" else "draft"
            if kind == "parsing":
                payload.update(
                    reviewer=None,
                    reviewed_at=None,
                    original_pdf_checked=False,
                    reviewed_content_sha256=None,
                    elapsed_seconds=None,
                )
            candidate = MODELS[kind].model_validate(payload)
            validate_source_bounds([candidate], self.registry)
            elapsed = None
            if action == "confirm":
                opened = self.opened.get(body.get("ticket"))
                if not opened or opened[:3] != (kind, identifier, previous.content_hash()):
                    raise ValueError("confirmation requires this exact displayed record")
                if (
                    body.get("human_confirmed") is not True
                    or body.get("original_pdf_checked") is not True
                ):
                    raise ValueError("explicit human and original-PDF confirmation required")
                if not isinstance(body.get("reviewer"), str) or not isinstance(
                    body.get("notes"), str
                ):
                    raise ValueError("reviewer and review notes must be text")
                reviewer, notes = body["reviewer"].strip(), body["notes"].strip()
                if not reviewer or not notes:
                    raise ValueError("reviewer name and review notes are required")
                if set(body.get("checked_fields", [])) != CHECKS:
                    raise ValueError(
                        "confirm question, answer, evidence, reasoning and behavior individually"
                    )
                elapsed = time.monotonic() - opened[3]
                timestamp = dt.datetime.now(dt.UTC).isoformat()
                if kind == "questions":
                    if candidate.ground_truth is None:
                        raise ValueError("complete candidate ground truth before confirmation")
                    payload["reviews"].append(
                        {
                            "actor_type": "human",
                            "reviewer": reviewer,
                            "reviewed_at": timestamp,
                            "record_version": candidate.version,
                            "content_sha256": candidate.content_hash(),
                            "original_pdf_checked": True,
                            "checked_fields": sorted(CHECKS),
                            "elapsed_seconds": max(elapsed, 0.001),
                            "notes": notes,
                        }
                    )
                else:
                    payload.update(
                        reviewer=reviewer,
                        reviewed_at=timestamp,
                        original_pdf_checked=True,
                        reviewed_content_sha256=candidate.content_hash(),
                        elapsed_seconds=max(elapsed, 0.001),
                    )
                payload["annotation_status"] = "gold"
                candidate = MODELS[kind].model_validate(payload)
            event = {
                "kind": kind,
                "identifier": identifier,
                "action": action,
                "saved_at": dt.datetime.now(dt.UTC).isoformat(),
                "previous_hash": previous.content_hash(),
                "record": candidate.model_dump(mode="json"),
                "notes": body.get("notes", ""),
                "elapsed_wall_seconds": elapsed,
            }
            with self.journal.open("a") as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
                stream.flush()
                import os

                os.fsync(stream.fileno())
            self.records[(kind, identifier)] = candidate
            if body.get("ticket"):
                self.opened.pop(body["ticket"], None)
            self.export()
            return {
                "status": candidate.annotation_status,
                "version": candidate.version,
                "content_hash": candidate.content_hash(),
            }

    def source(self, version: str) -> Path:
        row = self.registry[version]
        path = Path(row["local_path"]).resolve()
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("original PDF hash changed")
        return path


def make_server(store: ReviewStore, port: int = 8765, token: str | None = None):
    token = token or secrets.token_urlsafe(32)
    assets = Path(__file__).parent / "review_ui"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Never log URLs/tokens, source contents or financial annotations.
            return

        def send(self, status, content, mime="application/json; charset=utf-8"):
            if isinstance(content, (dict, list)):
                content = json.dumps(content, ensure_ascii=False).encode()
            if isinstance(content, str):
                content = content.encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' blob:; object-src blob:; frame-src blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(content)

        def authorized(self, write=False):
            origin = f"http://127.0.0.1:{self.server.server_port}"
            if self.client_address[0] != "127.0.0.1" or self.headers.get("Host") != origin[7:]:
                return False
            supplied_origin = self.headers.get("Origin")
            if (write or supplied_origin is not None) and supplied_origin != origin:
                return False
            return secrets.compare_digest(self.headers.get("X-Review-Token", ""), token)

        def do_GET(self):
            route = urlsplit(self.path)
            if route.path in {"/", "/app.js", "/field_types.js", "/style.css"}:
                if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                    self.send(403, {"error": "invalid host"})
                    return
                filename = {
                    "/": "index.html",
                    "/app.js": "app.js",
                    "/field_types.js": "field_types.js",
                    "/style.css": "style.css",
                }[route.path]
                mime = {
                    "/": "text/html; charset=utf-8",
                    "/app.js": "text/javascript; charset=utf-8",
                    "/field_types.js": "text/javascript; charset=utf-8",
                    "/style.css": "text/css; charset=utf-8",
                }[route.path]
                self.send(200, (assets / filename).read_bytes(), mime)
                return
            if not self.authorized():
                self.send(403, {"error": "local session authorization required"})
                return
            try:
                query = parse_qs(route.query)
                if route.path == "/api/list":
                    self.send(
                        200,
                        {
                            "records": store.listing(),
                            "documents": [
                                {
                                    "id": key,
                                    "label": f"{r.get('company_name', '')} {r.get('report_year', '')} · {key[-10:]}",
                                }
                                for key, r in store.registry.items()
                            ],
                        },
                    )
                elif route.path == "/api/record":
                    self.send(200, store.get(query["kind"][0], query["id"][0]))
                elif route.path == "/api/pdf":
                    self.send(
                        200, store.source(query["version"][0]).read_bytes(), "application/pdf"
                    )
                elif route.path == "/api/page":
                    import pymupdf

                    version, index = query["version"][0], int(query["page"][0])
                    with pymupdf.open(store.source(version)) as document:
                        if not 0 <= index < len(document):
                            raise ValueError("page out of bounds")
                        image = (
                            document[index]
                            .get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4))
                            .tobytes("png")
                        )
                    self.send(200, image, "image/png")
                elif route.path == "/api/export":
                    kind = query["kind"][0]
                    if kind not in MODELS:
                        raise ValueError("unknown export kind")
                    self.send(
                        200,
                        (store.work_dir / f"{kind}-reviewed.jsonl").read_bytes(),
                        "application/x-ndjson",
                    )
                else:
                    self.send(404, {"error": "unknown route"})
            except (KeyError, ValueError, OSError) as exc:
                self.send(400, {"error": str(exc)})

        def do_POST(self):
            if not self.authorized(write=True):
                self.send(403, {"error": "same-origin local session authorization required"})
                return
            try:
                if urlsplit(self.path).path != "/api/save":
                    self.send(404, {"error": "unknown route"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 2_000_000:
                    raise ValueError("invalid request size")
                if self.headers.get("Content-Type") != "application/json":
                    raise ValueError("JSON form request required")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("one record object is required")  # noqa: TRY004 - HTTP validation error
                self.send(200, store.save(body["kind"], body["id"], body))
            except (KeyError, ValueError, OSError) as exc:
                self.send(400, {"error": str(exc)})

    class ReviewHTTPServer(ThreadingHTTPServer):
        def server_close(self):
            try:
                super().server_close()
            finally:
                store.close()

    store._ensure_open()
    try:
        server = ReviewHTTPServer(("127.0.0.1", port), Handler)
    except BaseException:
        store.close()
        raise
    return server, token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", required=True, type=Path)
    parser.add_argument("--parsing", required=True, type=Path)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--materials", type=Path)
    args = parser.parse_args()
    store = ReviewStore(args.questions, args.parsing, args.registry, args.work_dir, args.materials)
    server, token = make_server(store, args.port)
    print(f"Human review URL: http://127.0.0.1:{server.server_port}/#token={token}", flush=True)
    print(f"Private review exports: {args.work_dir}; no records approved automatically", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
