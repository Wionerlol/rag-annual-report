"""Read-only M0 PDF opening checks and the BYD2025 wrapper comparison.

Requires PyMuPDF. Outputs metadata and booleans, never extracted report text.
This is automated evidence, not human gold review or visual equivalence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

import pymupdf

WRAPPER_ID = "1225046995"
A_SHARE_ID = "1225045351"


def compact(text: str) -> str:
    return "".join(text.split())


def inspect(registry: Path) -> dict:
    records = [json.loads(line) for line in registry.read_text().splitlines()]
    results = []
    for record in records:
        path = Path(record["local_path"])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        with pymupdf.open(path) as document:
            opening = compact("".join(document[i].get_text() for i in range(min(3, len(document)))))
            results.append(
                {
                    "document_version_id": record["document_version_id"],
                    "announcement_id": record["announcement_id"],
                    "company_id": record["company_id"],
                    "report_year": record["report_year"],
                    "page_count": len(document),
                    "sha256_matches_registry": digest == record["sha256"],
                    "bytes_match_registry": path.stat().st_size == record["bytes"],
                    "needs_password": document.needs_pass,
                    "opening_mentions_year": str(record["report_year"]) in opening,
                    "opening_mentions_company": record["company_name"] in opening,
                    "opening_mentions_annual_report": "年度报告" in opening
                    or "年度報告" in opening,
                    "human_reviewed": False,
                }
            )
    by_announcement = {record["announcement_id"]: record for record in records}
    wrapper_record = by_announcement[WRAPPER_ID]
    a_share_record = by_announcement[A_SHARE_ID]
    with (
        pymupdf.open(wrapper_record["local_path"]) as wrapper,
        pymupdf.open(a_share_record["local_path"]) as a_share,
    ):
        wrapper_cover = compact(wrapper[0].get_text())
        aligned = len(wrapper) == len(a_share) + 1
        differences = [
            i
            for i in range(len(a_share))
            if i + 1 >= len(wrapper) or wrapper[i + 1].get_text() != a_share[i].get_text()
        ]
        comparison = {
            "wrapper_document_version_id": wrapper_record["document_version_id"],
            "underlying_document_version_id": a_share_record["document_version_id"],
            "wrapper_pages": len(wrapper),
            "a_share_pages": len(a_share),
            "comparison": "PyMuPDF get_text default exact equality; wrapper page index i+1 vs A-share i",
            "equal_text_pages": len(a_share) - len(differences),
            "compared_pages": len(a_share),
            "nonmatching_a_share_page_indices": differences,
            "one_extra_wrapper_page": aligned,
            "cover_mentions_overseas_regulatory_announcement": any(
                marker in wrapper_cover for marker in ("海外監管公告", "海外监管公告")
            ),
            "cover_mentions_szse": any(
                marker in wrapper_cover for marker in ("深圳證券交易所", "深圳证券交易所")
            ),
            "visual_byte_equivalence_verified": False,
            "human_reviewed": False,
            "correction_or_supersession_asserted": False,
        }
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "pymupdf_version": pymupdf.VersionBind,
        "python_version": platform.python_version(),
        "registry_sha256": hashlib.sha256(registry.read_bytes()).hexdigest(),
        "opening_checks": results,
        "byd2025_wrapper_comparison": comparison,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path("data/registry.jsonl"))
    parser.add_argument(
        "--output", type=Path, required=True, help="New output file; never overwritten"
    )
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Choose a new output path: {args.output}")
    report = inspect(args.registry)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    opening_ok = all(
        row["sha256_matches_registry"] and row["bytes_match_registry"] and not row["needs_password"]
        for row in report["opening_checks"]
    )
    comparison = report["byd2025_wrapper_comparison"]
    print(
        json.dumps(
            {
                "opened_documents": len(report["opening_checks"]),
                "integrity_passed": opening_ok,
                "equal_text_pages": comparison["equal_text_pages"],
                "compared_pages": comparison["compared_pages"],
                "output": str(args.output),
            }
        )
    )
    return int(
        not opening_ok
        or not comparison["one_extra_wrapper_page"]
        or bool(comparison["nonmatching_a_share_page_indices"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
