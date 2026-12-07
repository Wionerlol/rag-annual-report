"""Import inventory drafts and enrich source counts without promoting annotations."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pymupdf

from evaluation.contracts import ParsingPageGroup, validate_partition, validate_source_bounds


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def prepare(registry_path: Path, inventory_path: Path, output: Path) -> dict:
    documents = read_jsonl(registry_path)
    registry = {}
    for document in documents:
        document = dict(document)
        pdf_path = Path(document["local_path"])
        if hashlib.sha256(pdf_path.read_bytes()).hexdigest() != document["sha256"]:
            raise ValueError(f"PDF hash mismatch: {pdf_path}")
        with pymupdf.open(pdf_path) as pdf:
            document["page_count"] = len(pdf)
        document["page_count_provenance"] = {
            "method": "actual PDF open after SHA-256 verification",
            "pymupdf_version": pymupdf.VersionBind,
            "source_registry_sha256": hashlib.sha256(registry_path.read_bytes()).hexdigest(),
        }
        identifier = document["document_version_id"]
        if identifier in registry:
            raise ValueError(f"duplicate source version: {identifier}")
        registry[identifier] = document
    groups = []
    for raw in read_jsonl(inventory_path):
        document = registry[raw["document_version_id"]]
        family = f"{document['company_id']}:{document['report_year']}"
        if raw.get("dependency_family", family) != family:
            raise ValueError("inventory dependency family differs from source company/report year")
        # Inventory family assignment is a conservative minimum: human reviewers
        # must also group shared tables/evidence across company/report years.
        group = ParsingPageGroup(
            group_id=raw["group_id"],
            dependency_family=family,
            split={"dev": "parsing_dev", "heldout": "parsing_test"}[raw["split"]],
            document_version_id=raw["document_version_id"],
            sha256=raw["sha256"],
            page_indices=raw["page_indices"],
            difficulty_tags=raw["candidate_flags"],
            selection_reason=raw["selection_method"],
            source_inventory_record=raw,
            annotation_status="needs_human_review",
        )
        groups.append(group)
    validate_partition(groups)
    validate_source_bounds(groups, registry)
    # Prepare and validate everything before writing an exclusive new output dir.
    output.mkdir(parents=True, exist_ok=False)
    (output / "source-registry.jsonl").write_text(
        "".join(json.dumps(document, ensure_ascii=False) + "\n" for document in registry.values())
    )
    (output / "parsing-groups.jsonl").write_text(
        "".join(group.model_dump_json() + "\n" for group in groups)
    )
    summary = {
        "prepared_at": datetime.now(UTC).isoformat(),
        "documents": len(registry),
        "parsing_groups": len(groups),
        "selected_page_references": sum(len(g.page_indices) for g in groups),
        "human_gold": 0,
        "source_registry": str(registry_path),
        "source_registry_sha256": hashlib.sha256(registry_path.read_bytes()).hexdigest(),
        "source_inventory": str(inventory_path),
        "source_inventory_sha256": hashlib.sha256(inventory_path.read_bytes()).hexdigest(),
        "warning": "Inventory candidates imported; no human verification or gold promotion",
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.registry, args.inventory, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
