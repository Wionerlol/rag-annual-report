"""Select M0 primary sources without deleting original document versions."""

import argparse
import datetime
import json
from pathlib import Path

WRAPPER = "sha256:c3f3091b5b59f7450e1c0f4f6034f19c0dd390a5d9cd11c7a32612612bdc3931"
PRIMARY = "sha256:710d8b2e08e37ba521f1c4071d2c3e2369d3cadabc21a45073215d9f72138b0b"
COMPANIES = {"002594.SZ", "601633.SH", "600104.SH", "601238.SH", "000625.SZ"}


def select(records, comparison):
    if (
        comparison["wrapper_document_version_id"] != WRAPPER
        or comparison["underlying_document_version_id"] != PRIMARY
        or comparison["equal_text_pages"] != 268
        or comparison["compared_pages"] != 268
        or comparison["nonmatching_a_share_page_indices"]
    ):
        raise ValueError("wrapper relationship evidence does not support this fixed selection")
    selected, excluded, seen = [], [], set()
    ids = {r["document_version_id"] for r in records}
    if len(ids) != len(records):
        raise ValueError("duplicate document version identity")
    if not {WRAPPER, PRIMARY} <= ids:
        raise ValueError("both retained document versions must be present")
    for row in records:
        key = (row["company_id"], row["report_year"])
        if row["document_version_id"] == WRAPPER:
            excluded.append(
                {
                    "document_version_id": WRAPPER,
                    "related_primary": PRIMARY,
                    "relationship": "overseas_regulatory_wrapper",
                    "page_index_offset": 1,
                    "default_index_included": False,
                    "raw_document_retained": True,
                }
            )
            continue
        if key in seen:
            raise ValueError("unresolved duplicate primary company-year")
        seen.add(key)
        selected.append(
            {
                "document_version_id": row["document_version_id"],
                "company_id": row["company_id"],
                "report_year": row["report_year"],
                "sha256": row["sha256"],
                "default_index_included": True,
            }
        )
    if seen != {(c, y) for c in COMPANIES for y in (2023, 2024, 2025)}:
        raise ValueError("primary corpus must cover the approved 15 combinations exactly")
    return {
        "schema_version": "m0.primary-selection.v1",
        "selected": selected,
        "related_excluded": excluded,
        "limitations": [
            "Text equivalence is not byte/visual equivalence or human financial verification.",
            "No restatement or supersession is inferred; historic references remain version-bound.",
            "M0 selects sources only; no index has been built.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--registry", type=Path, default=Path("evidence/m0/corpus-manifest-v2.jsonl")
    )
    parser.add_argument(
        "--comparison", type=Path, default=Path("evidence/m0/byd2025-wrapper-comparison.json")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.registry.read_text().splitlines()]
    result = select(rows, json.loads(args.comparison.read_text()))
    result["created_at"] = datetime.datetime.now(datetime.UTC).isoformat()
    with args.output.open("x") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"{len(result['selected'])} primary sources; wrapper retained and excluded by default")


if __name__ == "__main__":
    main()
