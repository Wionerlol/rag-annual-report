"""Acquire the M0 official corpus; immutable files and append-only version registry.

No paid APIs. Source discovery is explicit, not a claim that correction chains
have been exhaustively checked. Raw reports and registry stay local.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta, timezone
from email.parser import Parser
from pathlib import Path
from urllib.parse import urlencode

# URLs located in official CNINFO disclosures on 2026-12-07. Date is the
# publisher path date; actual first disclosure may differ by one day.
SOURCES = [
    ("002594.SZ", "比亚迪", 2023, "2024-03-27", "1219412018"),
    ("002594.SZ", "比亚迪", 2024, "2025-03-25", "1222881496"),
    ("002594.SZ", "比亚迪", 2025, "2026-03-27", "1225046995"),
    # Distinct official catalog-linked version; relationship remains unknown.
    ("002594.SZ", "比亚迪", 2025, "2026-03-28", "1225045351"),
    ("601633.SH", "长城汽车", 2023, "2024-03-29", "1219446697"),
    ("601633.SH", "长城汽车", 2024, "2025-03-29", "1222951898"),
    ("601633.SH", "长城汽车", 2025, "2026-03-28", "1225047452"),
    ("600104.SH", "上汽集团", 2023, "2024-03-30", "1219463815"),
    ("600104.SH", "上汽集团", 2024, "2025-04-30", "1223418977"),
    ("600104.SH", "上汽集团", 2025, "2026-04-02", "1225071780"),
    ("601238.SH", "广汽集团", 2023, "2024-03-29", "1219444071"),
    ("601238.SH", "广汽集团", 2024, "2025-03-29", "1222952284"),
    ("601238.SH", "广汽集团", 2025, "2026-03-28", "1225047542"),
    ("000625.SZ", "长安汽车", 2023, "2024-04-18", "1219647347"),
    ("000625.SZ", "长安汽车", 2024, "2025-04-11", "1223057073"),
    ("000625.SZ", "长安汽车", 2025, "2026-04-11", "1225093372"),
]


def now():
    return datetime.now(UTC).isoformat()


def append_json(path, record):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def validate_download(content: bytes, expected_length: str | None):
    """Transport integrity only; parser inventory separately verifies completeness."""
    if not content.startswith(b"%PDF-"):
        raise ValueError("Official URL did not return PDF magic")
    if not content.rstrip().endswith(b"%%EOF"):
        raise ValueError("PDF end marker missing; possible truncated download")
    if expected_length and int(expected_length) != len(content):
        raise ValueError("HTTP Content-Length differs from received bytes")


def acquire(root: Path, source: tuple, timeout: int):
    company_id, name, year, path_date, announcement_id = source
    url = f"https://static.cninfo.com.cn/finalpage/{path_date}/{announcement_id}.PDF"
    raw = root / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=raw, suffix=".partial", delete=False) as stream:
        temporary = Path(stream.name)
    with tempfile.NamedTemporaryFile(dir=root, suffix=".headers", delete=False) as stream:
        header_file = Path(stream.name)
    # curl is an explicit system prerequisite. It proved reliable where urllib
    # stalled in this WSL environment. Failed partials remain for diagnosis.
    result = subprocess.run(
        [
            "curl",
            "--fail",
            "--location",
            "--silent",
            "--show-error",
            "--connect-timeout",
            "15",
            "--max-time",
            str(timeout),
            "--dump-header",
            str(header_file),
            "--output",
            str(temporary),
            url,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"curl exit {result.returncode}: {result.stderr.strip()}")
    content = temporary.read_bytes()
    headers = Parser().parsestr(header_file.read_text().split("\n\n")[-2].split("\n", 1)[-1])
    expected = headers.get("Content-Length")
    validate_download(content, expected)
    sha = hashlib.sha256(content).hexdigest()
    target = raw / f"{company_id}-{year}-{sha}.pdf"
    try:
        # link() fails atomically on an existing filename, unlike rename().
        os.link(temporary, target)
    except FileExistsError:
        if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
            raise ValueError(f"Existing content-addressed file corrupted: {target}")
    temporary.unlink()
    return {
        "schema_version": "m0.document-version.v1",
        "document_version_id": f"sha256:{sha}",
        "company_id": company_id,
        "code": company_id.split(".")[0],
        "company_name": name,
        "report_year": year,
        "report_period": {"start": f"{year}-01-01", "end": f"{year}-12-31"},
        "title": f"{name}{year}年年度报告",
        "official_url": url,
        "announcement_id": announcement_id,
        "publisher_path_date": path_date,
        "disclosed_at": None,
        "disclosure_date_status": "unverified_first_disclosure; publisher_path_date_only",
        "version_relation": "unknown",
        "supersedes_document_version_id": None,
        "retrieved_at": now(),
        "bytes": target.stat().st_size,
        "sha256": sha,
        "local_path": str(target),
        "page_count": None,
        "validation_status": "pdf_magic_and_transport_verified; title_and_completeness_pending",
        "redistribution_status": "not_authorized",
        "http_content_type": headers.get("Content-Type"),
        "http_last_modified": headers.get("Last-Modified"),
    }


def cninfo_query(endpoint: str, parameters: dict):
    response = subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--connect-timeout",
            "15",
            "--max-time",
            "45",
            "-X",
            "POST",
            f"https://www.cninfo.com.cn/new/{endpoint}",
            "--data",
            urlencode(parameters),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(response.stdout)


def audit_disclosures(root: Path, output: Path):
    """Match official catalog timestamps to exact acquired announcement IDs.

    This audits disclosure *records*, not earliest cross-platform publication
    or all corrections. Store query responses locally for later chain review.
    """
    records = [json.loads(line) for line in (root / "registry.jsonl").read_text().splitlines()]
    if output.exists():
        raise FileExistsError(f"Audit output already exists; choose a new run path: {output}")
    query_dir = root / "disclosure-queries" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    query_dir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    orgs = {}
    audits = []
    for record in records:
        code = record["code"]
        if code not in orgs:
            matches = cninfo_query("information/topSearch/query", {"keyWord": code, "maxNum": 10})
            orgs[code] = next(x["orgId"] for x in matches if x["code"] == code)
        year = record["report_year"]
        parameters = {
            "stock": f"{code},{orgs[code]}",
            "searchkey": f"{year}年年度报告",
            "seDate": f"{year + 1}-01-01~{year + 1}-12-31",
            "pageNum": 1,
            "pageSize": 30,
            "column": "szse",
            "tabName": "fulltext",
            "isHLtitle": "true",
        }
        response = cninfo_query("hisAnnouncement/query", parameters)
        raw = json.dumps(response, ensure_ascii=False).encode()
        raw_file = query_dir / f"{code}-{year}-{record['announcement_id']}.json"
        raw_file.write_bytes(raw)
        match = next(
            (
                x
                for x in response.get("announcements") or []
                if x["announcementId"] == record["announcement_id"]
            ),
            None,
        )
        audit = {
            "document_version_id": record["document_version_id"],
            "company_id": record["company_id"],
            "report_year": year,
            "checked_at": now(),
            "official_catalog_endpoint": "https://www.cninfo.com.cn/new/hisAnnouncement/query",
            "request_parameters": parameters,
            "response_sha256": hashlib.sha256(raw).hexdigest(),
            "response_local_path": str(raw_file),
            "has_more": response.get("hasMore"),
            "correction_chain_status": "not_exhaustively_verified",
        }
        if match:
            audit.update(
                {
                    "status": "exact_announcement_id_matched",
                    "catalog_title": re.sub("<[^>]+>", "", match["announcementTitle"]),
                    "catalog_disclosed_at": datetime.fromtimestamp(
                        match["announcementTime"] / 1000, timezone(timedelta(hours=8))
                    )
                    .date()
                    .isoformat(),
                    "announcement_time_ms": match["announcementTime"],
                    "catalog_official_url": "https://static.cninfo.com.cn/" + match["adjunctUrl"],
                    "url_matches_acquired": record["official_url"]
                    == "https://static.cninfo.com.cn/" + match["adjunctUrl"],
                }
            )
        else:
            audit["status"] = "announcement_not_found_in_query"
        audits.append(audit)
        print(f"AUDIT {code} {year} {audit['status']}", flush=True)
    # Explicit audit output is a separate observation; original acquisition rows
    # and downloaded files are never rewritten by catalog enrichment.
    with output.open("x") as stream:
        stream.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in audits))
    return any(
        x["status"] != "exact_announcement_id_matched" or not x["url_matches_acquired"]
        for x in audits
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--company", help="Optional full stock ID, e.g. 002594.SZ")
    parser.add_argument(
        "--audit-disclosures", type=Path, help="Write a separate official-catalog audit JSONL"
    )
    args = parser.parse_args()
    if args.audit_disclosures:
        return audit_disclosures(args.data_dir, args.audit_disclosures)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    registry = args.data_dir / "registry.jsonl"
    existing = (
        [json.loads(line) for line in registry.read_text().splitlines()]
        if registry.exists()
        else []
    )
    failures = 0
    for source in SOURCES:
        if args.company and source[0] != args.company:
            continue
        url = f"https://static.cninfo.com.cn/finalpage/{source[3]}/{source[4]}.PDF"
        records = [r for r in existing if r["official_url"] == url]
        if records:
            record = records[-1]
            file = Path(record["local_path"])
            if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == record["sha256"]:
                validate_download(file.read_bytes(), str(record["bytes"]))
                print(f"EXISTS {source[0]} {source[2]} {record['sha256']}", flush=True)
                continue
            raise ValueError(f"Registered file missing/corrupt: {file}; restore explicitly")
        try:
            record = acquire(args.data_dir, source, args.timeout)
            append_json(registry, record)
            print(
                f"ACQUIRED {source[0]} {source[2]} {record['bytes']} {record['sha256']}", flush=True
            )
        except Exception as error:  # noqa: BLE001 - persist per-document failure and fail the run
            failures += 1
            append_json(
                args.data_dir / "acquisition-failures.jsonl",
                {
                    "at": now(),
                    "official_url": url,
                    "company_id": source[0],
                    "report_year": source[2],
                    "error_type": type(error).__name__,
                    "error": str(error),
                },
            )
            print(f"FAILED {source[0]} {source[2]} {type(error).__name__}: {error}", flush=True)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
