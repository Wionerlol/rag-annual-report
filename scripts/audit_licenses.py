"""Inventory installed distribution declarations; not legal clearance."""

import importlib.metadata
import json
from pathlib import Path

rows = []
for d in importlib.metadata.distributions():
    rows.append(
        {
            "name": d.metadata["Name"],
            "version": d.version,
            "license_expression": d.metadata.get("License-Expression"),
            "license": d.metadata.get("License"),
            "classifiers": [
                c for c in d.metadata.get_all("Classifier", []) if c.startswith("License")
            ],
            "license_files": [
                str(f)
                for f in (d.files or [])
                if any(s in str(f).upper() for s in ["LICENSE", "COPYING", "NOTICE"])
            ],
        }
    )
path = Path("evidence/m0/licenses-installed.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(sorted(rows, key=lambda r: r["name"].lower()), indent=2) + "\n")
print(f"{len(rows)} distribution declarations: {path}")
