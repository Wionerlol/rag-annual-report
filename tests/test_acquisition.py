"""Synthetic transport failures; these tests are not real corpus validation."""

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "acquire_reports", Path(__file__).parents[1] / "scripts/acquire_reports.py"
)
acquisition = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acquisition)
PDF = b"%PDF-1.7\nSYNTHETIC transport fixture, not a financial report\n%%EOF\n"


class AcquisitionTests(unittest.TestCase):
    def test_rejects_html_truncation_and_content_length_mismatch(self):
        for content, length in [(b"<html>blocked</html>", None), (PDF[:-7], None), (PDF, "1")]:
            with self.subTest(content=content, length=length), self.assertRaises(ValueError):
                acquisition.validate_download(content, length)

    def test_accepts_matching_transport(self):
        acquisition.validate_download(PDF, str(len(PDF)))

    def test_preserves_corrupt_existing_version_instead_of_overwriting(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "raw").mkdir()
            sha = hashlib.sha256(PDF).hexdigest()
            target = root / "raw" / f"002594.SZ-2023-{sha}.pdf"
            target.write_bytes(b"corrupt existing artifact")

            def fake_curl(args, **kwargs):
                Path(args[args.index("--output") + 1]).write_bytes(PDF)
                Path(args[args.index("--dump-header") + 1]).write_text(
                    f"HTTP/1.1 200 OK\nContent-Length: {len(PDF)}\nContent-Type: application/pdf\n\n"
                )
                return SimpleNamespace(returncode=0, stderr="")

            with (
                patch.object(acquisition.subprocess, "run", side_effect=fake_curl),
                self.assertRaisesRegex(ValueError, "corrupted"),
            ):
                acquisition.acquire(root, acquisition.SOURCES[0], 1)
            self.assertEqual(target.read_bytes(), b"corrupt existing artifact")
            self.assertFalse((root / "registry.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
