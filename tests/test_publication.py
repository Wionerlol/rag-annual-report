"""Publication checks report categories without copying secrets or report text."""

import hashlib
import json

from scripts.audit_publication import inspect_file, model_inventory


def test_secret_report_does_not_echo_credential():
    secret = "ghp_" + "A" * 36
    findings = inspect_file("evidence/m0/example.log", ("token=" + secret).encode())
    assert findings == ["credential_token"]
    assert secret not in json.dumps(findings)


def test_binary_and_private_root_rejected_even_without_pdf_extension():
    assert inspect_file("data/raw/example.dat", b"%PDF-1.7\n") == [
        "private_artifact_directory",
        "raw_binary_magic",
    ]
    assert "excluded_binary_or_sensitive_filename" in inspect_file("model.SAFETENSORS", b"")


def test_machine_metadata_and_derived_payload_findings():
    payload = {
        "packages": {str(i): "1" for i in range(101)},
        "commands": [{"command": ["uname", "-a"], "stdout": "host"}],
        "interpreter": "/home/synthetic/.venv/bin/python",
        "exact_text": "synthetic report",
    }
    assert inspect_file("evidence/m0/env.json", json.dumps(payload).encode()) == [
        "broad_system_package_inventory",
        "host_identifier_command_output",
        "local_absolute_path",
        "possible_report_derived_payload",
    ]


def test_source_code_examples_and_metadata_are_not_report_payload():
    assert inspect_file("scripts/example.py", b"path = '/home/synthetic/project'\n") == []
    assert inspect_file("evidence/m0/metadata.json", b'{"exact_text": null, "sha256": "abc"}') == []


def test_model_card_license_checked_against_download_hash(tmp_path):
    config = {"role": "E0", "repo_id": "synthetic/model", "revision": "fixed", "license": "mit"}
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/models-m0.json").write_text(json.dumps([config]))
    folder = tmp_path / "models/E0/fixed"
    folder.mkdir(parents=True)
    card = b"---\nlicense: mit\n---\nSynthetic card\n"
    (folder / "README.md").write_bytes(card)
    (folder / "download-complete.json").write_text(
        json.dumps({"model": config, "sha256": {"README.md": hashlib.sha256(card).hexdigest()}})
    )
    row = model_inventory(tmp_path)["models"][0]
    assert row["downloaded_card_license"] == "mit"
    assert row["card_hash_matches_download_manifest"]
    assert not row["license_text_locally_present"]
    assert row["release_clearance"] == "not_granted_by_this_inventory"


def test_sanitizer_retains_real_measurements_versions_and_original_bytes(tmp_path):
    from scripts.sanitize_public_evidence import sanitize_file

    path = tmp_path / "evidence/m0/environment.json"
    path.parent.mkdir(parents=True)
    original = json.dumps(
        {
            "seconds": 1.25,
            "status": "failed",
            "python": "3.11.17",
            "error": "failed at /tmp/private/file.py",
            "interpreter": "/home/example/project/.venv/bin/python",
            "command": ["uname", "-a"],
            "stdout": "Linux private-host 6.6.87 WSL2\n",
            "packages": {"torch": "2.9.1", **{f"unrelated{i}": "1" for i in range(101)}},
        }
    ).encode()
    path.write_bytes(original)
    result = sanitize_file(
        tmp_path, "evidence/m0/environment.json", tmp_path / "artifacts/publication-originals"
    )
    clean = json.loads(path.read_bytes())
    assert clean["seconds"] == 1.25 and clean["status"] == "failed" and clean["python"] == "3.11.17"
    assert "private-host" not in clean["stdout"] and "/home/example" not in clean["interpreter"]
    assert clean["packages"] == {"torch": "2.9.1"}
    assert inspect_file("evidence/m0/environment.json", path.read_bytes()) == []
    assert (tmp_path / result["original_backup"]).read_bytes() == original
    assert result["original_sha256"] == hashlib.sha256(original).hexdigest()
    assert (
        sanitize_file(
            tmp_path, "evidence/m0/environment.json", tmp_path / "artifacts/publication-originals"
        )
        is None
    )


