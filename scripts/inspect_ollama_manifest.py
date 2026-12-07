"""Read an installed Ollama manifest without starting or changing Ollama."""

import argparse
import datetime
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models-dir", type=Path, required=True)
    parser.add_argument("--model", default="qwen3.5")
    parser.add_argument("--tag", default="9b")
    args = parser.parse_args()
    if any(
        "/" in value or "\\" in value or value in {".", ".."} for value in [args.model, args.tag]
    ):
        parser.error("model and tag must be simple identifiers")
    path = args.models_dir / "manifests/registry.ollama.ai/library" / args.model / args.tag
    content = path.read_bytes()
    manifest = json.loads(content)
    result = {
        "model": f"{args.model}:{args.tag}",
        "manifest_path": str(path),
        "manifest_sha256": hashlib.sha256(content).hexdigest(),
        "manifest": manifest,
        "layers": [],
        "service_contacted": False,
    }
    for entry in [manifest["config"], *manifest["layers"]]:
        blob = args.models_dir / "blobs" / entry["digest"].replace(":", "-")
        row = {
            "media_type": entry["mediaType"],
            "declared_digest": entry["digest"],
            "declared_bytes": entry["size"],
            "actual_bytes": blob.stat().st_size,
            "content_hash_verified": False,
        }
        if row["actual_bytes"] != row["declared_bytes"]:
            raise ValueError("installed model layer size mismatch")
        if row["actual_bytes"] < 100_000 and (
            "license" in row["media_type"] or entry == manifest["config"]
        ):
            data = blob.read_bytes()
            row["content_hash_verified"] = (
                "sha256:" + hashlib.sha256(data).hexdigest() == entry["digest"]
            )
            if not row["content_hash_verified"]:
                raise ValueError("installed metadata/license hash mismatch")
            if "license" in row["media_type"]:
                row["apache_2_0_text_detected"] = (
                    b"Apache License" in data and b"Version 2.0" in data
                )
            else:
                row["config"] = json.loads(data)
        result["layers"].append(row)
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    out = Path("evidence/m0") / f"ollama-installed-{stamp}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
