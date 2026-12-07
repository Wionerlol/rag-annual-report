"""M0 publication boundary audit; reports rule names, never matching secret values.

This is a deterministic guard, not proof of absence or legal clearance. Tracked
current-tree scanning intentionally does not rewrite or certify Git history.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.metadata
import json
import re
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath

SECRET_PATTERNS = {
    "credential_token": re.compile(r"(?:sk-proj-|gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{20,}"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "authorization_bearer": re.compile(
        r'(?i)authorization[\s"\x27:=]+bearer\s+[A-Za-z0-9._~-]{20,}'
    ),
    "credential_assignment": re.compile(
        r"""(?im)^\s*(?:export\s+)?(?:[A-Z_]*(?:API_KEY|ACCESS_TOKEN|PASSWORD|CLIENT_SECRET))\s*=\s*["']?[A-Za-z0-9+/_=-]{16,}["']?\s*$"""
    ),
}
LOCAL_PATH = re.compile(r'/(?:home|Users)/[^/\s"\x27]+/|/tmp/[^\s]+|/mnt/[a-z]/|[A-Za-z]:\\\\?')
FORBIDDEN_EXTENSIONS = {".pdf", ".gguf", ".safetensors", ".bin", ".pem", ".p12", ".pfx"}
PRIVATE_ROOTS = {"data", "artifacts", "models", ".venv"}
# These keys identify raw/derived report payloads, not financial question metadata.
RAW_PAYLOAD_KEYS = {
    "exact_text",
    "raw_exact_text",
    "expected_text",
    "raw_content",
    "last_hidden_state",
}


def inspect_file(relative: str, content: bytes) -> list[str]:
    """Return deterministic finding codes; never return matching source fragments."""
    path = PurePosixPath(relative)
    findings = set()
    if path.parts and path.parts[0] in PRIVATE_ROOTS:
        findings.add("private_artifact_directory")
    if (
        path.suffix.lower() in FORBIDDEN_EXTENSIONS
        or path.name == ".env"
        or path.name.startswith(".env.")
    ):
        findings.add("excluded_binary_or_sensitive_filename")
    if content.startswith(b"%PDF-") or content[:4] == b"GGUF":
        findings.add("raw_binary_magic")
    text = content.decode("utf-8", errors="replace")
    for name, pattern in SECRET_PATTERNS.items():
        if pattern.search(text):
            findings.add(name)
    is_evidence = path.parts[:1] == ("evidence",)
    if is_evidence and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}:
        findings.add("evidence_image_requires_source_rights_review")
    try:
        records = (
            [json.loads(line) for line in text.splitlines() if line.strip()]
            if path.suffix == ".jsonl"
            else [json.loads(text)]
            if path.suffix == ".json"
            else []
        )
    except ValueError:
        records = []
    # JSON's escaped newline after "license:" is not a Windows drive path.
    # Decode strings first; genuine escaped machine paths still match.
    path_values = strings(records) if records else [text]
    if is_evidence and any(LOCAL_PATH.search(value) for value in path_values):
        findings.add("local_absolute_path")
    for record in records:
        for obj in objects(record):
            if any(key in obj and obj[key] not in (None, "", [], {}) for key in RAW_PAYLOAD_KEYS):
                findings.add("possible_report_derived_payload")
            if is_evidence and isinstance(obj.get("packages"), dict) and len(obj["packages"]) > 100:
                findings.add("broad_system_package_inventory")
            if (
                is_evidence
                and obj.get("command") in (["uname", "-a"], ["hostname"])
                and (obj.get("stdout") and "<HOSTNAME>" not in str(obj["stdout"]))
            ):
                findings.add("host_identifier_command_output")
    return sorted(findings)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from strings(child)


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def scan_tracked(root: Path) -> dict:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True
    )
    paths = sorted(p.decode() for p in result.stdout.split(b"\0") if p)
    findings = []
    files_hashed = hashlib.sha256()
    for name in paths:
        file = root / name
        if not file.is_file():
            findings.append({"path": name, "rules": ["tracked_file_missing"]})
            continue
        data = file.read_bytes()
        files_hashed.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
        rules = inspect_file(name, data)
        if rules:
            findings.append({"path": name, "rules": rules})
    return {
        "scope": "tracked_current_tree_only",
        "tracked_files": len(paths),
        "tree_content_digest": files_hashed.hexdigest(),
        "findings": findings,
        "finding_counts": dict(Counter(rule for row in findings for rule in row["rules"])),
        "secrets_found": any(
            any(rule in SECRET_PATTERNS for rule in row["rules"]) for row in findings
        ),
        "limitations": [
            "Pattern scanning does not prove absence of secrets or copyrighted content.",
            "Git history is not removed or certified by this current-tree scan.",
            "Paths/hostnames are machine metadata findings, not credential findings.",
        ],
    }


