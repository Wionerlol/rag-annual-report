"""Selection is a source policy; it must not silently hide unknown duplicates."""

import pytest

from scripts.select_corpus import COMPANIES, PRIMARY, WRAPPER, select


def fixture():
    rows = [
        {"company_id": c, "report_year": y, "document_version_id": f"{c}:{y}", "sha256": "test"}
        for c in sorted(COMPANIES)
        for y in (2023, 2024, 2025)
    ]
    next(r for r in rows if r["company_id"] == "002594.SZ" and r["report_year"] == 2025)[
        "document_version_id"
    ] = PRIMARY
    rows.append(
        {
            "company_id": "002594.SZ",
            "report_year": 2025,
            "document_version_id": WRAPPER,
            "sha256": "test",
        }
    )
    comparison = {
        "wrapper_document_version_id": WRAPPER,
        "underlying_document_version_id": PRIMARY,
        "equal_text_pages": 268,
        "compared_pages": 268,
        "nonmatching_a_share_page_indices": [],
    }
    return rows, comparison


def test_selects_fifteen_and_retains_wrapper_relationship():
    rows, comparison = fixture()
    result = select(rows, comparison)
    assert len(result["selected"]) == 15
    assert result["related_excluded"][0]["raw_document_retained"]
    assert WRAPPER not in {r["document_version_id"] for r in result["selected"]}


def test_unknown_duplicate_is_not_arbitrarily_resolved():
    rows, comparison = fixture()
    rows.append({**rows[0], "document_version_id": "new-unknown-version"})
    with pytest.raises(ValueError, match="duplicate"):
        select(rows, comparison)


def test_mismatched_wrapper_evidence_cannot_authorize_exclusion():
    rows, comparison = fixture()
    comparison["equal_text_pages"] = 267
    with pytest.raises(ValueError, match="evidence"):
        select(rows, comparison)


def test_duplicate_wrapper_record_rejected():
    rows, comparison = fixture()
    rows.append(dict(rows[-1]))
    with pytest.raises(ValueError, match="duplicate"):
        select(rows, comparison)
