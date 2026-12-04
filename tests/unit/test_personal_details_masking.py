"""mask_pii must drop personal-details lines so they cannot influence matching."""

import pytest

from app.tools.text_cleaning import mask_pii, remove_personal_details

CV = """Sara Hassan
sara.hassan@example.com | +20 100 123 4567

SKILLS
Python, SQL

PERSONAL INFORMATION
Gender: Female
Nationality: Syrian
Date of birth: 14 March 1972
Marital status: Married with 3 children
"""


def test_personal_lines_and_heading_are_removed():
    out = mask_pii(CV, "Sara Hassan")
    for word in ("Female", "Syrian", "1972", "Married", "PERSONAL INFORMATION", "Gender", "Nationality"):
        assert word not in out
    assert "Python, SQL" in out and "[EMAIL]" in out and "[PHONE]" in out and "[NAME]" in out


@pytest.mark.parametrize("line", [
    "Gender: Male", "gender - Female", "Sex: F", "Nationality | Egyptian", "Citizenship: Canadian",
    "Date of Birth: 01/02/1999", "DOB: 1999", "Birth date: 3 May 1990", "Age: 29",
    "Marital Status: Single", "Religion: Christian", "Military status: Completed",
    "- Place of birth: Alexandria", "National ID: 29801010101011",
])
def test_each_label_style_is_removed(line):
    out = remove_personal_details(f"Before\n{line}\nAfter")
    assert line.strip(" -") not in out
    assert "Before" in out and "After" in out


@pytest.mark.parametrize("line", [
    "- Gender equality research with Python",
    "Age verification service built in Django",
    "Led a team of 5; age-appropriate content filters",
    "Sexual health app UI in React",
    "Nationality-based routing rules for a payments API",
    "Religious studies dataset cleaning",
])
def test_ordinary_cv_lines_are_kept(line):
    assert line in remove_personal_details(f"Intro\n{line}\nEnd")


def test_text_without_personal_details_is_unchanged():
    text = "Jane Roe\nSKILLS\nPython\nEXPERIENCE\nEngineer - Acme\nJan 2020 - Dec 2022\n"
    assert remove_personal_details(text) == text


def test_blank_runs_left_behind_are_collapsed():
    out = remove_personal_details("A\n\nGender: F\n\nB")
    assert "\n\n\n" not in out
