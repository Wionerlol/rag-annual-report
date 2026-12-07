"""IV-02 cooperation probe; this is not yet the M1 runtime scheduler.

flock only coordinates participating WSL processes. Windows/external consumers
remain outside this lock. nvidia-smi evidence does not confer an exclusive GPU.
"""

import argparse
import datetime
import fcntl
import json
import multiprocessing
import subprocess
import time
from pathlib import Path


def contender(lock, queue, label, hold):
    requested = time.monotonic()
    with open(lock, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        entered = time.monotonic()
        time.sleep(hold)
        left = time.monotonic()
    queue.put(
        {
            "label": label,
            "requested": requested,
            "entered": entered,
            "left": left,
            "wait_seconds": entered - requested,
        }
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hold-seconds", type=float, default=0.5)
    args = parser.parse_args()
    folder = Path("artifacts/locks")
    folder.mkdir(parents=True, exist_ok=True)
    queue = multiprocessing.Queue()
    processes = [
        multiprocessing.Process(
            target=contender, args=(str(folder / "gpu.lock"), queue, name, args.hold_seconds)
        )
        for name in ["simulated-cli", "simulated-web"]
    ]
    for p in processes:
        p.start()
    for p in processes:
        p.join(10)
        if p.is_alive():
            p.terminate()
            raise RuntimeError("lock probe timed out")
        if p.exitcode != 0:
            raise RuntimeError(f"child failed: {p.exitcode}")
    rows = sorted([queue.get(timeout=2) for _ in processes], key=lambda r: r["entered"])
    passed = rows[0]["left"] <= rows[1]["entered"]
    gpu = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,memory.total,utilization.gpu",
            "--format=csv,noheader",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    result = {
        "timestamp": stamp,
        "cooperative_lock_passed": passed,
        "processes": rows,
        "gpu_observation": gpu.stdout,
        "gpu_observation_exit": gpu.returncode,
        "scope": "real cross-process flock; simulated clients, no GPU workload",
        "external_exclusion_verified": False,
    }
    out = Path("evidence/m0") / f"cooperation-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(out)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
