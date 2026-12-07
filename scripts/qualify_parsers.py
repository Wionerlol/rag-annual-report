"""M0 parser qualification on draft dev pages only, with private raw outputs."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import importlib.metadata
import json
import os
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


def prefetch_docling_assets(output: Path) -> None:
    """Download only default native-text layout/table assets before timing pages."""
    from huggingface_hub import snapshot_download

    output.mkdir(parents=True, exist_ok=True)
    marker = output / "assets-manifest.json"
    if marker.exists():
        manifest = json.loads(marker.read_text())
        for model in manifest["models"]:
            folder = output / model["repo_id"].replace("/", "--")
            for name, expected in model["sha256"].items():
                with (folder / name).open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                        raise ValueError(f"Existing Docling asset changed: {name}")
        print(json.dumps({"assets": str(output), "reused_verified_manifest": True}), flush=True)
        return
    records = []
    for repo, requested, patterns in (
        (
            "docling-project/docling-layout-heron",
            "main",
            ["*.json", "*.safetensors", "README.md", "LICENSE*", "NOTICE*"],
        ),
        (
            "docling-project/docling-models",
            "v2.3.0",
            [
                "*.json",
                "README.md",
                "LICENSE*",
                "NOTICE*",
                "model_artifacts/tableformer/accurate/*",
            ],
        ),
    ):
        tick = time.perf_counter()
        # curl has a bounded request deadline in this WSL environment; plain
        # requests-based repository lookup previously stalled without progress.
        metadata = subprocess.run(
            [
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--max-time",
                "60",
                f"https://huggingface.co/api/models/{repo}/revision/{requested}",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(metadata.stdout)
        target = output / repo.replace("/", "--")
        snapshot_download(
            repo,
            revision=info["sha"],
            local_dir=target,
            allow_patterns=patterns,
            token=False,
            max_workers=3,
        )
        hashes = {}
        for asset in sorted(target.rglob("*")):
            if asset.is_file() and ".cache" not in asset.relative_to(target).parts:
                with asset.open("rb") as stream:
                    hashes[str(asset.relative_to(target))] = hashlib.file_digest(
                        stream, "sha256"
                    ).hexdigest()
        records.append(
            {
                "repo_id": repo,
                "requested_revision": requested,
                "resolved_revision": info["sha"],
                "license": info.get("cardData", {}).get("license"),
                "download_seconds": time.perf_counter() - tick,
                "sha256": hashes,
            }
        )
    manifest = {
        "models": records,
        "download_scope": "native text; layout + accurate TableFormer only",
        "ocr_downloaded": False,
    }
    (output / "assets-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"assets": str(output), "models": len(records)}), flush=True)


def docling_worker(path: str, index: int, output: Path, assets: Path | None = None) -> None:
    """Each child handles one original page; CPU, native PDF text, no paid service."""
    if assets is not None:
        # Prefetched qualification is offline: an incomplete asset set must fail
        # explicitly instead of including unrecorded downloads in page timing.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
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
    if assets is not None:
        manifest = json.loads((assets / "assets-manifest.json").read_text())
        for item in manifest["models"]:
            root = assets / item["repo_id"].replace("/", "--")
            for name, digest in item["sha256"].items():
                with (root / name).open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                        raise ValueError(f"Docling model asset changed: {name}")
            if item["repo_id"].endswith("docling-layout-heron"):
                options.layout_options.model_spec.revision = item["resolved_revision"]
        options.artifacts_path = assets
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
                "offline_prefetched_assets": assets is not None,
                "status": result.status.value,
                "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "document": result.document.export_to_dict(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def comparison_material(pages: list[dict], records: list[dict], output: Path) -> Path:
    """Local original renders and escaped parser output; contains report content."""
    import pymupdf

    blocks = []
    for item in pages:
        stem = f"{item['group_id']}-p{item['page_index']}"
        image = output / f"{stem}-original.png"
        with pymupdf.open(item["path"]) as pdf:
            pdf[item["page_index"]].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(image)
        outputs = []
        for record in records:
            if record["group_id"] != item["group_id"] or record["page_index"] != item["page_index"]:
                continue
            artifact = Path(record.get("artifact", ""))
            payload = (
                artifact.read_text()
                if artifact.is_file()
                else record.get("error", record.get("reason", "未执行"))
            )
            outputs.append(
                f"<section><h3>{html.escape(record['parser'])}</h3>"
                f"<p>{html.escape(record['status'])} — 待人工核验</p>"
                f"<pre>{html.escape(payload)}</pre></section>"
            )
        blocks.append(
            f"<article><h2>{html.escape(stem)} · PDF页 {item['page_index'] + 1} "
            f"(内部索引 {item['page_index']})</h2><p>"
            f"文档版本 {html.escape(item['document_version_id'])}</p>"
            f'<a href="{image.name}">打开原文截图</a>'
            f'<img alt="原始PDF页面" src="{image.name}">'
            f'<div class="outputs">{"".join(outputs)}</div></article>'
        )
    index = output / "comparison.html"
    index.write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        "<title>M0 解析原文对照</title><style>body{font:16px sans-serif;margin:24px;}"
        "article{border-top:2px solid #789;margin:24px 0;padding-top:16px}"
        "img{max-width:100%;max-height:900px;display:block;margin:16px 0}"
        ".outputs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:700px;overflow:auto;"
        "background:#f1f4f7;padding:12px}h3{margin-bottom:4px}</style>"
        "<h1>M0 解析资格验证：原始PDF与P0/P1/P2</h1>"
        "<p>本页只保存在本机，包含年报原文。解析执行成功不代表内容正确。"
        "请核对数字、负号、表头、单位、行列、页码及跨页上下文；本页不产生人工审核记录。</p>"
        + "".join(blocks)
        + "</html>",
        encoding="utf-8",
    )
    return index


def external_native_page(path: Path, index: int, output: Path, assets: Path) -> None:
    """Separate negative coverage observation; never enters core benchmark splits."""
    import pymupdf

    output.mkdir(parents=True, exist_ok=False)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with pymupdf.open(path) as pdf:
        if not 0 <= index < len(pdf):
            raise ValueError("External PDF page out of bounds")
    item = {
        "group_id": "external-native-negative",
        "document_version_id": f"sha256:{digest}",
        "sha256": digest,
        "path": str(path),
        "page_index": index,
    }
    records = []
    for name, extract in (("P0", p0), ("P1-minimal", p1), ("P2-docling", None)):
        destination = output / f"external-native-negative-p{index}-{name}.json"
        started = time.perf_counter()
        if extract is None:
            docling_worker(str(path), index, destination, assets)
            result = json.loads(destination.read_text())
            if not conversion_succeeded(result["status"]):
                raise RuntimeError("External Docling conversion status was not success")
            document = result["document"]
            text_count = sum(len(v.get("text", "")) for v in document.get("texts", []))
            table_count = len(document.get("tables", []))
        else:
            result = extract(str(path), index)
            destination.write_text(json.dumps(result, ensure_ascii=False, indent=2))
            text_count = len(result.get("text") or "")
            table_count = len(result.get("tables", []))
        records.append(
            {
                **item,
                "parser": name,
                "artifact": str(destination),
                "status": "executed_needs_human_review",
                "text_characters": text_count,
                "table_count": table_count,
                "elapsed_seconds": time.perf_counter() - started,
            }
        )
    index_path = comparison_material([item], records, output)
    summary = {
        "scope": "external separate native-text negative coverage; not core/dev/heldout",
        "source_sha256": digest,
        "page_index": index,
        "ocr": False,
        "human_verified_pages": 0,
        "records": records,
        "comparison_index": str(index_path),
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary), flush=True)


def run(
    groups_path: Path,
    output: Path,
    evidence: Path,
    limit: int,
    include_docling: bool,
    timeout: int,
    assets: Path | None = None,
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
                    command = [
                        sys.executable,
                        __file__,
                        "--docling-worker",
                        item["path"],
                        str(item["page_index"]),
                        str(destination),
                    ]
                    if assets is not None:
                        command.append(str(assets))
                    proc = subprocess.run(
                        command,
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
                    document = worker_result["document"]
                    record["text_characters"] = sum(
                        len(text.get("text", "")) for text in document.get("texts", [])
                    )
                    record["detected_tables"] = len(document.get("tables", []))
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
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "lock_sha256": hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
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
            "docling_prefetched_assets": str(assets) if assets else None,
            "docling_assets_manifest_sha256": (
                hashlib.sha256((assets / "assets-manifest.json").read_bytes()).hexdigest()
                if assets
                else None
            ),
        },
        "local_comparison_index": str(comparison_material(pages, records, output)),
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
    if len(sys.argv) == 3 and sys.argv[1] == "--prefetch-docling":
        prefetch_docling_assets(Path(sys.argv[2]))
    elif len(sys.argv) > 1 and sys.argv[1] == "--docling-worker":
        docling_worker(
            sys.argv[2],
            int(sys.argv[3]),
            Path(sys.argv[4]),
            Path(sys.argv[5]) if len(sys.argv) > 5 else None,
        )
    elif len(sys.argv) == 6 and sys.argv[1] == "--external-native-page":
        external_native_page(
            Path(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5])
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--groups", type=Path, required=True)
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--evidence", type=Path, required=True)
        parser.add_argument("--limit", type=int, default=6)
        parser.add_argument("--docling", action="store_true")
        parser.add_argument("--timeout", type=int, default=180)
        parser.add_argument("--docling-assets", type=Path)
        args = parser.parse_args()
        run(
            args.groups,
            args.output,
            args.evidence,
            args.limit,
            args.docling,
            args.timeout,
            args.docling_assets,
        )
