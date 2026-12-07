"""Synthetic contract tests; these do not measure actual financial parsing quality."""

import pytest

from scripts.inventory_pages import select_groups
from scripts.qualify_parsers import conversion_succeeded, normalized_bbox, qualification_pages


def synthetic_pages():
    return [
        {
            "document_version_id": f"synthetic-{d}",
            "sha256": "a" * 64,
            "path": "synthetic.pdf",
            "page_index": p,
            "candidate_flags": ["numeric_dense"],
            "number_tokens": p * 10,
            "drawing_items": 30,
        }
        for d in range(15)
        for p in range(8)
    ]


def test_parsing_groups_do_not_share_pages_and_keep_neighbor_pairs_together():
    groups = select_groups(synthetic_pages())
    seen = set()
    for group in groups:
        for page in group["page_indices"]:
            key = (group["document_version_id"], page)
            assert key not in seen
            seen.add(key)
        assert group["review_status"] == "unreviewed"
        assert group["human_review"] is None
    assert len(seen) == 25
    assert {g["split"] for g in groups} == {"dev", "heldout"}
    assert select_groups(list(reversed(synthetic_pages()))) == groups


def test_qualification_never_exposes_heldout_pages():
    groups = select_groups(synthetic_pages())
    selected = qualification_pages(groups, 6)
    heldout_ids = {g["group_id"] for g in groups if g["split"] == "heldout"}
    assert len(selected) == 6
    assert not heldout_ids.intersection(p["group_id"] for p in selected)


def test_qualification_refuses_to_fill_shortage_with_heldout():
    groups = select_groups(synthetic_pages())
    for group in groups:
        group["split"] = "heldout"
    with pytest.raises(ValueError, match="Not enough dev"):
        qualification_pages(groups, 6)


def test_bbox_coordinates_are_normalized_only_in_declared_bounds():
    assert normalized_bbox([10, 20, 80, 160], 100, 200) == [0.1, 0.1, 0.8, 0.8]
    for box, width, height in [
        ([-1, 0, 10, 10], 100, 100),
        ([0, 0, 101, 10], 100, 100),
        ([10, 0, 0, 10], 100, 100),
        ([0, 0, 1, 1], 0, 100),
    ]:
        with pytest.raises(ValueError):
            normalized_bbox(box, width, height)


def test_native_pdf_text_and_ruled_table_preserve_signed_cell_values(tmp_path):
    import pymupdf

    from scripts.qualify_parsers import p0, p1

    path = tmp_path / "synthetic-contract-only.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=300, height=200)
        for x in [40, 140, 260]:
            page.draw_line((x, 40), (x, 130))
        for y in [40, 70, 100, 130]:
            page.draw_line((40, y), (260, y))
        for y, row in zip(
            [60, 90, 120], [["Year", "Value"], ["2024", "-10.50"], ["2025", "20.00"]]
        ):
            for x, value in zip([50, 150], row):
                page.insert_text((x, y), value, fontsize=10)
        doc.save(path)
    baseline = p0(str(path), 0)
    assert "-10.50" in baseline["text"]
    assert baseline["page_index"] == 0
    assert "tables" not in baseline
    structure = p1(str(path), 0)
    assert structure["tables"][0]["rows"] == [
        ["Year", "Value"],
        ["2024", "-10.50"],
        ["2025", "20.00"],
    ]
    assert structure["tables"][0]["structure_trust"] == "unreviewed"
    assert structure["tables"][0]["unit"] is None
    assert all(0 <= x <= 1 for x in structure["tables"][0]["normalized_bbox"])


def test_docling_partial_success_is_not_full_qualification_execution_success():
    assert conversion_succeeded("success")
    for status in ["partial_success", "failure", "ConversionStatus.PARTIAL_SUCCESS", ""]:
        assert not conversion_succeeded(status)


def test_different_pdf_versions_of_same_report_family_stay_in_same_split():
    pages = synthetic_pages()
    for row in pages:
        row["dependency_family"] = (
            "shared-company-report-year"
            if row["document_version_id"] in {"synthetic-0", "synthetic-1"}
            else row["document_version_id"]
        )
    groups = select_groups(pages)
    splits = {g["split"] for g in groups if g["dependency_family"] == "shared-company-report-year"}
    assert len(splits) == 1


def test_qualification_keeps_a_neighbor_pair_whole_within_page_budget():
    groups = select_groups(synthetic_pages())
    selected = qualification_pages(groups, 5)
    ids = [p["group_id"] for p in selected]
    pairs = [g for g in groups if g["split"] == "dev" and len(g["page_indices"]) == 2]
    assert pairs[0]["group_id"] in ids
    for pair in pairs:
        assert ids.count(pair["group_id"]) in {0, 2}
