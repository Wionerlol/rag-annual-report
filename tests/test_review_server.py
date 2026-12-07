"""Synthetic records exercise explicit human approval and local source boundaries."""

import copy
import hashlib
import http.client
import json
import threading

import pytest

from evaluation.contracts import Question
from evaluation.review_server import ReviewStore, make_server


def write_jsonl(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


@pytest.fixture
def store(tmp_path):
    pdf = tmp_path / "synthetic.pdf"
    pdf.write_bytes(b"synthetic-pdf-bytes-for-hash-only")
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    version = "sha256:" + sha
    registry = [
        {
            "document_version_id": version,
            "sha256": sha,
            "page_count": 1,
            "local_path": str(pdf),
            "company_name": "Synthetic",
            "report_year": 2025,
        }
    ]
    q = {
        "question_id": "dev-1",
        "version": 1,
        "split": "dev",
        "dependency_group": "family",
        "task_type": "exact_fact",
        "question": "Synthetic amount?",
        "company_ids": ["EXAMPLE"],
        "data_periods": ["2025"],
        "report_policy": "synthetic only",
        "required_scope": "synthetic",
        "ground_truth": {
            "answer": [
                {
                    "item_id": "i",
                    "description": "amount",
                    "company_ids": ["EXAMPLE"],
                    "data_periods": ["2025"],
                    "metric_or_topic": "amount",
                    "reporting_scope": "synthetic",
                    "allowed_values": ["1"],
                    "unit": "元",
                    "absolute_tolerance": "0",
                    "relative_tolerance": "0",
                    "evidence_requirement_ids": ["e"],
                }
            ],
            "anchors": [
                {
                    "anchor_id": "a",
                    "document_version_id": version,
                    "sha256": sha,
                    "page_index": 0,
                    "exact_text": "synthetic amount 1",
                    "context_requirements": ["synthetic"],
                }
            ],
            "evidence": [
                {"requirement_id": "e", "description": "original amount", "alternatives": [["a"]]}
            ],
            "reasoning": {"applicable": False, "rationale": "direct disclosure"},
            "behavior": {"expected_status": "ANSWER", "success_conditions": ["amount correct"]},
        },
    }
    group = {
        "group_id": "p1",
        "dependency_family": "family",
        "split": "parsing_dev",
        "document_version_id": version,
        "sha256": sha,
        "page_indices": [0],
        "difficulty_tags": ["table"],
        "selection_reason": "synthetic",
        "expected_text": "synthetic",
        "structural_assertions": ["amount is 1"],
    }
    for name, rows in [("questions", [q]), ("parsing", [group]), ("registry", registry)]:
        write_jsonl(tmp_path / f"{name}.jsonl", rows)
    owner = ReviewStore(
        tmp_path / "questions.jsonl",
        tmp_path / "parsing.jsonl",
        tmp_path / "registry.jsonl",
        tmp_path / "work",
    )
    yield owner
    owner.close()


def confirm_body(view):
    return {
        "expected_hash": view["content_hash"],
        "ticket": view["ticket"],
        "action": "confirm",
        "changes": {},
        "reviewer": "Synthetic test reviewer",
        "notes": "Synthetic test only",
        "human_confirmed": True,
        "original_pdf_checked": True,
        "checked_fields": ["question", "answer", "evidence", "reasoning", "behavior"],
    }


def test_draft_and_uncertain_do_not_generate_human_approval(store):
    view = store.get("questions", "dev-1")
    body = {"expected_hash": view["content_hash"], "action": "draft", "changes": {}}
    assert store.save("questions", "dev-1", body)["status"] == "draft"
    record = store.records[("questions", "dev-1")]
    assert record.reviews == []
    assert (
        store.save(
            "questions",
            "dev-1",
            {**body, "expected_hash": record.content_hash(), "action": "uncertain"},
        )["status"]
        == "uncertain"
    )


def test_confirmation_requires_all_explicit_checks_and_valid_ticket(store):
    view = store.get("questions", "dev-1")
    body = confirm_body(view)
    for key, value in [
        ("human_confirmed", False),
        ("original_pdf_checked", False),
        ("checked_fields", ["answer"]),
        ("reviewer", ""),
        ("ticket", "invalid"),
    ]:
        with pytest.raises(ValueError):
            store.save("questions", "dev-1", {**body, key: value})
    assert store.records[("questions", "dev-1")].reviews == []
    assert store.save("questions", "dev-1", body)["status"] == "gold"
    assert Question.model_validate_json(
        (store.work_dir / "questions-reviewed.jsonl").read_text()
    ).reviews


def test_stale_tabs_and_protected_field_mutation_rejected(store):
    view = store.get("questions", "dev-1")
    for changes in [{"split": "held_out"}, {"reviews": []}, {"question_id": "other"}]:
        with pytest.raises(ValueError, match="cannot be rewritten"):
            store.save(
                "questions",
                "dev-1",
                {"expected_hash": view["content_hash"], "action": "draft", "changes": changes},
            )
    store.save(
        "questions",
        "dev-1",
        {
            "expected_hash": view["content_hash"],
            "action": "draft",
            "changes": {"question": "Edited synthetic question"},
        },
    )
    with pytest.raises(ValueError, match="stale"):
        store.save("questions", "dev-1", confirm_body(view))


def test_prior_human_review_preserved_but_cannot_certify_edited_content(store):
    store.save("questions", "dev-1", confirm_body(store.get("questions", "dev-1")))
    original = copy.deepcopy(store.records[("questions", "dev-1")].reviews)
    view = store.get("questions", "dev-1")
    store.save(
        "questions",
        "dev-1",
        {
            "expected_hash": view["content_hash"],
            "action": "draft",
            "changes": {"question": "Edited after approval"},
        },
    )
    record = store.records[("questions", "dev-1")]
    assert record.annotation_status == "draft" and record.reviews == original
    assert record.content_hash() != original[0].content_sha256
    assert len((store.work_dir / "review-history.jsonl").read_text().splitlines()) == 2


def test_parsing_confirmation_and_followup_edit_keep_history(store):
    assert store.save("parsing", "p1", confirm_body(store.get("parsing", "p1")))["status"] == "gold"
    view = store.get("parsing", "p1")
    store.save(
        "parsing",
        "p1",
        {
            "expected_hash": view["content_hash"],
            "action": "draft",
            "changes": {"expected_text": "changed synthetic transcription"},
        },
    )
    assert not store.records[("parsing", "p1")].original_pdf_checked
    journal = [
        json.loads(row)
        for row in (store.work_dir / "review-history.jsonl").read_text().splitlines()
    ]
    assert journal[0]["record"]["reviewer"] == "Synthetic test reviewer"


def test_source_hash_and_unknown_paths_rejected(store):
    with pytest.raises(KeyError):
        store.source("../../etc/passwd")
    row = next(iter(store.registry.values()))
    from pathlib import Path

    Path(row["local_path"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash changed"):
        store.source(row["document_version_id"])


def test_http_requires_exact_host_origin_and_token(store):
    server, token = make_server(store, port=0, token="synthetic-secret")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port

    def request(method, path, headers):
        connection = http.client.HTTPConnection("127.0.0.1", port)
        connection.request(method, path, body="{}" if method == "POST" else None, headers=headers)
        response = connection.getresponse()
        status = response.status
        response.read()
        connection.close()
        return status

    try:
        assert request("GET", "/api/list", {}) == 403
        assert request("GET", "/api/list", {"X-Review-Token": token}) == 200
        assert request("GET", "/api/list", {"X-Review-Token": token, "Host": "evil.example"}) == 403
        assert (
            request("GET", "/api/list", {"X-Review-Token": token, "Origin": "http://evil.example"})
            == 403
        )
        assert request("POST", "/api/save", {"X-Review-Token": token}) == 403
        assert (
            request(
                "POST",
                "/api/save",
                {
                    "X-Review-Token": token,
                    "Origin": f"http://127.0.0.1:{port}",
                    "Content-Type": "application/json",
                },
            )
            == 400
        )
        assert request("GET", "/../../etc/passwd", {"X-Review-Token": token}) == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_journal_replay_preserves_approved_revision(store):
    store.save("questions", "dev-1", confirm_body(store.get("questions", "dev-1")))
    root = store.work_dir.parent
    store.close()
    restored = ReviewStore(
        root / "questions.jsonl", root / "parsing.jsonl", root / "registry.jsonl", store.work_dir
    )
    assert restored.records[("questions", "dev-1")].annotation_status == "gold"
    assert restored.records[("questions", "dev-1")].version == 2
    restored.close()


def test_browser_decimal_input_resolution_preserves_exact_text():
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    if node is None:
        pytest.skip("Node needed for browser form-type regression")
    source = Path(__file__).parents[1] / "evaluation/review_ui/field_types.js"
    script = """
const assert = require('assert');
const {resolveReviewSchema} = require(process.argv[1]);
const decimal = {anyOf:[{type:'number'},{type:'string',pattern:'decimal'}]};
assert.equal(resolveReviewSchema(decimal, {}).type, 'string');
const exact = '0.123456789012345678901234567890';
assert.equal(String(exact), exact);
assert.equal(resolveReviewSchema({anyOf:[{type:'integer'},{type:'null'}]}, {}).type, 'integer');
"""
    result = subprocess.run(
        [node, "-e", script, str(source)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_heldout_questions_cannot_enter_m0_review_app(store):
    root = store.work_dir.parent
    path = root / "questions.jsonl"
    rows = [json.loads(row) for row in path.read_text().splitlines()]
    rows[0]["split"] = "held_out"
    write_jsonl(path, rows)
    with pytest.raises(ValueError, match="held-out questions isolated"):
        ReviewStore(path, root / "parsing.jsonl", root / "registry.jsonl", root / "other-work")


def test_second_process_writer_refused_without_touching_exports_or_history(store):
    import subprocess
    import sys
    from pathlib import Path

    store.save("questions", "dev-1", confirm_body(store.get("questions", "dev-1")))
    tracked = [
        store.journal,
        store.work_dir / "questions-reviewed.jsonl",
        store.work_dir / "parsing-reviewed.jsonl",
    ]
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in tracked]
    root = store.work_dir.parent
    script = """
import sys
from pathlib import Path
from evaluation.review_server import ReviewStore
root=Path(sys.argv[1])
try:
    ReviewStore(root/'questions.jsonl',root/'parsing.jsonl',root/'registry.jsonl',root/'work')
except ValueError as exc:
    assert 'active writer' in str(exc)
    print('second writer refused')
else:
    raise AssertionError('second process acquired review directory')
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(root)],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert before == [(p.read_bytes(), p.stat().st_mtime_ns) for p in tracked]


def test_failed_initialization_releases_writer_lock(store):
    root = store.work_dir.parent
    path = root / "invalid.jsonl"
    path.write_text("invalid JSON")
    target = root / "failed-init-work"
    with pytest.raises(ValueError):
        ReviewStore(path, root / "parsing.jsonl", root / "registry.jsonl", target)
    recovered = ReviewStore(
        root / "questions.jsonl", root / "parsing.jsonl", root / "registry.jsonl", target
    )
    recovered.close()


def test_server_close_and_bind_failure_release_store_ownership(store):
    import socket

    root = store.work_dir.parent
    server, _ = make_server(store, port=0)
    server.server_close()
    reopened = ReviewStore(
        root / "questions.jsonl", root / "parsing.jsonl", root / "registry.jsonl", root / "work"
    )
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        with pytest.raises(OSError):
            make_server(reopened, port=occupied.getsockname()[1])
    final = ReviewStore(
        root / "questions.jsonl", root / "parsing.jsonl", root / "registry.jsonl", root / "work"
    )
    final.close()
    with pytest.raises(ValueError, match="closed"):
        store.save("questions", "dev-1", {})
