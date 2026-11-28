from __future__ import annotations

import hashlib
import json
from pathlib import Path


def test_manifest_checksums_match_checked_in_files():
    root = Path(__file__).resolve().parents[1]
    data_dir = root / "DATA"
    if not data_dir.is_dir():
        data_dir = root / "data"
    payload = json.loads((data_dir / "checksums.json").read_text())
    for filename, expected in payload["files"].items():
        relative = filename
        if relative.startswith("data/"):
            relative = "DATA/" + relative[len("data/"):]
        elif not relative.upper().startswith("DATA/"):
            relative = "DATA/" + relative
        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == expected
    manifest = json.loads((data_dir / "corpus-manifest.json").read_text())
    assert manifest["approval_required"] is True
    assert any(item["source_id"] == "rana-synthetic" for item in manifest["excluded_sources"])
