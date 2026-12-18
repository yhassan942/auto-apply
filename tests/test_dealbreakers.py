"""Dealbreakers read from what a posting states, and a posting that says nothing is kept."""

from __future__ import annotations

import pytest

from aihawk.dealbreakers import Rules, dealbreaker, top_pay


@pytest.mark.parametrize(("text", "pay"), [
    ("The salary range is $85,000 - $105,000 per year.", 105_000),
    ("Pay: $95k–$120k", 120_000),
    ("$40/hr to $45/hr", 45 * 2080),
    ("Compensation: $32.50 per hour", 32.5 * 2080),
    ("Base pay $70,000 to $90,000 annually, plus a $5,000 signing bonus", 90_000),
    ("We raised $40M from investors.", None),
    ("A $50 gift card for referrals.", None),
    ("Competitive salary and benefits.", None),
])
def test_the_top_pay_a_posting_states(text: str, pay: float | None) -> None:
    assert top_pay(text) == pay


def test_minimum_pay() -> None:
    rules = Rules(min_salary=80_000)
    assert dealbreaker("Engineer", "Salary: $60,000 - $70,000", rules) == "it pays up to $70,000 a year, under your $80,000"
    assert dealbreaker("Engineer", "Salary: $70,000 - $90,000", rules) == ""
    assert dealbreaker("Engineer", "Competitive pay.", rules) == ""


@pytest.mark.parametrize("text", [
    "We are unable to sponsor visas for this role.",
    "This position does not offer visa sponsorship.",
    "Candidates must be authorized to work in the US without sponsorship.",
    "Sponsorship is not available.",
    "US citizens only.",
    "Applicants must be a U.S. citizen.",
])
def test_no_sponsorship_rules_out_only_those_who_need_it(text: str) -> None:
    assert dealbreaker("Engineer", text, Rules(needs_sponsorship=True)) == "it does not sponsor visas"
    assert dealbreaker("Engineer", text, Rules(needs_sponsorship=False)) == ""


def test_sponsorship_offered_is_kept() -> None:
    assert dealbreaker("Engineer", "Visa sponsorship is available for the right candidate.", Rules(needs_sponsorship=True)) == ""


def test_a_required_clearance_and_a_preferred_one() -> None:
    rules = Rules(avoid_clearance=True)
    assert dealbreaker("Engineer", "Active TS/SCI clearance required.", rules) == "it requires a security clearance"
    assert dealbreaker("Engineer", "Must be able to obtain a Secret clearance.", rules) == "it requires a security clearance"
    assert dealbreaker("Engineer", "A security clearance is a plus.", rules) == ""
    assert dealbreaker("Engineer", "Active TS/SCI clearance required.", Rules()) == ""


def test_job_types_by_title_or_description() -> None:
    rules = Rules(exclude_job_types=("internship", "contract"))
    assert dealbreaker("Software Engineer Intern", "", rules) == "it is an internship"
    assert dealbreaker("Software Engineer", "This is a 6-month contract role.", rules) == "it is a contract job"
    assert dealbreaker("Java Developer (C2C)", "", rules) == "it is a contract job"
    assert dealbreaker("Internal Tools Engineer", "We build internal tools.", rules) == ""
    assert dealbreaker("Software Engineer, Part-Time", "", rules) == ""
    assert dealbreaker("Software Engineer, Part-Time", "", Rules(exclude_job_types=("part_time",))) == "it is part-time"


def test_no_rules_rule_nothing_out() -> None:
    assert not Rules().any()
    assert dealbreaker("Contract Intern", "Unable to sponsor. TS/SCI required. $10/hr.", Rules()) == ""


def test_amounts_in_millions_are_not_pay() -> None:
    assert top_pay("Backed by $120M in funding; salary $90,000 - $110,000.") == 110_000
    assert top_pay("A $2.5 billion company.") is None
