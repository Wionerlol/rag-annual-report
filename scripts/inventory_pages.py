"""M0 page inventory and deterministic draft sampling; never creates human gold."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import re
import sys
from collections import Counter
from itertools import pairwise
from pathlib import Path


def page_features(page) -> dict:
    text = page.get_text("text", sort=True)
    images = page.get_image_info()
    area = max(page.rect.width * page.rect.height, 1)
    image_area = sum(max(0, r[2] - r[0]) * max(0, r[3] - r[1]) for r in (i["bbox"] for i in images))
    numeric = re.findall(r"[−-]?\d[\d,]*\.?\d*%?", text)
    drawings = page.get_drawings()
    lines = sum(len(d["items"]) for d in drawings)
    flags = []
    if len(text.strip()) < 80 and image_area / area > 0.5:
        flags.append("possible_scan")
    if "\ufffd" in text:
        flags.append("replacement_character")
    if len(numeric) >= 25:
        flags.append("numeric_dense")
    if len(numeric) >= 15 and lines >= 15:
        flags.append("possible_ruled_table")
    if len(numeric) >= 25 and lines < 15:
        flags.append("possible_borderless_table")
    if page.rotation:
        flags.append("rotated")
    return {
        "text_characters": len(text),
        "chinese_characters": len(re.findall(r"[\u4e00-\u9fff]", text)),
        "number_tokens": len(numeric),
        "drawing_items": lines,
        "image_count": len(images),
        "image_area_ratio_sum": round(image_area / area, 4),
        "width_pt": page.rect.width,
        "height_pt": page.rect.height,
        "rotation": page.rotation,
        "candidate_flags": flags,
        "printed_page_number": None,
        "review_status": "unreviewed",
    }


def select_groups(pages: list[dict]) -> list[dict]:
    """One difficult page per document, then up to five disjoint adjacent pairs.

    Selection is fixed before any parser result and groups never cross splits.
    Heuristic flags are candidates for human verification, not difficulty labels.
    """
    documents = sorted({p["document_version_id"] for p in pages})
    selected, used = [], set()

    def score(p):
        return (len(p["candidate_flags"]), p["number_tokens"], p["drawing_items"], -p["page_index"])

    for doc in documents:
        rows = [p for p in pages if p["document_version_id"] == doc]
        if not rows:
            continue
        p = max(rows, key=score)
        selected.append((doc, [p]))
        used.add((doc, p["page_index"]))
    for doc in documents[:5]:
        rows = sorted(
            (p for p in pages if p["document_version_id"] == doc), key=lambda p: p["page_index"]
        )
        pairs = [
            (a, b)
            for a, b in pairwise(rows)
            if b["page_index"] == a["page_index"] + 1
            and (doc, a["page_index"]) not in used
            and (doc, b["page_index"]) not in used
        ]
        if pairs:
            pair = max(pairs, key=lambda pair: sum(p["number_tokens"] for p in pair))
            selected.append((doc, list(pair)))
            used.update((doc, p["page_index"]) for p in pair)
    groups = []
    families = sorted({rows[0].get("dependency_family", doc) for doc, rows in selected})
    for i, (doc, rows) in enumerate(selected):
        # Keep all selected pages/versions in a company-report-year family together.
        family = rows[0].get("dependency_family", doc)
        groups.append(
            {
                "group_id": f"parsing-{i + 1:03d}",
                "split": "heldout" if families.index(family) % 4 == 3 else "dev",
                "dependency_family": family,
                "document_version_id": doc,
                "sha256": rows[0]["sha256"],
                "path": rows[0]["path"],
                "page_indices": [p["page_index"] for p in rows],
                "candidate_flags": sorted({f for p in rows for f in p["candidate_flags"]}),
                "selection_method": "inventory-v2-family-split-before-qualification",
                "review_status": "unreviewed",
                "human_review": None,
                "cross_page_relationship": "unknown" if len(rows) > 1 else "not_applicable",
            }
        )
    return groups


def registry_records(path: Path) -> list[dict]:
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [r for r in records if r.get("path") or r.get("local_path")]


def run(registry: Path, output: Path, evidence: Path) -> None:
    import pymupdf

    output.mkdir(parents=True, exist_ok=False)
    pages, failures = [], []
    for record in registry_records(registry):
        path = Path(record.get("path", record.get("local_path")))
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != record["sha256"]:
                raise ValueError("SHA-256 does not match acquisition registry")
            doc_id = record.get("document_version_id", record.get("doc_version_id", digest))
            with pymupdf.open(path) as doc:
                for index, page in enumerate(doc):
                    pages.append(
                        {
                            "document_version_id": doc_id,
                            "sha256": digest,
                            "path": str(path),
                            "page_index": index,
                            "dependency_family": f"{record.get('company_id', doc_id)}:{record.get('report_year', 'unknown')}",
                            **page_features(page),
                        }
                    )
        except Exception as exc:  # noqa: BLE001 - preserve qualification failures with nonzero exit
            failures.append(
                {"path": str(path), "error_type": type(exc).__name__, "error": str(exc)}
            )
    (output / "pages.jsonl").write_text(
        "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pages)
    )
    groups = select_groups(pages)
    (output / "parsing-groups.draft.jsonl").write_text(
        "".join(json.dumps(g, ensure_ascii=False) + "\n" for g in groups)
    )
    summary = {
        "schema_version": "m0-inventory-v2",
        "timestamp": dt.datetime.now(dt.UTC).isoformat(),
        "pymupdf_version": pymupdf.VersionBind,
        "python": platform.python_version(),
        "interpreter": sys.executable,
        "source_registry": str(registry),
        "pages": len(pages),
        "documents": len({p["document_version_id"] for p in pages}),
        "candidate_flag_counts": dict(Counter(f for p in pages for f in p["candidate_flags"])),
        "parsing_groups": len(groups),
        "selected_pages": sum(len(g["page_indices"]) for g in groups),
        "split_groups": dict(Counter(g["split"] for g in groups)),
        "human_verified_pages": 0,
        "failures": failures,
        "warning": "Heuristic inventory; scan/table/cross-page candidates are not ground truth.",
    }
    evidence.parent.mkdir(parents=True, exist_ok=True)
    with evidence.open("x") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False))
    if failures or not pages:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path("data/registry.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    run(args.registry, args.output, args.evidence)
