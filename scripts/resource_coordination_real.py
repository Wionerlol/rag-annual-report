"""M0 real Windows Ollama/WSL Torch cooperative GPU qualification only.

The flock coordinates these probe subprocesses, not Windows applications or
other callers. Busy detection is conservative: any resident Ollama model blocks
Torch. Only a model requested by this run from an initially empty service may
be unloaded. No service startup, migration, config change or paid API is used.
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from scripts.qualify_ollama import request, unload


class ExternalBusy(RuntimeError):
    pass


def ensure_empty(state):
    if state.get("models"):
        raise ExternalBusy("resident Ollama model detected; refusing Torch GPU work")


def gpu_observation():
    proc = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,memory.total,utilization.gpu",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"nvidia-smi observation failed with exit {proc.returncode}")
    return {"exit_code": proc.returncode, "csv": proc.stdout.strip()}


def load_own_model(model, windows, ownership_started=lambda: None):
    ensure_empty(request("/api/ps", None, windows, 10))
    ownership_started()
    response = request(
        "/api/chat",
        {
            "model": model,
            "stream": False,
            "think": False,
            "keep_alive": "2m",
            "options": {"num_ctx": 8192, "temperature": 0, "num_predict": 64},
            "format": {
                "type": "object",
                "properties": {"marker": {"type": "string"}},
                "required": ["marker"],
                "additionalProperties": False,
            },
            "messages": [
                {
                    "role": "user",
                    "content": "Synthetic GPU coordination test. Return JSON marker M0_COORD_7913.",
                }
            ],
        },
        windows,
        300,
    )
    state = request("/api/ps", None, windows, 10)
    own = next((row for row in state["models"] if row["name"] == model), None)
    if own is None or own.get("size_vram", 0) <= 0:
        raise RuntimeError("test model is not GPU resident after inference")
    if json.loads(response["message"]["content"]) != {"marker": "M0_COORD_7913"}:
        raise RuntimeError("synthetic Ollama marker did not match")
    return {
        "resident": own,
        "prompt_eval_count": response.get("prompt_eval_count"),
        "eval_count": response.get("eval_count"),
        "total_duration_ns": response.get("total_duration"),
    }


def torch_workload():
    # Called only after both the cooperating lock and empty Ollama check.
    import torch

    torch.manual_seed(17)
    torch.set_num_threads(4)
    torch.cuda.reset_peak_memory_stats()
    cpu = torch.randn(1024, 1024)
    reference = cpu @ cpu.T
    device = cpu.cuda()
    result = device @ device.T
    torch.cuda.synchronize()
    torch.testing.assert_close(result.cpu(), reference, rtol=1e-4, atol=1e-3)
    return {
        "torch": torch.__version__,
        "cuda_runtime": torch.version.cuda,
        "device": torch.cuda.get_device_name(),
        "finite": bool(torch.isfinite(result).all()),
        "max_absolute_error": float((result.cpu() - reference).abs().max()),
        "peak_allocated_bytes": torch.cuda.max_memory_allocated(),
        "peak_reserved_bytes": torch.cuda.max_memory_reserved(),
    }


def write_record(path, row):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n")
    temp.replace(path)


def worker(kind, folder, lock, model, windows):
    record = {
        "kind": kind,
        "requested": time.monotonic(),
        "status": "running",
        "owns_model_request": False,
        "exit_code": None,
    }
    record_path = folder / f"{kind}.json"
    write_record(record_path, record)
    if kind.startswith("torch"):
        (folder / "torch-requested").touch()
    exit_code = 1
    try:
        with lock.open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            record["entered"] = time.monotonic()
            record["wait_seconds"] = record["entered"] - record["requested"]
            record["gpu_before"] = gpu_observation()
            if kind == "ollama":

                def ownership_started():
                    # Persist ownership before the request for timeout recovery.
                    record["owns_model_request"] = True
                    write_record(record_path, record)
                    (folder / "ollama-acquired").touch()

                record["inference"] = load_own_model(model, windows, ownership_started)
                record["gpu_resident"] = gpu_observation()
                deadline = time.monotonic() + 15
                while not (folder / "torch-requested").exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                record["unloaded"] = unload(model, windows)
                ensure_empty(record["unloaded"])
                record["owned_model_unloaded"] = True
            else:
                state = request("/api/ps", None, windows, 10)
                ensure_empty(state)
                record["ollama_empty_at_gpu_entry"] = True
                record["workload"] = torch_workload()
            record["status"] = "passed"
            record["gpu_after"] = gpu_observation()
            record["left"] = time.monotonic()
            exit_code = 0
    except ExternalBusy as exc:
        record.update(status="refused_busy", error=str(exc))
        exit_code = 3
    except Exception as exc:  # noqa: BLE001 - qualification records actual process failures
        record.update(status="failed", error=repr(exc))
    finally:
        if (
            kind == "ollama"
            and record["owns_model_request"]
            and not record.get("owned_model_unloaded")
        ):
            try:
                state = request("/api/ps", None, windows, 10)
                if any(row["name"] == model for row in state["models"]):
                    record["cleanup_unloaded"] = unload(model, windows)
            except Exception as exc:  # noqa: BLE001 - retain cleanup failure, no fallback
                record["cleanup_error"] = repr(exc)
                exit_code = 1
        record["exit_code"] = exit_code
        record.setdefault("left", time.monotonic())
        write_record(record_path, record)
    return exit_code


def child_command(kind, folder, lock, model, windows):
    args = [
        sys.executable,
        "-m",
        "scripts.resource_coordination_real",
        "--worker",
        kind,
        "--run-dir",
        str(folder),
        "--lock",
        str(lock),
        "--model",
        model,
    ]
    return [*args, "--windows"] if windows else args


def wait_child(process, samples, deadline):
    while process.poll() is None:
        if time.monotonic() >= deadline:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            raise TimeoutError("resource coordination child exceeded explicit timeout")
        samples.append({"monotonic": time.monotonic(), **gpu_observation()})
        time.sleep(0.5)
    return process.returncode


def stop_children(children):
    errors = []
    for index, child in enumerate(children):
        try:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired) as exc:
            # Continue cleaning other children and the owned model even if one fails.
            errors.append({"child_index": index, "error": repr(exc)})
    return errors


def run(folder, lock, model, windows, timeout):
    folder.mkdir(parents=True, exist_ok=False)
    lock.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "synthetic": True,
        "scope": "real Ollama inference and Torch CUDA subprocesses",
        "model": model,
        "gpu_columns": ["memory.used MiB", "memory.total MiB", "utilization %"],
        "service_started": False,
        "status": "running",
        "samples": [],
        "limitations": [
            "flock constrains cooperating probe processes only.",
            "Ollama residency checks cannot atomically reserve Windows GPU against unrelated apps.",
        ],
    }
    children = []
    own_external = False
    deadline = time.monotonic() + timeout
    try:
        initial = request("/api/ps", None, windows, 10)
        ensure_empty(initial)
        summary["initial_ollama_empty"] = True
        summary["initial_gpu"] = gpu_observation()
        with (folder / "ollama.log").open("w") as log:
            first = subprocess.Popen(
                child_command("ollama", folder, lock, model, windows),
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            children.append(first)
            while not (folder / "ollama-acquired").exists() and first.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Ollama worker did not enter cooperating lock")
                time.sleep(0.05)
            if not (folder / "ollama-acquired").exists():
                raise RuntimeError("Ollama worker failed before acquiring lock")
            with (folder / "torch.log").open("w") as torch_log:
                second = subprocess.Popen(
                    child_command("torch", folder, lock, model, windows),
                    stdout=torch_log,
                    stderr=subprocess.STDOUT,
                )
                children.append(second)
                summary["ollama_exit"] = wait_child(first, summary["samples"], deadline)
                summary["torch_exit"] = wait_child(second, summary["samples"], deadline)
        summary["cooperating"] = {
            kind: json.loads((folder / f"{kind}.json").read_text()) for kind in ["ollama", "torch"]
        }
        a, b = summary["cooperating"]["ollama"], summary["cooperating"]["torch"]
        summary["lock_nonoverlap"] = a["left"] <= b.get("entered", 0)
        if (
            summary["ollama_exit"] != 0
            or summary["torch_exit"] != 0
            or not summary["lock_nonoverlap"]
        ):
            raise RuntimeError("cooperative real workloads failed or overlapping critical sections")
        ensure_empty(request("/api/ps", None, windows, 10))

        # Simulate an external consumer with this run's own synthetic model.
        # The subsequent Torch process must refuse before importing/using Torch.
        def external_ownership_started():
            nonlocal own_external
            own_external = True

        summary["external_busy_setup"] = load_own_model(model, windows, external_ownership_started)
        with (folder / "torch-negative.log").open("w") as log:
            negative = subprocess.Popen(
                child_command("torch-negative", folder, lock, model, windows),
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            children.append(negative)
            summary["negative_exit"] = wait_child(negative, summary["samples"], deadline)
        summary["external_busy_result"] = json.loads((folder / "torch-negative.json").read_text())
        if (
            summary["negative_exit"] != 3
            or summary["external_busy_result"]["status"] != "refused_busy"
        ):
            raise RuntimeError("external busy case failed to refuse Torch work")
        summary["status"] = "passed"
    except Exception as exc:  # noqa: BLE001 - report genuine qualification failure
        summary.update(status="failed", error=repr(exc))
    finally:
        cleanup_errors = stop_children(children)
        if cleanup_errors:
            summary.update(status="failed", child_cleanup_errors=cleanup_errors)
        ownership = folder / "ollama.json"
        ownership_record = json.loads(ownership.read_text()) if ownership.exists() else {}
        requested = ownership_record.get("owns_model_request") and not ownership_record.get(
            "owned_model_unloaded"
        )
        if own_external or requested:
            try:
                current = request("/api/ps", None, windows, 10)
                if any(row["name"] == model for row in current["models"]):
                    unload(model, windows)
                summary["final_ollama"] = request("/api/ps", None, windows, 10)
                ensure_empty(summary["final_ollama"])
            except Exception as exc:  # noqa: BLE001 - explicit cleanup failure
                summary.update(status="failed", cleanup_error=repr(exc))
        summary["child_exit_codes"] = [child.returncode for child in children]
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--lock", type=Path, default=Path("artifacts/locks/gpu.lock"))
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--worker", choices=["ollama", "torch", "torch-negative"])
    args = parser.parse_args()
    if args.worker:
        if args.run_dir is None:
            parser.error("worker requires --run-dir")
        return worker(args.worker, args.run_dir, args.lock, args.model, args.windows)
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    folder = args.run_dir or Path("artifacts/m0") / f"real-coordination-{stamp}"
    result = run(folder, args.lock, args.model, args.windows, args.timeout)
    result.update(
        timestamp=stamp, script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    )
    out = Path("evidence/m0") / f"resource-coordination-real-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"evidence": str(out), "status": result["status"]}))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
