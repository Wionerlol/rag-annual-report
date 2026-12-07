"""Recover one locked x86_64 wheel with bounded, resumable HTTP range parts.

Transport recovery only: exact uv.lock URL, length and SHA-256 are mandatory.
Does not install, alter dependencies, or replace an active uv operation.
"""

import argparse
import concurrent.futures
import hashlib
import json
import re
import subprocess
import time
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


def validate_part(headers, size, start, end, total):
    ranges = re.findall(r"(?im)^content-range:\s*bytes (\d+)-(\d+)/(\d+)\s*$", headers)
    if not ranges or tuple(map(int, ranges[-1])) != (start, end, total):
        raise ValueError("server did not return the requested exact byte range")
    if size != end - start + 1:
        raise ValueError("range byte length mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", default="nvidia-cusparse-cu12")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--output", type=Path, default=Path("artifacts/m0/locked-wheel"))
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        parser.error("workers must be between 1 and 8")
    lock = Path("uv.lock")
    package = next(
        p for p in tomllib.loads(lock.read_text())["package"] if p["name"] == args.package
    )
    wheels = [w for w in package["wheels"] if "x86_64" in w["url"] and "manylinux" in w["url"]]
    if len(wheels) != 1:
        raise ValueError("recovery requires exactly one locked manylinux x86_64 wheel")
    wheel = wheels[0]
    expected_hash = wheel["hash"].removeprefix("sha256:")
    folder = args.output / expected_hash
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / Path(urlsplit(wheel["url"]).path).name
    started = time.monotonic()
    chunk_size = 8 * 1024 * 1024

    def fetch(start):
        end = min(start + chunk_size, wheel["size"]) - 1
        part = folder / f"{start}-{end}.part"
        header = part.with_suffix(".headers")
        if part.exists() and header.exists():
            validate_part(header.read_text(), part.stat().st_size, start, end, wheel["size"])
            return part
        temporary = part.with_suffix(".incomplete")
        result = subprocess.run(
            [
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--max-time",
                "180",
                "--retry",
                "1",
                "--retry-delay",
                "1",
                "--range",
                f"{start}-{end}",
                "--max-filesize",
                str(end - start + 1),
                "--dump-header",
                str(header),
                "--output",
                str(temporary),
                wheel["url"],
            ],
            capture_output=True,
            text=True,
            timeout=380,
            check=False,
        )
        part.with_suffix(".curl.log").write_text(result.stderr)
        if result.returncode:
            raise RuntimeError(
                f"curl range {start}-{end} exited {result.returncode}: {result.stderr[:300]}"
            )
        validate_part(header.read_text(), temporary.stat().st_size, start, end, wheel["size"])
        temporary.replace(part)
        print(f"completed bytes {start}-{end}", flush=True)
        return part

    if not output.exists():
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            parts = list(pool.map(fetch, range(0, wheel["size"], chunk_size)))
        temporary = output.with_suffix(".assembling")
        digest = hashlib.sha256()
        with temporary.open("wb") as stream:
            for part in parts:
                data = part.read_bytes()
                digest.update(data)
                stream.write(data)
        if digest.hexdigest() != expected_hash or temporary.stat().st_size != wheel["size"]:
            raise ValueError("assembled wheel differs from uv.lock; installation forbidden")
        temporary.replace(output)
    if hashlib.sha256(output.read_bytes()).hexdigest() != expected_hash:
        raise ValueError("existing wheel differs from lock")
    record = {
        "package": package["name"],
        "version": package["version"],
        "wheel": wheel,
        "locked_sha256_verified": True,
        "uv_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
        "workers": args.workers,
        "seconds": time.monotonic() - started,
        "local_wheel": str(output),
        "scope": "same locked URL and bytes; range transport only",
    }
    (folder / "verified.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
