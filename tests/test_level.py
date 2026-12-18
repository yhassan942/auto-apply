"""Whether a job is above the person: the level its title names and the years its description asks for."""

from __future__ import annotations

import pytest

from aihawk.level import above_level, title_rank, years_asked


@pytest.mark.parametrize(
    ("title", "rank"),
    [
        ("Senior Python Software Engineer", 3),
        ("Sr. Java Developer-AWS", 3),
        ("Lead Software Engineer - AI/Java/ Python", 3),
        ("Principal Full Stack Software Engineer", 3),
        ("Staff Engineer, Backend", 3),
        ("Software Engineer III - Fullstack, Java", 2),
        ("Software Engineer III - Java, Python, and React.js", 2),
        ("Software Engineer II - Full Stack Developer Java & UI", 1),
        ("Full Stack Engineer 4 (Java, Python, AWS)", 3),
        ("SDE-2, Payments", 1),
        ("Full Stack Developer (Python), Vice President", 3),
        ("Experienced Software Engineer Java / Python (Full Stack)", 2),
        ("Mid-Level Backend Developer", 2),
        ("Software Engineer I", 0),
        ("Junior Java Software Engineer", 0),
        ("Associate Software Engineer- Java", 0),
        ("Java Software Engineer (Junior Level)", 0),
        ("Software Engineer, Full-Stack", None),
        ("Python Developer / API Engineer (Hybrid)", None),
        ("Software Engineer - Java / Python", None),
    ],
)
def test_a_title_names_its_level(title: str, rank: int | None) -> None:
    assert title_rank(title) == rank


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("Requirements: 3+ years of experience with Java.", 3),
        ("5-7 years' professional experience in software development", 5),
        ("Experience: minimum 4 yrs building APIs", 4),
        ("2 years of experience required; 5 years of experience preferred", 2),
        ("We were founded 20 years ago and have grown fast.", None),
        ("0-1 years of experience welcome", None),
        ("A strong grasp of Python. No experience level stated.", None),
        ("", None),
    ],
)
def test_a_description_names_the_fewest_years_it_asks_for(text: str, years: int | None) -> None:
    assert years_asked(text) == years


def test_an_entry_level_person_with_no_experience() -> None:
    assert above_level("Senior Software Engineer", "", "entry", 0) == "the title is above your level"
    assert above_level("Software Engineer II", "", "entry", 0) == "the title is above your level"
    assert above_level("Software Engineer", "3+ years of experience", "entry", 0) == "it asks for 3+ years of experience"
    assert above_level("Software Engineer", "2 years of experience", "entry", 0) == ""
    assert above_level("Junior Developer", "", "entry", 0) == ""
    assert above_level("Software Engineer", "", "entry", 0) == ""


def test_an_early_career_person_keeps_ii_and_leaves_iii() -> None:
    assert above_level("Software Engineer II", "", "early", 2) == ""
    assert above_level("Software Engineer III", "", "early", 2) == "the title is above your level"


def test_nothing_is_left_out_while_the_level_and_years_are_unset() -> None:
    assert above_level("Principal Engineer", "15+ years of experience", "any", None) == ""


def test_the_allowance_can_be_narrowed() -> None:
    assert above_level("Software Engineer", "1 year of experience", "entry", 0, 1) == ""
    assert above_level("Software Engineer", "2 years of experience", "entry", 0, 1) == "it asks for 2+ years of experience"
