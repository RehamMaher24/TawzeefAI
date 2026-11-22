from __future__ import annotations

import hashlib
import json
from pathlib import Path


def test_manifest_checksums_match_checked_in_files():
    root = Path(__file__).resolve().parents[1]
    payload = json.loads((root / "data/checksums.json").read_text())
    for filename, expected in payload["files"].items():
        assert hashlib.sha256((root / filename).read_bytes()).hexdigest() == expected
    manifest = json.loads((root / "data/corpus-manifest.json").read_text())
    assert manifest["approval_required"] is True
    assert any(item["source_id"] == "rana-synthetic" for item in manifest["excluded_sources"])
