"""M0 parser qualification on draft dev pages only, with private raw outputs."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.metadata
import json
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path


def qualification_pages(groups: list[dict], limit: int) -> list[dict]:
    if not 5 <= limit <= 10:
        raise ValueError("IV-04 qualification requires a limit between 5 and 10 pages")
    selected = []
    dev_groups = sorted((g for g in groups if g["split"] == "dev"), key=lambda g: g["group_id"])
    pairs = [g for g in dev_groups if len(g["page_indices"]) > 1]
    singles = [g for g in dev_groups if len(g["page_indices"]) == 1]
    dev_groups = pairs[:1] + singles + pairs[1:]
    # Include an adjacent group first, and never cut a pair at the page budget.
    for group in dev_groups:
        if len(selected) + len(group["page_indices"]) > limit:
            continue
        for index in group["page_indices"]:
            selected.append(
                {
                    "group_id": group["group_id"],
                    "document_version_id": group["document_version_id"],
                    "sha256": group["sha256"],
                    "path": group["path"],
                    "page_index": index,
                }
            )
        if len(selected) == limit:
            return selected
    raise ValueError("Not enough dev pages for qualification")


def conversion_succeeded(status: str) -> bool:
    return status == "success"


def normalized_bbox(box, width: float, height: float) -> list[float]:
    """Normalize an already top-left axis-aligned box; never guess rotation/crop transforms."""
    if width <= 0 or height <= 0 or len(box) != 4:
        raise ValueError("Invalid page dimensions or bbox")
    x0, y0, x1, y1 = box
    if not (0 <= x0 <= x1 <= width and 0 <= y0 <= y1 <= height):
        raise ValueError("bbox is outside its declared page coordinate system")
    return [x0 / width, y0 / height, x1 / width, y1 / height]


def p0(path: str, index: int) -> dict:
    import pymupdf

    with pymupdf.open(path) as doc:
        page = doc[index]
        words = page.get_text("words", sort=True)
        return {
            "text": page.get_text("text", sort=True),
            "words": words,
            "page_index": index,
            "rotation": page.rotation,
            "width_pt": page.cropbox.width,
            "height_pt": page.cropbox.height,
            "coordinate_system": "pymupdf-unrotated-top-left-points",
            "coordinate_trust": "unreviewed",
            "printed_page_number": None,
            "capability": "text-and-native-word-boxes-only-no-table-structure",
        }


def p1(path: str, index: int) -> dict:
    import pdfplumber

    with pdfplumber.open(path) as doc:
        page = doc.pages[index]
        tables = []
        for table in page.find_tables():
            try:
                normalized = normalized_bbox(table.bbox, page.width, page.height)
            except ValueError:
                normalized = None
            tables.append(
                {
                    "bbox": table.bbox,
                    "normalized_bbox": normalized,
                    "rows": table.extract(),
                    "cells": table.cells,
                    "structure_trust": "unreviewed",
                    "header_path": None,
                    "unit": None,
                    "cross_page_link": None,
                }
            )
        return {
            "text": page.extract_text(),
            "tables": tables,
            "page_index": index,
            "width_pt": page.width,
            "height_pt": page.height,
            "coordinate_system": "pdfplumber-top-left-points",
            "coordinate_trust": "unreviewed",
            "rotation": page.rotation,
            "capability": "minimal-ruled-table-prototype-no-validated-semantic-headers",
        }


def docling_worker(path: str, index: int, output: Path) -> None:
    """Each child handles one original page; CPU, native PDF text, no paid service."""
    import pymupdf
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    # A local one-page input bounds the run and makes page mapping explicit.
    subset = output.with_suffix(".input.pdf")
    with pymupdf.open(path) as original, pymupdf.open() as target:
        target.insert_pdf(original, from_page=index, to_page=index)
        target.save(subset)
    options = PdfPipelineOptions()
    options.do_ocr = False
    options.do_table_structure = True
    options.accelerator_options = AcceleratorOptions(num_threads=4, device=AcceleratorDevice.CPU)
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    result = converter.convert(subset)
    output.write_text(
        json.dumps(
            {
                "original_page_index": index,
                "subset_page_number_1_based": 1,
                "ocr": False,
                "device": "cpu",
                "status": result.status.value,
                "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "document": result.document.export_to_dict(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def run(
    groups_path: Path, output: Path, evidence: Path, limit: int, include_docling: bool, timeout: int
) -> None:
    groups = [json.loads(line) for line in groups_path.read_text().splitlines() if line.strip()]
    pages = qualification_pages(groups, limit)
    output.mkdir(parents=True, exist_ok=False)
    records = []
    docling_blocker = None
    for item in pages:
        if hashlib.sha256(Path(item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Source PDF changed since page selection")
        for name, extract in (("P0", p0), ("P1-minimal", p1), ("P2-docling", None)):
            if name == "P2-docling" and not include_docling:
                continue
            if name == "P2-docling" and docling_blocker:
                records.append(
                    {
                        **item,
                        "parser": name,
                        "status": "not_attempted_after_failure",
                        "reason": docling_blocker,
                        "review_status": "unreviewed",
                    }
                )
                continue
            started = time.perf_counter()
            destination = output / f"{item['group_id']}-p{item['page_index']}-{name}.json"
            record = {
                **item,
                "parser": name,
                "status": "failed",
                "artifact": str(destination),
                "review_status": "unreviewed",
                "quality_metrics": None,
            }
            try:
                if extract:
                    result = extract(item["path"], item["page_index"])
                    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2))
                    record.update(
                        text_characters=len(result.get("text") or ""),
                        detected_tables=len(result.get("tables", [])),
                    )
                else:
                    proc = subprocess.run(
                        [
                            sys.executable,
                            __file__,
                            "--docling-worker",
                            item["path"],
                            str(item["page_index"]),
                            str(destination),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                        check=False,
                    )
                    destination.with_suffix(".log").write_text(proc.stdout + proc.stderr)
                    if proc.returncode:
                        raise RuntimeError(f"Docling child exit {proc.returncode}; see private log")
                    worker_result = json.loads(destination.read_text())
                    record["docling_status"] = worker_result["status"]
                    record["worker_peak_rss_kib"] = worker_result["peak_rss_kib"]
                    if not conversion_succeeded(record["docling_status"]):
                        raise RuntimeError("Docling conversion status was not success")
                record["status"] = "executed_needs_human_review"
            except subprocess.TimeoutExpired as exc:
                destination.with_suffix(".log").write_bytes(
                    (exc.stdout or b"") + (exc.stderr or b"")
                )
                record["error"] = f"Docling exceeded explicit {timeout}s qualification timeout"
            except Exception as exc:  # noqa: BLE001 - preserve qualification failures with nonzero exit
                record.update(error_type=type(exc).__name__, error=str(exc))
            if name == "P2-docling" and record["status"] == "failed":
                docling_blocker = record.get("error", "prior Docling failure")
            record["elapsed_seconds"] = round(time.perf_counter() - started, 4)
            record["parent_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            records.append(record)
            print(
                json.dumps(
                    {
                        k: record.get(k)
                        for k in [
                            "group_id",
                            "page_index",
                            "parser",
                            "status",
                            "elapsed_seconds",
                            "error",
                        ]
                    }
                ),
                flush=True,
            )
    summary = {
        "schema_version": "m0-parser-qualification-v1",
        "timestamp": dt.datetime.now(dt.UTC).isoformat(),
        "selection": str(groups_path),
        "selected_pages": len(pages),
        "python": platform.python_version(),
        "interpreter": sys.executable,
        "split": "dev",
        "human_verified_pages": 0,
        "packages": {
            p: importlib.metadata.version(p)
            for p in (
                ["pymupdf", "pdfplumber", "docling"]
                if include_docling
                else ["pymupdf", "pdfplumber"]
            )
        },
        "configuration": {
            "docling_device": "cpu",
            "docling_ocr": False,
            "docling_timeout_seconds_per_page": timeout,
        },
        "records": records,
        "limitations": [
            "Execution is not quality qualification without original-PDF human review.",
            "P1 does not yet reconstruct semantic multi-level headers or cross-page tables.",
            "No heldout page is parsed by this qualification script.",
        ],
    }
    evidence.parent.mkdir(parents=True, exist_ok=True)
    with evidence.open("x") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    if any(r["status"] == "failed" for r in records):
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--docling-worker":
        docling_worker(sys.argv[2], int(sys.argv[3]), Path(sys.argv[4]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--groups", type=Path, required=True)
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--evidence", type=Path, required=True)
        parser.add_argument("--limit", type=int, default=6)
        parser.add_argument("--docling", action="store_true")
        parser.add_argument("--timeout", type=int, default=180)
        args = parser.parse_args()
        run(args.groups, args.output, args.evidence, args.limit, args.docling, args.timeout)
