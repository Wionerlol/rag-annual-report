"""Finish already-authorized M0 checks after downloads; never advance milestones.

This runner uses only the project interpreter. It never starts Ollama, calls a
paid API, changes a model/dtype, publishes data, or records a human review.
"""

import argparse
import datetime
import json
import os
import subprocess
import time
from pathlib import Path


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--install-pid", type=int, required=True)
    parser.add_argument("--download-pid", type=int, required=True)
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--wait-seconds", type=int, default=7200)
    args = parser.parse_args()
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = Path("artifacts/m0") / f"continuation-{stamp}"
    output.mkdir(parents=True)
    summary = {
        "run_id": stamp,
        "milestone_accepted": False,
        "human_reviews_created": 0,
        "status": "waiting_for_project_environment",
        "checks": [],
    }
    deadline = time.monotonic() + args.wait_seconds
    # Keep the venv symlink path: resolving it would invoke the base interpreter.
    interpreter = str(Path(".venv/bin/python").absolute())

    def progress():
        temp = output / "progress.tmp"
        temp.write_text(json.dumps(summary, indent=2) + "\n")
        temp.replace(output / "progress.json")

    def run(label, command, timeout=1200):
        summary["status"] = label
        progress()
        tick = time.perf_counter()
        with (output / f"{label}.log").open("w") as log:
            try:
                result = subprocess.run(
                    command, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, check=False
                )
                row = {"label": label, "command": command, "exit_code": result.returncode}
            except (OSError, subprocess.TimeoutExpired) as exc:
                row = {"label": label, "command": command, "exit_code": None, "error": repr(exc)}
        row["seconds"] = time.perf_counter() - tick
        summary["checks"].append(row)
        progress()
        return row["exit_code"] == 0

    progress()
    while alive(args.install_pid) and time.monotonic() < deadline:
        time.sleep(10)
    if alive(args.install_pid):
        summary["status"] = "blocked_environment_wait_budget"
    elif not run(
        "project_imports", [interpreter, "-c", "import torch, docling, pdfplumber, transformers"]
    ):
        summary["status"] = "blocked_project_dependencies"
    else:
        run("environment", [interpreter, "scripts/probe_environment.py"])
        run("licenses", [interpreter, "scripts/audit_licenses.py"])
        run("project_pytest", [interpreter, "-m", "pytest", "-q"])
        run(
            "docling",
            [
                interpreter,
                "scripts/qualify_parsers.py",
                "--groups",
                str(args.groups),
                "--output",
                str(output / "parsers"),
                "--evidence",
                f"evidence/m0/parsers-project-{stamp}.json",
                "--docling",
            ],
        )
        cuda_ok = run(
            "cuda",
            [
                interpreter,
                "scripts/monitor_run.py",
                "--label",
                "cuda-project",
                "--",
                interpreter,
                "scripts/qualify_models.py",
                "cuda",
            ],
        )
        if cuda_ok:
            configs = json.loads(Path("configs/models-m0.json").read_text())
            for config in configs:
                role = config["role"]
                marker = Path("models") / role / config["revision"] / "download-complete.json"
                summary["status"] = f"waiting_for_weights_{role}"
                progress()
                while (
                    not marker.exists() and alive(args.download_pid) and time.monotonic() < deadline
                ):
                    time.sleep(10)
                if marker.exists():
                    run(
                        role,
                        [
                            interpreter,
                            "scripts/monitor_run.py",
                            "--label",
                            role + "-project",
                            "--",
                            interpreter,
                            "scripts/qualify_models.py",
                            role,
                        ],
                    )
                else:
                    summary["checks"].append(
                        {
                            "label": role,
                            "exit_code": None,
                            "error": "pinned weights unavailable within wait budget",
                        }
                    )
        else:
            summary["checks"].append(
                {
                    "label": "model_forwards",
                    "exit_code": None,
                    "error": "CUDA prerequisite failed; no silent fallback",
                }
            )
        summary["status"] = (
            "automated_checks_finished"
            if all(r["exit_code"] == 0 for r in summary["checks"])
            else "automated_checks_incomplete"
        )
    progress()
    target = Path("evidence/m0") / f"continuation-{stamp}.json"
    with target.open("x") as stream:
        json.dump(summary, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"summary": str(target), "status": summary["status"]}), flush=True)
    return 0 if summary["status"] == "automated_checks_finished" else 1


if __name__ == "__main__":
    raise SystemExit(main())
