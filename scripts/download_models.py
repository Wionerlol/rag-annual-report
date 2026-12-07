"""Download pinned weights only (never call hosted inference)."""

import argparse
import datetime
import hashlib
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def download(role, backend="hub"):
    config = next(
        r for r in json.loads(Path("configs/models-m0.json").read_text()) if r["role"] == role
    )
    folder = Path("models") / role / config["revision"]
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / "download-complete.json"
    if marker.exists():
        previous = json.loads(marker.read_text())
        if previous["model"] != config:
            raise ValueError("existing download manifest has a different model identity")
        for name, expected in previous["sha256"].items():
            with (folder / name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"existing model asset is corrupt: {name}; restore explicitly")
        return {
            "model": config,
            "passed": True,
            "path": str(folder),
            "reused_verified_sha256": previous["sha256"],
        }
    url = f"https://huggingface.co/api/models/{config['repo_id']}/revision/{config['revision']}"
    metadata = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "60", url],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(metadata.stdout)
    files = [s["rfilename"] for s in info["siblings"]]
    has_safe = any(f.endswith(".safetensors") and "/" not in f for f in files)
    selected = [
        f
        for f in files
        if "/" not in f
        and (
            f.endswith((".json", ".txt", ".model", ".md", ".safetensors"))
            or f in ["LICENSE", "NOTICE"]
            or (f == "pytorch_model.bin" and not has_safe)
        )
    ]
    rows = []
    if backend == "hub":
        from huggingface_hub import snapshot_download

        tick = time.perf_counter()
        snapshot_download(
            config["repo_id"],
            revision=config["revision"],
            local_dir=folder,
            allow_patterns=selected,
            max_workers=4,
            token=False,
        )
        rows.append(
            {"backend": "huggingface_hub", "exit_code": 0, "seconds": time.perf_counter() - tick}
        )
    for name in selected:
        target = folder / name
        if target.exists():
            continue
        temp = folder / (name + ".partial")
        tick = time.perf_counter()
        response = subprocess.run(
            [
                "curl",
                "--fail",
                "--location",
                "--silent",
                "--show-error",
                "--connect-timeout",
                "20",
                "--max-time",
                "900",
                "--retry",
                "1",
                "--output",
                str(temp),
                f"https://huggingface.co/{config['repo_id']}/resolve/{config['revision']}/{name}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        row = {
            "file": name,
            "exit_code": response.returncode,
            "seconds": time.perf_counter() - tick,
            "stderr": response.stderr,
        }
        rows.append(row)
        if response.returncode == 0:
            temp.rename(target)
            row["bytes"] = target.stat().st_size
        else:
            break
    passed = all(r["exit_code"] == 0 for r in rows)
    if passed:
        hashes = {}
        for name in selected:
            with (folder / name).open("rb") as stream:
                hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
        (folder / "download-complete.json").write_text(
            json.dumps({"model": config, "sha256": hashes}, indent=2) + "\n"
        )
    return {"model": config, "files": rows, "passed": passed, "path": str(folder)}


def run_role(role, backend):
    try:
        result = download(role, backend)
    except Exception as exc:  # noqa: BLE001 - preserve qualification failures with nonzero exit
        result = {"role": role, "passed": False, "error": repr(exc)}
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    out = Path("evidence/m0") / f"download-{role}-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{role}: {result['passed']}", flush=True)
    return result["passed"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("roles", nargs="+")
    parser.add_argument("--backend", choices=["hub", "curl"], default="hub")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    if len(args.roles) != len(set(args.roles)):
        parser.error("duplicate roles would write the same model directory")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda role: run_role(role, args.backend), args.roles))
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
