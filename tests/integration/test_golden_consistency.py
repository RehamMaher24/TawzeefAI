"""Checks that the golden dataset files agree with each other."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # make `evals` importable

from evals.common import GOLDEN, load_json, load_jobs

TRUTH = load_json("expected_parse.json")
MATCH = load_json("expected_match.json")


def test_job_ids_are_unique():
    load_jobs()  # raises ValueError on a duplicate id


@pytest.mark.parametrize("cv", sorted(TRUTH))
def test_every_ground_truth_cv_file_exists(cv):
    assert (GOLDEN / "cvs" / cv).exists()


def test_expected_matches_refer_to_known_cvs_and_jobs():
    jobs = load_jobs()
    for item in MATCH:
        assert item["cv"] in TRUTH, f"{item['cv']} has no ground-truth parse"
        assert item["job_id"] in jobs, f"unknown job {item['job_id']}"
        assert item["tier"] in {"strong", "possible", "weak"}


def test_ground_truth_has_required_fields():
    for cv, t in TRUTH.items():
        for field in ("full_name", "email", "phone", "skills", "experience", "education"):
            assert field in t, f"{cv} is missing {field}"