def test_sanitizer_rejects_paths_outside_evidence(tmp_path):
    import pytest

    from scripts.sanitize_public_evidence import sanitize_file

    for path in ["../secret.json", "/tmp/secret.json", "scripts/secret.json"]:
        with pytest.raises(ValueError, match="eligible"):
            sanitize_file(tmp_path, path, tmp_path / "artifacts/publication-originals")


def test_sanitizer_rejects_symlink_and_preserves_facts(tmp_path):
    import pytest

    from scripts.sanitize_public_evidence import sanitize_file, sanitized_bytes

    outside = tmp_path / "private.json"
    outside.write_text("{}")
    linked = tmp_path / "evidence/m0/link.json"
    linked.parent.mkdir(parents=True)
    linked.symlink_to(outside)
    with pytest.raises(ValueError, match="symlinks"):
        sanitize_file(
            tmp_path, "evidence/m0/link.json", tmp_path / "artifacts/publication-originals"
        )
    original = b'{"value": "123456.78", "unit": "CNY", "revision": "fixed"}\n'
    assert sanitized_bytes("evidence/m0/facts.json", original) == (original, [])


def test_docling_actual_cards_are_distinct_from_complete_weight_manifest(tmp_path):
    from scripts.audit_publication import docling_asset_inventory

    metadata = tmp_path / "artifacts/m0/runtime"
    metadata.mkdir(parents=True)
    card = tmp_path / "models/docling-native/docling-project--docling-layout-heron/README.md"
    card.parent.mkdir(parents=True)
    card.write_text("---\nlicense: apache-2.0\n---\n")
    (metadata / "layout-repository.json").write_text(
        json.dumps(
            {
                "id": "docling-project/docling-layout-heron",
                "sha": "fixed-layout",
                "tags": ["license:apache-2.0"],
                "siblings": [{"rfilename": "README.md"}],
            }
        )
    )
    result = docling_asset_inventory(tmp_path)
    assert result["assets"][0]["downloaded_card_license"] == "apache-2.0"
    assert result["assets"][0]["revision"] == "fixed-layout"
    assert result["assets"][1]["status"] == "repository_metadata_unavailable"
    assert not result["download_manifest_present"] and not result["legal_clearance"]


def test_dependency_triage_preserves_unknown_and_binary_restrictions():
    from scripts.audit_publication import compatibility_summary

    rows = [
        {"name": "nvidia-example", "version": "1", "license_expression": "LicenseRef-NVIDIA"},
        {"name": "pymupdf", "version": "1", "license_expression": "AGPL-3.0-only"},
        {"name": "unknown-example", "version": "1"},
        {"name": "permissive-example", "version": "1", "license_expression": "MIT"},
    ]
    result = compatibility_summary(rows)
    assert result["counts"] == {
        "nvidia_separate_terms": 1,
        "copyleft_or_mixed_notice_review": 1,
        "missing_declaration_review": 1,
        "declared_permissive_notice_required": 1,
    }
    assert not result["binary_redistribution_cleared"]


def test_review_exports_and_evidence_page_images_are_not_silently_public():
    assert inspect_file(
        "evaluation/reviewed.jsonl", b'{"exact_text": "synthetic report quote"}\n'
    ) == ["possible_report_derived_payload"]
    assert inspect_file("evidence/m0/report-page.png", b"\x89PNG\r\n\x1a\n") == [
        "evidence_image_requires_source_rights_review"
    ]


def test_json_escaped_license_newlines_are_not_machine_paths():
    text = json.dumps({"license_declared": "License:\nRedistribution allowed."}).encode()
    assert "local_absolute_path" not in inspect_file("evidence/licenses.json", text)
    private = json.dumps({"path": r"E:\Ollama\models"}).encode()
    assert "local_absolute_path" in inspect_file("evidence/model.json", private)
