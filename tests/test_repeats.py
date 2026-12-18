"""Postings that repeat others: the same job listed again, and a company's past the limit."""

from __future__ import annotations

import pytest

from aihawk.database import Job
from aihawk.repeats import CAPPED, DUPLICATE, company_key, repeats, title_key
from aihawk.store import Stored


def posting(job_id: str, company: str, title: str) -> Stored:
    return Stored(Job(job_id, company, title, "Somewhere", "u", "a", ""), "new", None, None)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Sr Java Developer", "Sr. Java Developer"),
        ("Senior Python Software Engineer", "Senior Python Software Engineer (Partial Telework)"),
        ("Software Engineer - Remote", "Software Engineer"),
        ("Java Developer [Hybrid]", "java developer"),
        ("Full-Stack Developer", "Full Stack Developer"),
    ],
)
def test_titles_that_name_the_same_job_are_one(one: str, other: str) -> None:
    assert title_key(one) == title_key(other)


@pytest.mark.parametrize(("one", "other"), [("Java Developer", "Senior Java Developer"), ("Python Engineer", "Python Engineer II")])
def test_titles_of_another_level_stay_apart(one: str, other: str) -> None:
    assert title_key(one) != title_key(other)


def test_a_company_is_one_whatever_its_legal_form() -> None:
    assert company_key("Rapinno Tech Inc") == company_key("Rapinno Tech, Inc.") == company_key("RAPINNO TECH")
    assert company_key("Erias Ventures, LLC") == "erias ventures"


def test_the_same_title_from_one_company_is_kept_once_the_best_ranked_first() -> None:
    batch = [posting("a", "Rapinno Tech Inc", "Sr Java Developer"), posting("b", "Rapinno Tech", "Sr. Java Developer (Remote)")]
    assert repeats([], batch, 5) == {"b": DUPLICATE}


def test_a_title_already_listed_sets_the_new_one_aside() -> None:
    listed = [posting("old", "Leidos", "Python Developer")]
    assert repeats(listed, [posting("new", "Leidos", "Python Developer")], 5) == {"new": DUPLICATE}


def test_the_same_title_at_two_companies_is_two_jobs() -> None:
    assert repeats([], [posting("a", "Leidos", "Python Developer"), posting("b", "Citi", "Python Developer")], 5) == {}


def test_a_company_past_the_limit_is_capped_counting_what_is_listed() -> None:
    listed = [posting(f"l{n}", "Akina, Inc.", f"Role {n}") for n in range(3)]
    batch = [posting(f"b{n}", "Akina", f"Other {n}") for n in range(4)]
    assert repeats(listed, batch, 5) == {"b2": CAPPED, "b3": CAPPED}


def test_no_limit_when_it_is_zero() -> None:
    batch = [posting(f"b{n}", "Akina", f"Role {n}") for n in range(20)]
    assert repeats([], batch, 0) == {}


def test_a_repeat_does_not_count_toward_the_limit() -> None:
    batch = [posting("a", "Acme", "Engineer"), posting("b", "Acme", "Engineer"), posting("c", "Acme", "Designer")]
    assert repeats([], batch, 2) == {"b": DUPLICATE}


def test_a_posting_with_no_company_is_kept() -> None:
    assert repeats([], [posting("a", "", "Engineer"), posting("b", "", "Engineer")], 1) == {}
