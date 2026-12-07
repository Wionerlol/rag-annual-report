"""Candidate extraction preserves source context without inventing identity."""

from evaluation.prepare_candidates import nearby_rows, source_anchor


def test_numeric_candidate_retains_sign_unit_and_headers():
    rows = nearby_rows(
        "单位：元\n2025年 2024年\n研发费用\n-1,230.00 950.00\n研发投入\n2,400.00", ["研发费用"]
    )
    assert rows[0]["numeric_tokens"][:2] == ["-1,230.00", "950.00"]
    assert "单位：元" in rows[0]["context"]
    assert not rows[0]["identity_verified"]


def test_numeric_candidate_does_not_infer_missing_values():
    rows = nearby_rows("研发费用\n—\n未披露", ["研发费用"])
    assert rows[0]["numeric_tokens"] == []


def test_source_anchor_keeps_original_page_identity():
    doc = {"document_version_id": "sha256:" + "a" * 64, "sha256": "a" * 64}
    anchor = source_anchor(doc, 7, "实际原文\n单位：亿元", "a1")
    assert anchor["page_index"] == 7
    assert anchor["bbox"] is None
    assert anchor["exact_text"] == "实际原文\n单位：亿元"


def test_v2_numeric_candidate_preserves_data_year_and_never_reviews(tmp_path, monkeypatch):
    import json

    import pymupdf

    from evaluation.prepare_candidates import enrich_v2

    source = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((30, 30), "2025 2023 Revenue CNY 123456.78")
        pdf.save(source)
    digest = __import__("hashlib").sha256(source.read_bytes()).hexdigest()
    registry = [
        {
            "company_id": "002594.SZ",
            "report_year": 2025,
            "sha256": digest,
            "document_version_id": "sha256:" + digest,
            "local_path": str(source),
            "page_count": 1,
        }
    ]
    v1 = tmp_path / "v1"
    v1.mkdir()
    question = {
        "question_id": "dev-001",
        "version": 1,
        "split": "dev",
        "dependency_group": "002594.SZ-revenue",
        "task_type": "exact_fact",
        "question": "2023 revenue",
        "company_ids": ["002594.SZ"],
        "data_periods": ["2023"],
        "report_policy": "latest legal",
        "required_scope": "consolidated",
        "preparation_notes": [],
        "ground_truth": {
            "answer": [],
            "anchors": [],
            "evidence": [],
            "reasoning": {"applicable": False, "rationale": "not calculation"},
            "behavior": {"expected_status": "ANSWER", "success_conditions": ["inspect PDF"]},
        },
    }
    for name, rows in [
        ("questions.jsonl", [question]),
        ("source-registry.jsonl", registry),
        ("parsing-groups.jsonl", []),
        ("review-materials.jsonl", [{"question_id": "dev-001", "pages": []}]),
    ]:
        (v1 / name).write_text("".join(json.dumps(row) + "\n" for row in rows))
    seed = tmp_path / "synthetic-seed.json"
    seed.write_text(
        json.dumps(
            {
                "schema_version": "m0.curated-values.v1",
                "revenue": {"002594.SZ": [2025, 0, "123456.78", "元", 2023]},
                "rd": {},
                "cash": {},
            }
        )
    )
    enrich_v2(v1, tmp_path / "out", seed)
    record = json.loads((tmp_path / "out/questions.jsonl").read_text())
    assert record["ground_truth"]["answer"][0]["allowed_values"] == ["123456.78"]
    assert record["ground_truth"]["answer"][0]["data_periods"] == ["2023"]
    assert record["reviews"] == []
    assert record["annotation_status"] == "needs_human_review"


def test_qualitative_selection_excludes_shareholder_and_tax_noise():
    from evaluation.prepare_candidates import qualitative_sentence_score

    shareholder = "其中A股股东持有普通股总数，境外上市外资股股东持有股份，比例为40%，海外市场业务的相关持股说明。"
    tax = "沪港通投资者通过香港股票市场取得股息红利由本公司代扣个人所得税，境外投资者应注意相关税务政策风险。"
    assert qualitative_sentence_score("境外业务有哪些进展与限制", shareholder) == 0
    assert qualitative_sentence_score("海外经营风险披露", tax) == 0


def test_risk_candidate_requires_actual_risk_instead_of_sales_goal():
    from evaluation.prepare_candidates import qualitative_sentence_score

    goal = "举全集团之力支持国际化业务发展，夯实出海体系与能力，挑战2026年实现海外销量25万辆的目标，推动市场增长。"
    risk = "海外市场经营仍面临贸易壁垒及关税增加的不确定性风险，可能影响公司出口竞争力，需持续关注目标市场政策变化。"
    assert qualitative_sentence_score("海外经营风险披露", goal) == 0
    assert qualitative_sentence_score("海外经营风险披露", risk) > 0