def scan_history(root: Path) -> dict:
    listing = subprocess.run(
        ["git", "-C", str(root), "rev-list", "--objects", "--all"],
        capture_output=True,
        text=True,
        check=True,
    )
    findings = []
    blobs = 0
    for line in listing.stdout.splitlines():
        fields = line.split(" ", 1)
        if len(fields) != 2:
            continue
        oid, name = fields
        kind = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-t", oid],
            capture_output=True,
            text=True,
            check=True,
        )
        if kind.stdout.strip() != "blob":
            continue
        blobs += 1
        content = subprocess.run(
            ["git", "-C", str(root), "cat-file", "blob", oid], capture_output=True, check=True
        ).stdout
        rules = inspect_file(name, content)
        if rules:
            findings.append({"path": name, "git_blob_oid": oid, "rules": rules})
    return {
        "scope": "reachable Git history blobs from --all refs at observation time",
        "history_blobs_scanned": blobs,
        "findings": findings,
        "finding_counts": dict(Counter(rule for row in findings for rule in row["rules"])),
        "secrets_found": any(
            any(rule in SECRET_PATTERNS for rule in row["rules"]) for row in findings
        ),
        "history_rewritten": False,
        "limitations": [
            "Pattern scan does not prove absence of unknown secrets.",
            "Current-tree redaction does not remove previously published historical blobs.",
            "Remote dangling objects, forks, caches, downloads and inaccessible refs are outside this scope.",
        ],
    }


def model_inventory(root: Path) -> dict:
    configs = json.loads((root / "configs/models-m0.json").read_text())
    rows = []
    for config in configs:
        folder = root / "models" / config["role"] / config["revision"]
        marker = folder / "download-complete.json"
        row = {
            "role": config["role"],
            "repo_id": config["repo_id"],
            "revision": config["revision"],
            "configured_license": config["license"],
            "official_revision_card": f"https://huggingface.co/{config['repo_id']}/blob/{config['revision']}/README.md",
            "download_complete_marker": marker.is_file(),
            "notices": [],
        }
        manifest = json.loads(marker.read_text()) if marker.is_file() else None
        row["marker_identity_matches_config"] = (
            manifest is not None and manifest.get("model") == config
        )
        card = folder / "README.md"
        if card.is_file():
            data = card.read_bytes()
            match = re.search(r"(?m)^license:\s*([A-Za-z0-9_.-]+)\s*$", data.decode())
            row["downloaded_card_license"] = match.group(1) if match else None
            row["card_sha256"] = hashlib.sha256(data).hexdigest()
            row["card_hash_matches_download_manifest"] = (
                manifest is not None
                and manifest.get("sha256", {}).get("README.md") == row["card_sha256"]
            )
        for file in sorted(folder.iterdir()) if folder.is_dir() else []:
            if file.is_file() and any(
                word in file.name.upper() for word in ("LICENSE", "NOTICE", "COPYING")
            ):
                digest = hashlib.sha256(file.read_bytes()).hexdigest()
                row["notices"].append(
                    {
                        "filename": file.name,
                        "sha256": digest,
                        "matches_manifest": manifest is not None
                        and manifest.get("sha256", {}).get(file.name) == digest,
                    }
                )
        row["license_text_locally_present"] = bool(row["notices"])
        row["release_clearance"] = "not_granted_by_this_inventory"
        rows.append(row)
    return {
        "models": rows,
        "scope": "downloaded six M0 model cards and locally present notices; no weight redistribution",
        "limitations": [
            "Card license declarations do not replace preserving full applicable license/NOTICE.",
            "No full weight hash recheck here; model qualification validates download manifests.",
            "Docling downloaded layout/table/OCR assets need separate inventory when available.",
        ],
    }


