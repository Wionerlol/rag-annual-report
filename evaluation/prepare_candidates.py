"""Private, reproducible M0 candidate enrichment. Never creates human reviews/gold."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Literal

import pymupdf
from pydantic import BaseModel, ConfigDict, model_validator

from evaluation.contracts import ParsingPageGroup, Question
from evaluation.prepare_review_queue import search_terms

NUMBER = re.compile(r"[-−]?\d[\d,]*\.\d+(?:%)?")


def load(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def nearby_rows(text, labels):
    """Extract raw adjacent numeric tokens only; identity still requires PDF review."""
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    results = []
    for i, line in enumerate(lines):
        if any(label in re.sub(r"\s+", "", line) for label in labels):
            context = "\n".join(lines[max(0, i - 3) : i + 7])
            values = NUMBER.findall("\n".join(lines[i : i + 5]))
            results.append(
                {
                    "label": line,
                    "numeric_tokens": values,
                    "context": context,
                    "identity_verified": False,
                }
            )
    return results


def source_anchor(document, page_index, text, anchor_id):
    return {
        "anchor_id": anchor_id,
        "document_version_id": document["document_version_id"],
        "sha256": document["sha256"],
        "page_index": page_index,
        "exact_text": text,
        "context_requirements": [
            "公司与报告版本",
            "指标行及年度列",
            "单位/币种与合并口径",
            "附注与调整比较期（如有）；人工确认",
        ],
        "bbox": None,
    }


def prepare(drafts, registry_path, parsing_path, output):
    registry = load(registry_path)
    output.mkdir(parents=True, exist_ok=False)
    images = output / "images"
    images.mkdir()
    # The HK wrapper remains registered but is not selected as default evidence.
    selected = [r for r in registry if r.get("announcement_id") != "1225046995"]
    documents = {}
    for r in registry:
        path = Path(r["local_path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != r["sha256"]:
            raise ValueError("source hash mismatch")
        documents[r["document_version_id"]] = r
    texts = {}
    for r in selected:
        with pymupdf.open(r["local_path"]) as pdf:
            texts[r["document_version_id"]] = [p.get_text() for p in pdf]
    materials, enriched = [], []
    for question in map(Question.model_validate, load(drafts)):
        q = question.model_dump(mode="json")
        if question.split != "dev" or question.reviews:
            raise ValueError("candidate enrichment accepts unreviewed dev drafts only")
        anchors, answers, requirements, page_materials = [], [], [], []
        terms = search_terms(q)
        behavior = "ANSWER"
        reason = None
        if "out_of_scope" in question.difficulty_tags:
            behavior, reason = "OUT_OF_SCOPE", "股价确定性预测超出年报研究产品范围。"
        elif "source_policy" in question.difficulty_tags:
            behavior, reason = (
                "CLARIFY",
                "允许资料仅比亚迪2024原始年报，与长城2025请求冲突；需要用户调整许可。",
            )
        elif "ambiguity" in question.difficulty_tags:
            behavior, reason = (
                "CLARIFY",
                "利润可能指营业利润、利润总额、净利润或归母净利润，需明确指标与统计口径。",
            )
        for r in selected:
            if behavior != "ANSWER":
                continue
            if (
                r["company_id"] not in question.company_ids
                or str(r["report_year"]) not in question.data_periods
            ):
                continue
            scored = []
            for index, text in enumerate(texts[r["document_version_id"]]):
                compact = re.sub(r"\s+", "", text)
                score = sum(min(compact.count(term), 4) + 3 for term in terms if term in compact)
                if "目录" in compact[:100]:
                    score -= 20
                if score > 0:
                    scored.append((score, index, text))
            for _, index, text in sorted(scored, key=lambda v: (-v[0], v[1]))[:2]:
                identifier = f"{question.question_id}-a{len(anchors) + 1}"
                # Preserve the entire page: partial text must not silently drop units/headers.
                anchors.append(source_anchor(r, index, text, identifier))
                requirement = identifier + "-req"
                requirements.append(
                    {
                        "requirement_id": requirement,
                        "description": f"{r['company_name']}{r['report_year']}相关披露（候选，覆盖待核验）",
                        "alternatives": [[identifier]],
                    }
                )
                matches = nearby_rows(text, terms)
                excerpts = [row["context"] for row in matches[:4]]
                if not excerpts:
                    excerpts = [text[:1800]]
                answers.append(
                    {
                        "item_id": identifier + "-answer",
                        "description": "候选披露摘录；需核对是否回答必要研究项，不代表已完成全题",
                        "company_ids": [r["company_id"]],
                        "data_periods": [str(r["report_year"])],
                        "metric_or_topic": question.dependency_group,
                        "reporting_scope": "未核验：以原文表头/附注为准",
                        "required_semantic_conclusions": excerpts,
                        "evidence_requirement_ids": [requirement],
                    }
                )
                filename = f"{r['sha256'][:16]}-p{index}.png"
                image = images / filename
                if not image.exists():
                    with pymupdf.open(r["local_path"]) as pdf:
                        pdf[index].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2)).save(image)
                page_materials.append(
                    {
                        "document_version_id": r["document_version_id"],
                        "page_index": index,
                        "viewer_page": index + 1,
                        "image_path": str(image),
                        "numeric_candidates": matches,
                        "scope_verified": False,
                    }
                )
        gt = None
        if behavior != "ANSWER" or answers:
            gt = {
                "answer": answers,
                "anchors": anchors,
                "evidence": requirements,
                "reasoning": {
                    "applicable": False,
                    "rationale": "N/A：本候选仅包含原文摘录；计算尚未完成，禁止将本状态视为计算题gold。",
                },
                "behavior": {
                    "expected_status": behavior,
                    "success_conditions": [
                        reason
                        or "人工核验所有必要项、数值/单位/期间/口径、事实与判断、完整证据覆盖后才可确认"
                    ],
                    "insufficiency_or_ambiguity_reason": reason,
                },
            }
        q.update(
            annotation_status="needs_human_review",
            ground_truth=gt,
            preparation_notes=q["preparation_notes"]
            + [
                "自动候选摘录与原始数值行已准备；未人工核验，不是gold。",
                "财务数值暂存numeric_candidates，避免把未核验年度/口径的数字写入allowed_values。",
                "计算/归纳完整性仍需补充；原文摘录不能自动代表必要答案项。",
            ],
        )
        # Derive legitimate candidate growth only from explicit same-row operands later;
        # never infer period order from a parser flattened column alone.
        enriched.append(Question.model_validate(q).model_dump(mode="json"))
        materials.append(
            {
                "question_id": question.question_id,
                "pages": page_materials,
                "calculation_candidate": {
                    "formula": "(current-prior)/prior*100"
                    if question.task_type == "cross_year_calculation"
                    else None,
                    "operands_verified": False,
                    "result": None,
                    "warning": "基期<=0需专门业务规则；未验证期间/单位/口径前不计算。",
                },
            }
        )
    parsing = []
    for raw in load(parsing_path):
        group = ParsingPageGroup.model_validate(raw)
        r = documents[group.document_version_id]
        with pymupdf.open(r["local_path"]) as pdf:
            extracted = []
            pages = []
            for index in group.page_indices:
                page = pdf[index]
                extracted.append(page.get_text())
                image = images / f"{r['sha256'][:16]}-p{index}.png"
                if not image.exists():
                    page.get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2)).save(image)
                pages.append(
                    {
                        "document_version_id": r["document_version_id"],
                        "page_index": index,
                        "viewer_page": index + 1,
                        "image_path": str(image),
                    }
                )
        raw.update(
            expected_text="\n\n".join(extracted),
            structural_assertions=[
                "候选待修订：核对原文所有数字、负号、单位、年度表头与行列绑定",
                "候选待修订：邻页是否连续及表头继承必须由原始PDF确认",
            ],
            annotation_status="needs_human_review",
        )
        parsing.append(ParsingPageGroup.model_validate(raw).model_dump(mode="json"))
        materials.append(
            {
                "group_id": group.group_id,
                "pages": pages,
                "warning": "文本为P0候选，不是独立人工标准；勿用此文本为P0评分。",
            }
        )
    for name, rows in [
        ("questions.jsonl", enriched),
        ("parsing-groups.jsonl", parsing),
        ("source-registry.jsonl", registry),
        ("review-materials.jsonl", materials),
    ]:
        (output / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    summary = {
        "questions": len(enriched),
        "with_candidate_ground_truth": sum(r["ground_truth"] is not None for r in enriched),
        "parsing_groups": len(parsing),
        "page_images": len(list(images.glob("*.png"))),
        "human_reviews": 0,
        "numeric_values_verified": 0,
        "output": str(output),
        "inputs": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [drafts, registry_path, parsing_path]
        },
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", type=Path, default=Path("evaluation/dev-drafts.jsonl"))
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--from-v1", type=Path)
    parser.add_argument("--curated-values", type=Path)
    parser.add_argument("--from-v2", type=Path)
    parser.add_argument("--parsing", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.from_v2:
        summary = enrich_v3(args.from_v2, args.output)
    elif args.from_v1:
        if not args.curated_values:
            parser.error("--from-v1 requires private --curated-values seed")
        summary = enrich_v2(args.from_v1, args.output, args.curated_values)
    else:
        if not args.registry or not args.parsing:
            parser.error("--registry and --parsing are required without --from-v1")
        summary = prepare(args.drafts, args.registry, args.parsing, args.output)
    print(json.dumps(summary, ensure_ascii=False))


class CuratedValues(BaseModel):
    """Private annotation seed. Never include real corpus values in public code."""

    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["m0.curated-values.v1"]
    revenue: dict[str, tuple[int, int, str, str, int]]
    rd: dict[str, list[tuple[int, str, str, str]]]
    cash: dict[str, list[tuple[int, int, str, str]]]

    @model_validator(mode="after")
    def numeric_strings(self):
        for rows in [self.revenue.values(), *(self.rd.values()), *(self.cash.values())]:
            for row in rows:
                value = row[2] if isinstance(row[0], int) and isinstance(row[1], int) else row[1]
                if not re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                    raise ValueError("curated amounts must be decimal strings without separators")
                if row[0] < 0:
                    raise ValueError("curated page or year cannot be negative")
        return self


def enrich_v2(v1, output, curated_values):
    """Upgrade inspected numeric rows and concise disclosure candidates; human zero."""
    seed = CuratedValues.model_validate_json(curated_values.read_text())
    registry = load(v1 / "source-registry.jsonl")
    docs = {
        (r["company_id"], r["report_year"]): r
        for r in registry
        if r.get("announcement_id") != "1225046995"
    }
    for document in docs.values():
        if (
            hashlib.sha256(Path(document["local_path"]).read_bytes()).hexdigest()
            != document["sha256"]
        ):
            raise ValueError("source hash mismatch before v2 enrichment")
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    material = {
        r.get("question_id", r.get("group_id")): r for r in load(v1 / "review-materials.jsonl")
    }
    rows = []
    counts = {
        "numeric_questions": 0,
        "candidate_numeric_items": 0,
        "candidate_calculations": 0,
        "qualitative_candidates": 0,
    }
    for q in load(v1 / "questions.jsonl"):
        if q.get("reviews") or q.get("annotation_status") == "gold" or q.get("split") != "dev":
            raise ValueError("v2 enrichment accepts unreviewed dev candidates only")
        q["annotation_status"] = "needs_human_review"
        numeric = []
        if "revenue" in q["dependency_group"]:
            c = q["company_ids"][0]
            year, page, value, unit, data_year = seed.revenue[c]
            numeric = [(c, year, page, value, unit, data_year, "营业收入")]
        elif "研发" in q["question"]:
            for c in q["company_ids"]:
                for page, value, unit, label in seed.rd[c]:
                    if q["task_type"] == "cross_company" and label == "研发费用":
                        continue
                    numeric.append((c, 2025, page, value, unit, 2025, label))
        elif q["task_type"] == "cross_year_calculation":
            c = q["company_ids"][0]
            numeric = [
                (c, y, p, v, u, y, "经营活动产生的现金流量净额") for y, p, v, u in seed.cash[c]
            ]
        gt = q["ground_truth"]
        calculations = []
        if numeric:
            material[q["question_id"]]["pages"] = []
            gt["answer"] = []
            gt["anchors"] = []
            gt["evidence"] = []
            for n, (company, year, index, value, unit, data_year, label) in enumerate(numeric):
                doc = docs[(company, year)]
                with pymupdf.open(doc["local_path"]) as pdf:
                    text = pdf[index].get_text()
                    image = output / "images" / f"{doc['sha256'][:16]}-p{index}.png"
                    if not image.exists():
                        pdf[index].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2)).save(image)
                material[q["question_id"]]["pages"].append(
                    {
                        "document_version_id": doc["document_version_id"],
                        "page_index": index,
                        "viewer_page": index + 1,
                        "image_path": str(image),
                        "numeric_candidates": [
                            {
                                "label": label,
                                "numeric_tokens": [value],
                                "context": text,
                                "identity_verified": False,
                            }
                        ],
                    }
                )
                compact = re.sub(r"[\s,]", "", text)
                if value not in compact:
                    raise ValueError(
                        f"curated value absent from original page: {company} {year} {index} {value}"
                    )
                a = f"{q['question_id']}-numeric-{n + 1}"
                req = a + "-req"
                anchor = source_anchor(doc, index, text, a)
                anchor["context_requirements"] = [
                    label,
                    str(data_year),
                    unit,
                    "公司合并口径，附注及重述适用性需人工确认",
                ]
                gt["anchors"].append(anchor)
                gt["evidence"].append(
                    {
                        "requirement_id": req,
                        "description": f"{company} {data_year} {label}",
                        "alternatives": [[a]],
                    }
                )
                gt["answer"].append(
                    {
                        "item_id": a + "-value",
                        "description": f"{label}：{value}{unit}（候选直接披露）",
                        "company_ids": [company],
                        "data_periods": [str(data_year)],
                        "metric_or_topic": label,
                        "reporting_scope": "公司年度经营/财务披露；合并及业务范围待人审，未自动认定可比",
                        "allowed_values": [value],
                        "unit": unit,
                        "absolute_tolerance": "0"
                        if "." not in value
                        else str(Decimal(1).scaleb(-len(value.split(".")[1])) / 2),
                        "relative_tolerance": "0",
                        "required_semantic_conclusions": [
                            "须说明数据期间、原始单位、来源报告年份；候选容差按原披露最末位半单位，正式冻结前人工确认"
                        ],
                        "evidence_requirement_ids": [req],
                    }
                )
            counts["numeric_questions"] += 1
            counts["candidate_numeric_items"] += len(numeric)
            if q["task_type"] == "cross_year_calculation":
                for prior, current in pairwise(numeric):
                    base, now = Decimal(prior[3]), Decimal(current[3])
                    change = now - base
                    calculations.append(
                        {
                            "prior_data_year": prior[5],
                            "current_data_year": current[5],
                            "prior": str(base),
                            "current": str(now),
                            "unit": prior[4],
                            "difference": str(change),
                            "growth_percent": str((change / base * 100).quantize(Decimal("0.01")))
                            if base > 0
                            else None,
                            "comparability": "pending_human_review",
                            "status": "conditional_candidate_not_validated",
                            "note": "操作数均来自各年原报告；后续调整/重述尚未完成仲裁；不得直接当最终gold。",
                        }
                    )
                gt["reasoning"] = {
                    "applicable": True,
                    "rationale": "候选Decimal计算见review-materials；先核验各期来源及可比性，重述需重新取值。",
                    "formula": "difference=current-prior; growth_rate=(current-prior)/prior*100 only when prior>0 and comparable",
                    "operand_anchor_ids": [a["anchor_id"] for a in gt["anchors"]],
                    "unit_conversion_and_rounding": "按各原文单位，差额保留原始精度；同比以Decimal四舍五入两位；零负基期不套同比。",
                }
                counts["candidate_calculations"] += len(calculations)
            if q["company_ids"] == ["601633.SH"] or (
                "601633.SH" in q["company_ids"] and q["task_type"] == "cross_year_calculation"
            ):
                q["preparation_notes"].append(
                    "2025长城报告含调整后比较期：2024营业收入/现金流与2024原报告不同。当前候选明确保留原报告值，需确认调整原因/适用性后按policy仲裁；不能直接确认默认最新值gold。"
                )
            if "研发" in q["question"]:
                q["preparation_notes"].append(
                    "研发投入包含费用化及资本化；研发费用是损益费用，不能将两者合为同指标；上汽含主要合资企业的汇总研发投入另有附注，不等于表中研发投入合计。"
                )
        elif gt and gt["answer"]:
            # Extract direct attributable sentences, not a full page pretending to be an answer.
            concise = []
            for item in gt["answer"]:
                anchor = next(
                    a
                    for a in gt["anchors"]
                    if a["anchor_id"]
                    in next(
                        e
                        for e in gt["evidence"]
                        if e["requirement_id"] == item["evidence_requirement_ids"][0]
                    )["alternatives"][0]
                )
                text = re.sub(r"\s+", "", anchor["exact_text"])
                terms = search_terms(q)
                sentences = [
                    s + "。"
                    for s in text.split("。")
                    if 35 < len(s) < 550 and any(t in s for t in terms)
                ]
                if sentences:
                    item["required_semantic_conclusions"] = [
                        "报告披露：" + s for s in sentences[:3]
                    ]
                    concise.append(item)
            if concise:
                gt["answer"] = concise
                counts["qualitative_candidates"] += 1
        q["preparation_notes"].append(
            "v2：候选答案及数值来自原始页复核；全部仍待人工确认。真实完整性/重述口径未核验时不得冻结。"
        )
        rows.append(Question.model_validate(q).model_dump(mode="json"))
        material[q["question_id"]]["calculation_candidates"] = calculations
        material[q["question_id"]]["candidate_completeness"] = (
            "numeric_candidates_with_pending_scope_version_review"
            if numeric
            else "behavior_candidate"
            if not gt["answer"]
            else "partial_qualitative_excerpts"
        )
    for filename, data in [
        ("questions.jsonl", rows),
        ("review-materials.jsonl", list(material.values())),
    ]:
        (output / filename).write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data)
        )
    for filename in ["parsing-groups.jsonl", "source-registry.jsonl"]:
        (output / filename).write_bytes((v1 / filename).read_bytes())
    summary = {
        "questions": len(rows),
        "human_reviews": 0,
        "gold": 0,
        **counts,
        "limitations": [
            "数值仍是候选；最新合法披露与重述仲裁待核验",
            "语义题为直接披露摘录候选，综合充分性待审核",
            "解析候选继承v1未人工标准",
        ],
        "inputs_v1": str(v1),
        "curated_seed_schema": seed.schema_version,
        "curated_seed_sha256": hashlib.sha256(curated_values.read_bytes()).hexdigest(),
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def qualitative_sentence_score(question, sentence):
    """Task-specific candidate selection, excluding shareholder/accounting noise."""
    sentence = re.sub(r"\s+", "", sentence)
    if not 45 <= len(sentence) <= 500:
        return 0
    excluded = [
        "股东持有",
        "外资股",
        "股份总数",
        "持股比例",
        "记账本位币",
        "即期汇率折算",
        "折算为人民币",
        "公司自律监管",
        "前瞻性陈述",
        "不构成公司",
        "或有事项",
        "详见本报告",
        "会计政策",
        "公允价值",
        "关联方交易",
        "股息红利",
        "个人所得税",
        "沪港通",
        "深港通",
        "培训计划",
        "培训项目",
    ]
    if any(term in sentence for term in excluded):
        return 0
    if len(re.findall(r"[0-9,.]", sentence)) / len(sentence) > 0.25:
        return 0
    overseas = any(
        term in sentence for term in ["海外", "境外", "国际化", "出海", "关税", "贸易壁垒"]
    )
    operating = any(
        term in sentence
        for term in ["市场", "销量", "销售", "出口", "工厂", "渠道", "经营", "供应链", "业务"]
    )
    risk = any(
        term in sentence
        for term in [
            "风险",
            "挑战",
            "不确定",
            "壁垒",
            "关税",
            "制裁",
            "冲突",
            "摩擦",
            "压力",
            "竞争加剧",
        ]
    )
    if "经营变化" in question and any(
        t in sentence for t in ["力争", "计划", "未来", "将实现", "将持续"]
    ):
        return 0
    if "风险披露" in question:
        return (
            8 + sum(term in sentence for term in ["关税", "汇率", "贸易", "风险", "海外", "境外"])
            if overseas
            and risk
            and operating
            and any(t in sentence for t in ["风险", "壁垒", "关税", "摩擦", "不确定性"])
            else 0
        )
    if "境外业务" in question:
        return (
            5
            + (4 if risk else 0)
            + sum(
                term in sentence
                for term in ["销量", "出口", "工厂", "市场", "渠道", "增长", "风险", "关税"]
            )
            if overseas
            and operating
            and not any(t in sentence for t in ["我国汽车出口", "企业愈加重视"])
            else 0
        )
    if "转型计划" in question and "培训" in sentence:
        return 0
    if "转型计划" in question:
        return (
            6 + sum(term in sentence for term in ["改革", "转型", "计划", "实施", "风险", "本集团"])
            if any(term in sentence for term in ["改革", "转型"])
            and (risk or any(term in sentence for term in ["本集团", "推进", "实施", "计划"]))
            else 0
        )
    if "合营企业" in question:
        return (
            7
            if any(term in sentence for term in ["合营", "合资"])
            and any(
                term in sentence
                for term in ["减少", "下降", "亏损", "压力", "竞争", "销量", "市场"]
            )
            else 0
        )
    return (
        5
        + sum(term in sentence for term in ["本集团", "报告期", "销量", "增长", "下降", "营业收入"])
        if any(term in sentence for term in ["本集团", "本公司", "公司", "报告期"])
        and any(term in sentence for term in ["销量", "营业收入", "利润", "销售", "经营业绩"])
        else 0
    )


def enrich_v3(v2, output):
    registry = load(v2 / "source-registry.jsonl")
    docs = {
        (r["company_id"], r["report_year"]): r
        for r in registry
        if r.get("announcement_id") != "1225046995"
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    material = {
        r.get("question_id", r.get("group_id")): r for r in load(v2 / "review-materials.jsonl")
    }
    records = []
    selected_count = 0
    for q in load(v2 / "questions.jsonl"):
        if q.get("reviews") or q.get("annotation_status") == "gold" or q.get("split") != "dev":
            raise ValueError("v3 enrichment accepts unreviewed dev candidates only")
        q["annotation_status"] = "needs_human_review"
        q["preparation_notes"] = [
            n
            for n in q["preparation_notes"]
            if "未确认年度/口径" not in n
            and "暂存numeric_candidates" not in n
            and "v2：" not in n
            and "计算/归纳完整性仍需补充" not in n
        ]
        gt = q["ground_truth"]
        if q["task_type"] != "cross_year_calculation":
            gt["reasoning"] = {
                "applicable": False,
                "rationale": "N/A：直接披露/语义归纳/行为判断题，不涉及确定性财务计算；不得把披露判断改写为独立验证因果。",
            }
        if q["task_type"] in ["business_understanding", "synthesis_risk"]:
            gt["answer"] = []
            gt["anchors"] = []
            gt["evidence"] = []
            material[q["question_id"]]["pages"] = []
            for company in q["company_ids"]:
                year = int(q["data_periods"][0])
                doc = docs[(company, year)]
                if (
                    hashlib.sha256(Path(doc["local_path"]).read_bytes()).hexdigest()
                    != doc["sha256"]
                ):
                    raise ValueError("PDF source changed")
                choices = []
                with pymupdf.open(doc["local_path"]) as pdf:
                    # Management narrative is in first 80 pages; avoid financial note boilerplate.
                    for index in range(5, min(80, len(pdf))):
                        text = pdf[index].get_text()
                        for sentence in text.split("。"):
                            score = qualitative_sentence_score(q["question"], sentence)
                            if score:
                                choices.append((score, index, sentence + "。"))
                    chosen = []
                    for score, index, sentence in sorted(choices, key=lambda x: (-x[0], x[1])):
                        if sentence in [item[2] for item in chosen]:
                            continue
                        if sum(item[1] == index for item in chosen) >= 1:
                            continue
                        chosen.append((score, index, sentence))
                        if len(chosen) == 3:
                            break
                    for n, (_, index, sentence) in enumerate(chosen):
                        a = f"{q['question_id']}-{company}-s{n}"
                        req = a + "-req"
                        gt["anchors"].append(source_anchor(doc, index, sentence, a))
                        gt["evidence"].append(
                            {
                                "requirement_id": req,
                                "description": "与问题主题相符的公司直接披露句子候选",
                                "alternatives": [[a]],
                            }
                        )
                        gt["answer"].append(
                            {
                                "item_id": a + "-answer",
                                "description": "公司报告直接披露候选（综合充分性待审核）",
                                "company_ids": [company],
                                "data_periods": [str(year)],
                                "metric_or_topic": q["dependency_group"],
                                "reporting_scope": "公司报告披露；管理层陈述/未来计划须逐项区分，尚非独立验证事实",
                                "required_semantic_conclusions": ["报告披露：" + sentence],
                                "evidence_requirement_ids": [req],
                            }
                        )
                        image = output / "images" / f"{doc['sha256'][:16]}-p{index}.png"
                        if not image.exists():
                            pdf[index].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2)).save(image)
                        material[q["question_id"]]["pages"].append(
                            {
                                "document_version_id": doc["document_version_id"],
                                "page_index": index,
                                "viewer_page": index + 1,
                                "image_path": str(image),
                            }
                        )
            if not gt["answer"]:
                raise ValueError(f"no relevant qualitative candidate for {q['question_id']}")
            covered = {company for item in gt["answer"] for company in item["company_ids"]}
            missing = sorted(set(q["company_ids"]) - covered)
            material[q["question_id"]]["missing_company_candidate_evidence"] = missing
            if missing:
                q["preparation_notes"].append(
                    "尚未找到符合当前候选筛选条件的公司证据："
                    + ",".join(missing)
                    + "；不等于年报未披露，需人工补查。"
                )
            selected_count += 1
            q["preparation_notes"].append(
                "v3：按业务/海外经营/合营压力/转型主题筛选直接披露句子，排除股东数量及会计折算噪声；风险、限制与整体覆盖仍须人工审核，未自动认定完整答案。"
            )
        records.append(Question.model_validate(q).model_dump(mode="json"))
    for name, data in [
        ("questions.jsonl", records),
        ("review-materials.jsonl", list(material.values())),
    ]:
        (output / name).write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in data)
        )
    for name in ["parsing-groups.jsonl", "source-registry.jsonl"]:
        (output / name).write_bytes((v2 / name).read_bytes())
    summary = json.loads((v2 / "summary.json").read_text())
    summary.update(
        qualitative_candidates=selected_count, inputs_v2=str(v2), human_reviews=0, gold=0
    )
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    main()
