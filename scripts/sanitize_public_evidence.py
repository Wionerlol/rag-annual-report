"""Opt-in minimization of machine metadata in public evidence, preserving originals.

Only evidence/*.json,jsonl,log files are eligible. Numerical measurements,
versions, status and error text remain; local paths/hostnames and the unrelated
system-package inventory are minimized. This never rewrites Git history.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
from pathlib import Path

RELEVANT_PACKAGES = {
    "torch",
    "transformers",
    "sentence-transformers",
    "numpy",
    "pymupdf",
    "pdfplumber",
    "docling",
    "docling-slim",
    "docling-core",
    "pydantic",
    "pytest",
    "ruff",
    "huggingface-hub",
    "tokenizers",
    "safetensors",
}
PATH_PATTERNS = [
    (re.compile(r'/(?:home|Users)/[^/\s"\x27]+'), "<USER_HOME>"),
    (re.compile(r'/tmp/[^\s"\x27<>\],;)]+'), "<TEMP_PATH>"),
    (re.compile(r'/mnt/[a-z]/[^\s"\x27<>\],;)]+'), "<WINDOWS_PATH>"),
    (re.compile(r'\b[A-Za-z]:\\[^\s"\x27<>\],;)]+'), "<WINDOWS_PATH>"),
]


def redact_string(value: str, actions: set[str]) -> str:
    for pattern, replacement in PATH_PATTERNS:
        value, count = pattern.subn(replacement, value)
        if count:
            actions.add("local_path_redacted")
    return value


def clean_value(value, actions):
    if isinstance(value, list):
        return [clean_value(child, actions) for child in value]
    if isinstance(value, dict):
        cleaned = {}
        for key, child in value.items():
            if key == "packages" and isinstance(child, dict) and len(child) > 100:
                child = {
                    name: version
                    for name, version in child.items()
                    if name.lower().replace("_", "-") in RELEVANT_PACKAGES
                }
                actions.add("system_package_inventory_restricted_to_project_relevant_packages")
            cleaned[key] = clean_value(child, actions)
        if cleaned.get("command") in (["uname", "-a"], ["hostname"]) and isinstance(
            cleaned.get("stdout"), str
        ):
            previous = cleaned["stdout"]
            if cleaned["command"] == ["uname", "-a"]:
                cleaned["stdout"] = re.sub(r"^(Linux\s+)\S+", r"\1<HOSTNAME>", previous)
            elif previous.strip():
                cleaned["stdout"] = "<HOSTNAME>\n"
            if cleaned["stdout"] != previous:
                actions.add("host_identifier_redacted")
        return cleaned
    return redact_string(value, actions) if isinstance(value, str) else value


def sanitized_bytes(name: str, data: bytes) -> tuple[bytes, list[str]]:
    actions: set[str] = set()
    text = data.decode("utf-8")
    suffix = Path(name).suffix
    if suffix == ".json":
        value = clean_value(json.loads(text), actions)
        updated = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    elif suffix == ".jsonl":
        values = [
            clean_value(json.loads(line), actions) for line in text.splitlines() if line.strip()
        ]
        updated = "".join(json.dumps(value, ensure_ascii=False) + "\n" for value in values)
    else:
        updated = redact_string(text, actions)
    return (updated.encode() if actions else data), sorted(actions)


def sanitize_file(root: Path, relative: str, originals: Path) -> dict | None:
    path = Path(relative)
    if (
        path.is_absolute()
        or ".." in path.parts
        or path.parts[:1] != ("evidence",)
        or path.suffix not in {".json", ".jsonl", ".log"}
    ):
        raise ValueError("only repository-relative evidence JSON/JSONL/log paths are eligible")
    target = root / path
    if target.is_symlink() or not target.resolve().is_relative_to((root / "evidence").resolve()):
        raise ValueError("evidence symlinks/path escapes are not eligible")
    data = target.read_bytes()
    sanitized, actions = sanitized_bytes(relative, data)
    if not actions:
        return None
    original_sha = hashlib.sha256(data).hexdigest()
    destination = originals / original_sha / path.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if destination.read_bytes() != data:
            raise ValueError("original evidence backup collision")
    else:
        with destination.open("xb") as stream:
            stream.write(data)
    temporary = target.with_name(target.name + ".sanitizing")
    with temporary.open("xb") as stream:
        stream.write(sanitized)
    temporary.replace(target)
    return {
        "public_path": relative,
        "original_sha256": original_sha,
        "sanitized_sha256": hashlib.sha256(sanitized).hexdigest(),
        "actions": actions,
        "original_backup": f"artifacts/publication-originals/{original_sha}/{path.name}",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Explicitly write redacted public files and private originals",
    )
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    if args.manifest.exists():
        parser.error("manifest exists; choose a new immutable observation path")
    rows = []
    for path in args.paths:
        if args.apply:
            result = sanitize_file(args.root, path, args.root / "artifacts/publication-originals")
        else:
            source = args.root / path
            _, actions = sanitized_bytes(path, source.read_bytes())
            result = {"public_path": path, "actions": actions} if actions else None
        if result:
            rows.append(result)
    report = {
        "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
        "applied": args.apply,
        "files": rows,
        "history_rewritten": False,
        "scope": "current evidence machine metadata minimization, original bytes retained privately",
    }
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    with args.manifest.open("x") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"applied": args.apply, "changed_files": len(rows)}))


if __name__ == "__main__":
    main()
