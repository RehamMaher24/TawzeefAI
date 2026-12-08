from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.import_corpus import _job_rows


def test_curated_job_checksum_accepts_crlf_descriptions(tmp_path):
    description = "First line\nSecond line"
    digest = hashlib.sha256(description.encode()).hexdigest()
    path = tmp_path / "curated_jobs.csv"
    path.write_bytes(
        (
            "source_row_id,job_title,job_description,description_sha256\r\n"
            f'1,Demo,"First line\r\nSecond line",{digest}\r\n'
        ).encode()
    )

    rows = _job_rows(path)

    assert rows[0]["job_description"] == description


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
