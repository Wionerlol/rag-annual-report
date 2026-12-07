"""Synthetic model files: immutable weight reuse must detect corruption."""

import hashlib
import json

import pytest

from scripts.download_models import download


def prepare(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = {"role": "E0", "repo_id": "synthetic/model", "revision": "synthetic-fixed-revision"}
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/models-m0.json").write_text(json.dumps([config]))
    folder = tmp_path / "models/E0/synthetic-fixed-revision"
    folder.mkdir(parents=True)
    content = b"synthetic-not-model-weights"
    (folder / "weights.bin").write_bytes(content)
    marker = {"model": config, "sha256": {"weights.bin": hashlib.sha256(content).hexdigest()}}
    (folder / "download-complete.json").write_text(json.dumps(marker))
    return folder


def test_reuses_verified_local_weights_without_network(tmp_path, monkeypatch):
    prepare(tmp_path, monkeypatch)

    def forbidden(*args, **kwargs):
        raise AssertionError("verified reuse must not contact a server")

    monkeypatch.setattr("scripts.download_models.subprocess.run", forbidden)
    assert download("E0")["passed"]


def test_changed_weight_bytes_are_not_recertified(tmp_path, monkeypatch):
    folder = prepare(tmp_path, monkeypatch)
    (folder / "weights.bin").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="corrupt"):
        download("E0")


def test_mismatched_manifest_identity_is_rejected(tmp_path, monkeypatch):
    folder = prepare(tmp_path, monkeypatch)
    path = folder / "download-complete.json"
    marker = json.loads(path.read_text())
    marker["model"]["revision"] = "another-revision"
    path.write_text(json.dumps(marker))
    with pytest.raises(ValueError, match="identity"):
        download("E0")
