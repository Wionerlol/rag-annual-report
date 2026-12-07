"""Synthetic fixtures test annotation integrity; no financial gold claims."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from evaluation.__main__ import load_records, main
from evaluation.contracts import (
    ParsingPageGroup,
    Question,
    SourceAnchor,
    validate_partition,
    validate_source_bounds,
)


def question():
    return {
        "question_id": "synthetic-1",
        "version": 1,
        "split": "dev",
        "dependency_group": "synthetic-evidence",
        "task_type": "exact_fact",
        "question": "Synthetic contract fixture only",
        "company_ids": ["SYNTHETIC"],
        "data_periods": ["2025"],
        "report_policy": "explicit synthetic source",
        "required_scope": "synthetic consolidated",
        "ground_truth": {
            "answer": [
                {
                    "item_id": "i1",
                    "description": "fixture amount",
                    "company_ids": ["SYNTHETIC"],
                    "data_periods": ["2025"],
                    "metric_or_topic": "synthetic metric",
                    "reporting_scope": "synthetic",
                    "allowed_values": ["10"],
                    "unit": "synthetic unit",
                    "absolute_tolerance": "0",
                    "relative_tolerance": "0",
                    "evidence_requirement_ids": ["e1"],
                }
            ],
            "anchors": [
                {
                    "anchor_id": "a1",
                    "document_version_id": "synthetic-doc",
                    "sha256": "a" * 64,
                    "page_index": 0,
                    "exact_text": "10",
                    "context_requirements": ["synthetic metric", "2025", "synthetic unit"],
                }
            ],
            "evidence": [
                {
                    "requirement_id": "e1",
                    "description": "fixture evidence",
                    "alternatives": [["a1"]],
                }
            ],
            "reasoning": {"applicable": False, "rationale": "direct synthetic fixture"},
            "behavior": {"expected_status": "ANSWER", "success_conditions": ["fixture only"]},
        },
    }


def reviewed_question():
    payload = question()
    draft = Question.model_validate(payload)
    payload["annotation_status"] = "gold"
    payload["reviews"] = [
        {
            "actor_type": "human",
            "reviewer": "SYNTHETIC TEST FIXTURE",
            "reviewed_at": datetime.now(UTC).isoformat(),
            "record_version": 1,
            "content_sha256": draft.content_hash(),
            "original_pdf_checked": True,
            "checked_fields": ["question", "answer", "evidence", "reasoning", "behavior"],
            "elapsed_seconds": 1,
            "notes": "Synthetic audit fixture, not a real review",
        }
    ]
    return payload


def test_unreviewed_gold_rejected():
    payload = question()
    payload["annotation_status"] = "gold"
    with pytest.raises(ValidationError, match="human PDF review"):
        Question.model_validate(payload)


def test_review_binds_all_truths_and_version():
    payload = reviewed_question()
    Question.model_validate(payload)
    payload["ground_truth"]["answer"][0]["allowed_values"] = ["11"]
    with pytest.raises(ValidationError, match="human PDF review"):
        Question.model_validate(payload)


@pytest.mark.parametrize("change", ["missing_field", "agent", "old_version"])
def test_incomplete_or_nonhuman_audit_rejected(change):
    payload = reviewed_question()
    if change == "missing_field":
        payload["reviews"][0]["checked_fields"].remove("reasoning")
    elif change == "agent":
        payload["reviews"][0]["actor_type"] = "agent"
    else:
        payload["reviews"][0]["record_version"] = 2
    with pytest.raises(ValidationError):
        Question.model_validate(payload)


def test_and_or_evidence_references_must_exist():
    payload = question()
    payload["ground_truth"]["evidence"][0]["alternatives"] = [["a1"], ["missing", "a1"]]
    with pytest.raises(ValidationError, match="unknown original anchors"):
        Question.model_validate(payload)


def test_pages_hash_and_asof_checked_against_registry():
    row = Question.model_validate(question())
    registry = {
        "synthetic-doc": {"sha256": "a" * 64, "page_count": 1, "disclosed_at": "2026-03-01"}
    }
    validate_source_bounds([row], registry)
    row.as_of_date = datetime(2025, 12, 31).date()
    with pytest.raises(ValueError, match="later than as-of"):
        validate_source_bounds([row], registry)
    row.as_of_date = None
    registry["synthetic-doc"]["page_count"] = 0
    with pytest.raises(ValueError, match="page count"):
        validate_source_bounds([row], registry)
    registry["synthetic-doc"]["sha256"] = "b" * 64
    with pytest.raises(ValueError, match="hash mismatch"):
        validate_source_bounds([row], registry)


def test_shared_question_dependencies_cannot_cross_splits():
    a = Question.model_validate(question())
    payload = question()
    payload.update(question_id="synthetic-2", split="held_out")
    with pytest.raises(ValueError, match="crosses splits"):
        validate_partition([a, Question.model_validate(payload)])


def test_parsing_cross_page_group_and_shared_pages_cannot_leak():
    payload = {
        "group_id": "p1",
        "dependency_family": "synthetic-family",
        "split": "parsing_dev",
        "document_version_id": "d1",
        "sha256": "a" * 64,
        "page_indices": [2, 3],
        "difficulty_tags": ["cross_page"],
        "selection_reason": "synthetic fixture",
    }
    a = ParsingPageGroup.model_validate(payload)
    payload.update(group_id="p2", split="parsing_test", page_indices=[3, 4])
    with pytest.raises(ValueError, match="page crosses"):
        validate_partition([a, ParsingPageGroup.model_validate(payload)])


def test_parsing_family_cannot_cross_splits_even_without_shared_pages():
    payload = {
        "group_id": "p1",
        "dependency_family": "synthetic-family",
        "split": "parsing_dev",
        "document_version_id": "d1",
        "sha256": "a" * 64,
        "page_indices": [1],
        "difficulty_tags": ["table"],
        "selection_reason": "fixture",
    }
    a = ParsingPageGroup.model_validate(payload)
    payload.update(group_id="p2", split="parsing_test", page_indices=[200])
    with pytest.raises(ValueError, match="dependency group crosses"):
        validate_partition([a, ParsingPageGroup.model_validate(payload)])


def test_bad_coordinate_and_parser_ids_rejected():
    anchor = question()["ground_truth"]["anchors"][0]
    anchor["bbox"] = [0.8, 0.2, 0.3, 0.4]
    with pytest.raises(ValidationError, match="normalized rectangle"):
        SourceAnchor.model_validate(anchor)
    anchor.pop("bbox")
    anchor["chunk_id"] = "parser-specific-not-gold"
    with pytest.raises(ValidationError, match="Extra inputs"):
        SourceAnchor.model_validate(anchor)


def test_35_drafts_are_explicitly_unreviewed_and_cover_matrix():
    records = load_records([Path("evaluation/dev-drafts.jsonl")], "questions")
    assert len(records) == 35
    assert {r.task_type for r in records} == {
        "exact_fact",
        "business_understanding",
        "cross_year_calculation",
        "cross_company",
        "synthesis_risk",
        "ambiguity_insufficient",
    }
    assert {company for r in records for company in r.company_ids} == {
        "002594.SZ",
        "601633.SH",
        "600104.SH",
        "601238.SH",
        "000625.SZ",
    }
    assert all(r.ground_truth is None and r.annotation_status == "draft" for r in records)


def test_copy_does_not_make_old_review_current():
    payload = copy.deepcopy(reviewed_question())
    payload["version"] = 2
    with pytest.raises(ValidationError, match="human PDF review"):
        Question.model_validate(payload)


def test_freeze_rejects_unreviewed_and_does_not_write(tmp_path, monkeypatch):
    dataset = tmp_path / "draft.jsonl"
    dataset.write_text(json.dumps(question()) + "\n")
    registry = tmp_path / "registry.jsonl"
    registry.write_text(
        json.dumps({"document_version_id": "synthetic-doc", "sha256": "a" * 64, "page_count": 1})
        + "\n"
    )
    output = tmp_path / "freeze.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "evaluation",
            "freeze",
            str(dataset),
            "--registry",
            str(registry),
            "--output",
            str(output),
        ],
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    assert not output.exists()


def test_zero_records_fail_instead_of_qualifying(tmp_path, monkeypatch):
    dataset = tmp_path / "empty.jsonl"
    dataset.write_text("")
    monkeypatch.setattr("sys.argv", ["evaluation", "validate", str(dataset)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1


def test_incomplete_heldout_cannot_freeze(tmp_path, monkeypatch):
    payload = reviewed_question()
    payload.update(split="held_out", annotation_status="draft")
    payload["reviews"][0]["content_sha256"] = Question.model_validate(payload).content_hash()
    payload["annotation_status"] = "gold"
    dataset = tmp_path / "held-out.jsonl"
    dataset.write_text(json.dumps(payload) + "\n")
    registry = tmp_path / "registry.jsonl"
    registry.write_text(
        json.dumps({"document_version_id": "synthetic-doc", "sha256": "a" * 64, "page_count": 1})
        + "\n"
    )
    output = tmp_path / "freeze.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "evaluation",
            "freeze",
            str(dataset),
            "--registry",
            str(registry),
            "--output",
            str(output),
        ],
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    assert not output.exists()
