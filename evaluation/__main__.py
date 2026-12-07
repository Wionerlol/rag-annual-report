"""Offline validation/freeze command. Does not call models or generate gold."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from evaluation.contracts import (
    TEST_DISTRIBUTION,
    ParsingPageGroup,
    Question,
    validate_partition,
    validate_source_bounds,
)


def load_records(paths: list[Path], kind: str) -> list:
    model = Question if kind == "questions" else ParsingPageGroup
    records = []
    for path in paths:
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if line.strip():
                try:
                    records.append(model.model_validate_json(line))
                except ValueError as error:
                    raise ValueError(f"{path}:{number}: {error}") from error
    validate_partition(records)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate", "freeze"])
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--kind", choices=["questions", "parsing"], default="questions")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--require-gold", action="store_true")
    parser.add_argument(
        "--output", type=Path, help="New immutable freeze manifest; never overwrite"
    )
    args = parser.parse_args()
    try:
        records = load_records(args.paths, args.kind)
        if not records:
            raise ValueError("zero records is not a valid dataset")
        if args.registry:
            documents = [
                json.loads(line) for line in args.registry.read_text().splitlines() if line.strip()
            ]
            registry = {row["document_version_id"]: row for row in documents}
            if len(registry) != len(documents):
                raise ValueError("duplicate document versions in registry")
            validate_source_bounds(records, registry)
        if args.require_gold or args.command == "freeze":
            if not args.registry:
                raise ValueError("gold qualification requires --registry for source bounds")
            if any(record.annotation_status != "gold" for record in records):
                raise ValueError(
                    "unreviewed/uncertain annotations cannot qualify as gold or freeze"
                )
        if args.command == "freeze":
            if not args.output:
                raise ValueError("freeze requires --output")
            held_out = [
                record
                for record in records
                if isinstance(record, Question) and record.split == "held_out"
            ]
            if held_out and Counter(record.task_type for record in held_out) != TEST_DISTRIBUTION:
                raise ValueError(
                    "held-out freeze requires all 150 questions in approved distribution"
                )
            manifest = {
                "schema_version": "m0.freeze.v1",
                "frozen_at": datetime.now(UTC).isoformat(),
                "kind": args.kind,
                "records": len(records),
                "inputs": [
                    {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                    for path in args.paths
                ],
                "registry_sha256": hashlib.sha256(args.registry.read_bytes()).hexdigest(),
                "annotation_status": "human_reviewed_gold",
            }
            with args.output.open("x") as output:
                output.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "valid_records": len(records),
                    "kind": args.kind,
                    "annotation_status": dict(Counter(r.annotation_status for r in records)),
                    "source_bounds_checked": args.registry is not None,
                },
                ensure_ascii=False,
            )
        )
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"annotation validation failed: {error}\n")


if __name__ == "__main__":
    main()
