"""Locate candidate PDF pages for human annotation; never populate gold.

Run after acquisition. Excerpts remain local under artifacts/annotation/.
Search is a keyword heuristic and does not establish metric/period/scope identity.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pymupdf


def search_terms(record: dict) -> list[str]:
    text = record["question"]
    if "研发" in text:
        return ["研发投入", "研发费用", "营业收入"]
    if "现金流量" in text:
        return ["经营活动产生的现金流量净额", "经营活动现金流量净额"]
    if "合营" in text:
        return ["合营企业", "经营情况讨论与分析", "管理层讨论与分析"]
    if "转型" in text:
        return ["转型", "风险", "经营计划"]
    if "风险" in text:
        return ["境外", "海外", "风险"]
    if "境外" in text:
        return ["境外", "海外", "国际化"]
    if "经营变化" in text:
        return ["经营情况讨论与分析", "管理层讨论与分析", "经营情况"]
    if "利润" in text:
        return ["净利润", "利润总额", "归属于上市公司股东"]
    return ["营业收入", "主要会计数据"]


def prepare(drafts: Path, registry_path: Path, output: Path) -> dict:
    questions = [json.loads(line) for line in drafts.read_text().splitlines() if line.strip()]
    registry = [json.loads(line) for line in registry_path.read_text().splitlines() if line.strip()]
    pages_by_document = {}
    for document in registry:
        path = Path(document["local_path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != document["sha256"]:
            raise ValueError(f"PDF hash mismatch: {path}")
        with pymupdf.open(path) as pdf:
            pages_by_document[document["document_version_id"]] = [
                (page.get_text(), page.rect.width, page.rect.height, page.rotation) for page in pdf
            ]
    output.mkdir(parents=True, exist_ok=True)
    run_at = datetime.now(UTC).isoformat()
    queue = []
    for question in questions:
        candidates = []
        out_of_scope = "out_of_scope" in question["difficulty_tags"]
        source_conflict = "source_policy" in question["difficulty_tags"]
        for document in registry:
            if out_of_scope:
                continue
            if source_conflict:
                selected = document["company_id"] == "002594.SZ" and document["report_year"] == 2024
            else:
                selected = (
                    document["company_id"] in question["company_ids"]
                    and str(document["report_year"]) in question["data_periods"]
                )
            if not selected:
                continue
            terms = search_terms(question)
            scored = []
            for index, (raw, width, height, rotation) in enumerate(
                pages_by_document[document["document_version_id"]]
            ):
                compact = re.sub(r"\s+", "", raw)
                hits = {term: compact.count(term) for term in terms if term in compact}
                if not hits:
                    continue
                # Prefer multiple target terms; large counts are capped to avoid
                # a repeated footnote overwhelming a useful financial statement.
                score = sum(min(count, 4) for count in hits.values()) + 3 * len(hits)
                if "目录" in compact[:100]:
                    score -= 10
                scored.append((score, index, raw, width, height, rotation, hits))
            for score, index, raw, width, height, rotation, hits in sorted(
                scored, key=lambda row: (-row[0], row[1])
            )[:3]:
                candidates.append(
                    {
                        "document_version_id": document["document_version_id"],
                        "sha256": document["sha256"],
                        "local_pdf": document["local_path"],
                        "company_id": document["company_id"],
                        "report_year": document["report_year"],
                        "pdf_page_index": index,
                        "pdf_viewer_page": index + 1,
                        "page_width": width,
                        "page_height": height,
                        "rotation": rotation,
                        "page_count": len(pages_by_document[document["document_version_id"]]),
                        "keyword_hits": hits,
                        "heuristic_score": score,
                        "raw_page_text": raw,
                        "status": "candidate_only_not_gold",
                    }
                )
        queue.append(
            {
                "schema_version": "m0.review-queue.v1",
                "prepared_at": run_at,
                "question_id": question["question_id"],
                "question": question["question"],
                "dependency_group": question["dependency_group"],
                "annotation_status": "needs_human_review",
                "candidate_pages": candidates,
                "warnings": [
                    "自动关键词定位；未核验表头、单位、数据期间、口径或可答性。",
                    "相同报告年度不是数据期间保证；后续报告的比较期和更正关系需补查。",
                    "请回原始PDF核验；这些文本不是独立gold，不得计算准确率。",
                ]
                + (["这是范围外请求，无需杜撰财务证据。"] if out_of_scope else [])
                + (
                    ["候选页仅来自被允许的比亚迪2024年报，不扩大资料限制。"]
                    if source_conflict
                    else []
                ),
            }
        )
    queue_path = output / "dev-review-queue.jsonl"
    with queue_path.open("x") as stream:
        for row in queue:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {
        "prepared_at": run_at,
        "questions": len(queue),
        "questions_with_candidate_pages": sum(bool(row["candidate_pages"]) for row in queue),
        "candidate_page_references": sum(len(row["candidate_pages"]) for row in queue),
        "human_gold": 0,
        "output": str(queue_path),
        "source_registry_sha256": hashlib.sha256(registry_path.read_bytes()).hexdigest(),
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", type=Path, default=Path("evaluation/dev-drafts.jsonl"))
    parser.add_argument("--registry", type=Path, default=Path("data/registry.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.drafts, args.registry, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
