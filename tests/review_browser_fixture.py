"""Optional synthetic-only browser fixture server; never loads corpus inputs."""

import argparse
import hashlib
import json
import runpy
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import pymupdf

from evaluation.review_server import ReviewStore, make_server

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--manifest", type=Path, required=True)
args = parser.parse_args()
root = Path(tempfile.mkdtemp(prefix="rar-review-synthetic-"))
helpers = runpy.run_path("tests/test_review_server.py")
fixture = helpers["store"].__wrapped__(root)
store = next(fixture)
store.close()
pdf = root / "synthetic.pdf"
with pymupdf.open() as d:
    p = d.new_page()
    p.insert_text((60, 80), "SYNTHETIC PAGE A - amount 1 CNY")
    p = d.new_page()
    p.insert_text((60, 80), "SYNTHETIC PAGE B - parser test")
    d.save(root / "valid.pdf")
pdf.write_bytes((root / "valid.pdf").read_bytes())
sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
version = "sha256:" + sha
for filename in ["registry", "questions", "parsing"]:
    rows = [json.loads(x) for x in (root / f"{filename}.jsonl").read_text().splitlines()]
    if filename == "registry":
        rows[0].update(sha256=sha, document_version_id=version, page_count=2)
    elif filename == "questions":
        rows[0]["ground_truth"]["anchors"][0].update(sha256=sha, document_version_id=version)
    else:
        rows[0].update(sha256=sha, document_version_id=version, page_indices=[1])
    helpers["write_jsonl"](root / f"{filename}.jsonl", rows)
store = ReviewStore(
    root / "questions.jsonl", root / "parsing.jsonl", root / "registry.jsonl", root / "browser-work"
)
server, token = make_server(store, port=0)
args.manifest.write_text(
    json.dumps({"url": f"http://127.0.0.1:{server.server_port}/#token={token}", "root": str(root)})
)
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    server.server_close()
