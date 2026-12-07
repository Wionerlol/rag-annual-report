"""Read-only environment evidence; no service or system configuration changes."""

import datetime
import importlib.metadata
import json
import platform
import shutil
import sqlite3
import subprocess
from pathlib import Path


def command(args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=30, check=False)
        return {"command": args, "exit_code": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": args, "error": str(exc)}


def main():
    result = {
        "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "disk_free_bytes": shutil.disk_usage(".").free,
        "commands": [
            command(c)
            for c in [
                ["uv", "--version"],
                ["nvidia-smi"],
                ["free", "-b"],
                ["node", "--version"],
                ["npm", "--version"],
                ["git", "--version"],
                ["cat", "/etc/os-release"],
                ["git", "rev-parse", "HEAD"],
                ["git", "status", "--short"],
                ["uname", "-a"],
            ]
        ],
        "packages": {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()},
    }
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path("evidence/m0") / f"environment-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
