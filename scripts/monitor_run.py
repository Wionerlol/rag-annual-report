"""Capture real process status and GPU memory curve without hiding exit codes."""

import argparse
import datetime
import json
import subprocess
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command is required")
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    directory = Path("evidence/m0")
    directory.mkdir(parents=True, exist_ok=True)
    # Labels are identifiers, never filesystem paths supplied by documents.
    if not args.label.replace("-", "").replace("_", "").isalnum():
        parser.error("label must contain only letters, numbers, hyphens and underscores")
    prefix = directory / f"{args.label}-{stamp}"
    samples = []
    started = time.perf_counter()
    with prefix.with_suffix(".log").open("w") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        while process.poll() is None:
            try:
                gpu = subprocess.run(
                    [
                        "nvidia-smi",
                        "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                samples.append(
                    {
                        "seconds": time.perf_counter() - started,
                        "gpu_csv": gpu.stdout.strip(),
                        "exit_code": gpu.returncode,
                    }
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                samples.append({"seconds": time.perf_counter() - started, "error": repr(exc)})
            time.sleep(0.5)
    result = {
        "command": command,
        "exit_code": process.returncode,
        "seconds": time.perf_counter() - started,
        "samples": samples,
        "gpu_columns": ["memory.used MiB", "memory.total MiB", "utilization %", "temperature C"],
    }
    prefix.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"evidence_prefix": str(prefix), "exit_code": process.returncode}))
    return process.returncode


if __name__ == "__main__":
    raise SystemExit(main())
