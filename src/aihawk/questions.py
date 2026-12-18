"""The questions application forms ask most that a CV does not answer, asked of the person once and kept with their answers.

With strict_answers a form never guesses: a required field the CV and the answers do not settle stops it unsent. These are the
ones that stop most forms (Greenhouse, Lever, Ashby and Workday ask most of them), so they are asked up front. Each answer is
kept under its name and reaches the form's model as "name: value", like every other answer. Any question can be skipped, and
changed later in Settings.
"""

from __future__ import annotations

from dataclasses import dataclass

PREFER_NOT = "Prefer not to say"


@dataclass(frozen=True)
class Question:
    """One question: the name its answer is kept under, how it is asked, a hint or an example, and the choices when it has
    them (a typed answer when none)."""

    name: str
    asked: str
    hint: str = ""
    choices: tuple[str, ...] = ()


QUESTIONS: tuple[Question, ...] = (
    Question("salary_expectation", "What salary do you expect, a year?", "A number or a range, e.g. 75000 or 70000-85000 USD"),
    Question("earliest_start_date", "When could you start?", "e.g. Immediately, 2 weeks after an offer, or June 2027"),
    Question("notice_period", "How much notice must you give your current employer?", "e.g. None, or 2 weeks"),
    Question("willing_to_relocate", "Would you relocate for a job?", choices=("Yes", "No", "Yes, within my state", "Depends on the role")),
    Question("work_arrangement", "Which ways of working do you accept?", choices=("Remote, hybrid or on-site", "Remote or hybrid", "Remote only", "On-site or hybrid")),
    Question("willing_to_travel", "Are you willing to travel for work?", choices=("Yes", "No", "Occasionally")),
    Question("highest_degree", "Your highest degree, with its field", "e.g. Bachelor of Science in Computer Science"),
    Question("school", "The school it is from", "e.g. Rutgers University"),
    Question("graduation_date", "When did you, or will you, graduate?", "e.g. May 2026"),
    Question("gpa", "Your GPA, if you want forms to give it", "e.g. 3.6 (leave empty to never give it)"),
    Question("years_of_experience", "Years of professional experience, as forms should say it", "e.g. 0, or Less than 1"),
    Question("over_18", "Are you 18 or older?", choices=("Yes", "No")),
    Question("background_check", "Will you agree to a background check if offered a job?", choices=("Yes", "No")),
    Question("drug_test", "Will you agree to a drug test if offered a job?", choices=("Yes", "No")),
    Question("how_heard", "How did you hear about jobs, when a form asks?", "e.g. Company careers site, or LinkedIn"),
    Question("gender", "Gender, for voluntary equal-opportunity questions", choices=(PREFER_NOT, "Male", "Female", "Non-binary")),
    Question("race_ethnicity", "Race or ethnicity, for voluntary equal-opportunity questions", "e.g. Prefer not to say, or Asian, Hispanic or Latino..."),
    Question("veteran_status", "Veteran status, for voluntary equal-opportunity questions", choices=(PREFER_NOT, "I am not a protected veteran", "I am a protected veteran")),
    Question("disability_status", "Disability status, for voluntary equal-opportunity questions", choices=(PREFER_NOT, "No, I do not have a disability", "Yes, I have a disability")),
)

NAMES = frozenset(question.name for question in QUESTIONS)


def unanswered(answers: dict[str, str]) -> list[Question]:
    """The questions with no answer kept yet, in the order they are asked."""
    return [question for question in QUESTIONS if not answers.get(question.name, "").strip()]