def docling_asset_inventory(root: Path) -> dict:
    rows = []
    targets = [
        ("layout", "docling-project--docling-layout-heron"),
        ("table", "docling-project--docling-models"),
    ]
    for role, directory in targets:
        metadata_path = root / "artifacts/m0/runtime" / f"{role}-repository.json"
        card_path = root / "models/docling-native" / directory / "README.md"
        if not metadata_path.exists():
            rows.append({"role": role, "status": "repository_metadata_unavailable"})
            continue
        metadata = json.loads(metadata_path.read_text())
        row = {
            "role": role,
            "repo_id": metadata["id"],
            "revision": metadata["sha"],
            "metadata_license_tags": [
                tag for tag in metadata.get("tags", []) if tag.startswith("license:")
            ],
            "official_revision_card": f"https://huggingface.co/{metadata['id']}/blob/{metadata['sha']}/README.md",
            "downloaded_card_present": card_path.is_file(),
            "upstream_separate_notice_filenames": [
                s["rfilename"]
                for s in metadata.get("siblings", [])
                if any(word in s["rfilename"].upper() for word in ("LICENSE", "NOTICE", "COPYING"))
            ],
        }
        if card_path.exists():
            data = card_path.read_bytes()
            match = re.search(r"(?m)^license:\s*([A-Za-z0-9_.-]+)\s*$", data.decode())
            row.update(
                downloaded_card_license=match.group(1) if match else None,
                card_sha256=hashlib.sha256(data).hexdigest(),
            )
        rows.append(row)
    manifests = [
        p
        for p in [
            root / "artifacts/m0/runtime/assets-manifest.json",
            root / "models/docling-native/assets-manifest.json",
        ]
        if p.exists()
    ]
    verified_assets = []
    for path in manifests:
        manifest = json.loads(path.read_text())
        for model in manifest.get("models", []):
            repo = model["repo_id"]
            folder = root / "models/docling-native" / repo.replace("/", "--")
            checked = []
            for name, expected in model.get("sha256", {}).items():
                candidate = folder / name
                if not candidate.resolve().is_relative_to(folder.resolve()):
                    raise ValueError("Docling asset manifest path escapes its model directory")
                actual = None
                if candidate.is_file():
                    with candidate.open("rb") as stream:
                        actual = hashlib.file_digest(stream, "sha256").hexdigest()
                checked.append(
                    {
                        "filename": name,
                        "expected_sha256": expected,
                        "actual_sha256": actual,
                        "matches": actual == expected,
                    }
                )
            verified_assets.append(
                {
                    "repo_id": repo,
                    "revision": model["resolved_revision"],
                    "declared_license": model.get("license"),
                    "revision_matches_repository_metadata": any(
                        r.get("repo_id") == repo and r.get("revision") == model["resolved_revision"]
                        for r in rows
                    ),
                    "files": checked,
                    "all_files_match": bool(checked) and all(r["matches"] for r in checked),
                }
            )
    return {
        "assets": rows,
        "download_manifest_present": bool(manifests),
        "verified_assets": verified_assets,
        "download_manifests": [
            {
                "relative_path": str(path.relative_to(root)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path in manifests
        ],
        "scope": "actual downloaded Docling asset cards plus exact repository metadata; weight completion requires manifest",
        "legal_clearance": False,
    }


def notice_fingerprint(distribution, relative):
    path = distribution.locate_file(relative)
    try:
        content = path.read_bytes()
    except OSError:
        return {"filename": str(relative), "status": "missing_or_unreadable"}
    text = content.decode("utf-8", errors="replace").lower()
    flags = []
    for flag, markers in {
        "AGPL": ["affero"],
        "LGPL": ["gnu lesser general public license", "lgpl"],
        "GPL": ["gnu general public license"],
        "GCC_RUNTIME_EXCEPTION": ["gcc runtime library exception"],
        "NVIDIA_EULA": [
            "nvidia software license agreement",
            "license agreement for nvidia software development kits",
        ],
        "MPL": ["mozilla public license", "mozilla public licence"],
    }.items():
        if any(marker in text for marker in markers):
            flags.append(flag)
    return {
        "filename": str(relative),
        "sha256": hashlib.sha256(content).hexdigest(),
        "bytes": len(content),
        "notice_marker_flags": flags,
    }


def distribution_inventory(site_packages: Path) -> dict:
    rows = []
    for dist in importlib.metadata.distributions(path=[str(site_packages)]):
        rows.append(
            {
                "name": dist.metadata["Name"],
                "version": dist.version,
                "license_expression": dist.metadata.get("License-Expression"),
                "license_declared": dist.metadata.get("License"),
                "license_classifiers": [
                    c for c in dist.metadata.get_all("Classifier", []) if c.startswith("License")
                ],
                "notice_files": [
                    str(f)
                    for f in (dist.files or [])
                    if any(word in str(f).upper() for word in ("LICENSE", "NOTICE", "COPYING"))
                ],
                "notice_fingerprints": [
                    notice_fingerprint(dist, f)
                    for f in (dist.files or [])
                    if any(word in str(f).upper() for word in ("LICENSE", "NOTICE", "COPYING"))
                ],
            }
        )
    return {
        "distributions": sorted(rows, key=lambda r: r["name"].lower()),
        "count": len(rows),
        "scope": "project site-packages metadata only; no system package inventory",
        "status": "installed_metadata_observed" if rows else "project_environment_not_installed",
        "legal_clearance": False,
    }


def compatibility_summary(distributions: list[dict]) -> dict:
    groups = {
        "nvidia_separate_terms": [],
        "copyleft_or_mixed_notice_review": [],
        "missing_declaration_review": [],
        "declared_permissive_notice_required": [],
    }
    for row in distributions:
        name = row["name"].lower().replace("_", "-")
        text = " ".join(
            str(row.get(key) or "")
            for key in ("license_expression", "license_declared", "license_classifiers")
        ).lower()
        minimal = {
            "name": row["name"],
            "version": row["version"],
            "notice_file_count": len(row.get("notice_files", [])),
        }
        if name.startswith("nvidia-"):
            group = "nvidia_separate_terms"
        elif any(term in text for term in ["agpl", "affero", "gpl", "lesser", "mozilla", "mpl-"]):
            group = "copyleft_or_mixed_notice_review"
        elif any(
            term in text
            for term in [
                "mit",
                "bsd",
                "apache",
                "isc",
                "zlib",
                "python software",
                "psf",
                "unlicense",
                "cc0",
                "public domain",
            ]
        ):
            group = "declared_permissive_notice_required"
        else:
            group = "missing_declaration_review"
        groups[group].append(minimal)
    return {
        "groups": groups,
        "counts": {key: len(rows) for key, rows in groups.items()},
        "scope": "metadata triage only; mixed embedded notices need manual component review",
        "binary_redistribution_cleared": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=["publication", "history", "licenses"], default="publication"
    )
    args = parser.parse_args()
    if args.mode == "publication":
        report = scan_tracked(args.root)
    elif args.mode == "history":
        report = scan_history(args.root)
    else:
        report = model_inventory(args.root)
        report["docling_assets"] = docling_asset_inventory(args.root)
        report["installed_dependencies"] = distribution_inventory(
            args.root / ".venv/lib/python3.11/site-packages"
        )
    if args.mode == "licenses":
        report["dependency_compatibility_triage"] = compatibility_summary(
            report["installed_dependencies"]["distributions"]
        )
    report["timestamp"] = datetime.datetime.now(datetime.UTC).isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "mode": args.mode,
                "output": str(args.output),
                "findings": len(report.get("findings", [])),
                "dependency_count": report.get("installed_dependencies", {}).get("count"),
            }
        )
    )
    return 1 if args.mode in {"publication", "history"} and report["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
