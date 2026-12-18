"""The web app's Settings and Questions pages: what each field is, what it holds now, and saving what the person changed.

The settings are the terminal's Settings rows (tui.setting_rows) less the resume, the key and the mail, which onboarding sets;
each is saved the way the terminal saves it (Session.change_setting). The questions are the common form questions
(questions.py), the work-rights question, the questions forms stopped on, and every other answer the person keeps.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aihawk.config import MAX_BROWSERS, PROFILE_CHARS, ConfigError
from aihawk.dealbreakers import JOB_TYPES, TYPE_WORDS
from aihawk.level import LEVELS
from aihawk.questions import QUESTIONS
from aihawk.store import COMMON_ASKED, OWN_ANSWERS

# The settings that change what is searched: the jobs not tried yet are dropped when one changes, as in the terminal.
SEARCH_SETTINGS = {"places", "exclude", "max_age_days", "remote"}
# The answers that are AIHawk's own, not the person's to read or change here (tui.OWN_ANSWERS and the work-rights pair, which
# have fields of their own).
NEEDS_SPONSORSHIP, WORK_AUTHORIZATION = "needs_sponsorship", "work_authorization"
HIDDEN_ANSWERS = OWN_ANSWERS | {COMMON_ASKED, NEEDS_SPONSORSHIP, WORK_AUTHORIZATION}


@dataclass(frozen=True)
class Field:
    """One setting on the page: its name in the settings file, its label, a hint, and its kind: text, number, switch or choice."""

    name: str
    label: str
    hint: str
    kind: str = "text"
    choices: tuple[tuple[str, str], ...] = ()
    low: int = 0
    high: int = 0


SECTIONS: tuple[tuple[str, tuple[Field, ...]], ...] = (
    ("Your profile", (
        Field("goals", "What your resume points to", "Read from your resume; correct it if it is off. Every job is scored against this and the two below.", "textarea"),
        Field("wants", "What you want next", "In your own words: titles, industries, kinds of work. Like: backend roles at health-tech or fintech companies.", "textarea"),
        Field("avoid", "What you'd rather avoid", "Like: QA-only roles, sales engineering, crypto. A job that is mostly this scores low.", "textarea"),
    )),
    ("What to search", (
        Field("places", "Where", "Cities, states (NJ or New Jersey) or countries, separated by commas."),
        Field("exclude", "Leave out", "Words in job titles to skip, separated by commas."),
        Field("remote", "Remote jobs", "", "choice", (("on", "Remote jobs too"), ("only", "Only remote jobs"), ("off", "No remote jobs"))),
        Field("max_age_days", "Posted within (days)", "Only jobs posted this many days ago or less.", "number", low=1, high=365),
        Field("verified_only", "Verified jobs only", "Only jobs whose site confirmed they are open.", "switch"),
    )),
    ("Your level", (
        Field("level", "Level", "Jobs above it are set aside before they are scored.", "choice",
              tuple((name, name.capitalize() if name != "any" else "Any level") for name in LEVELS)),
        Field("experience_years", "Years of experience", "Leave empty to skip the years check.", "number", low=0, high=60),
        Field("years_allowance", "Years allowance", "How many more years than yours a job may ask for.", "number", low=0, high=20),
    )),
    ("Dealbreakers", (
        Field("min_salary", "Minimum yearly pay", "In dollars, like 70000. A job whose stated pay tops out below it is left out; one that states no pay is kept. Empty: off.", "number", low=0, high=10_000_000),
        Field("exclude_job_types", "Leave out job types", "Read from the title and the description.", "multi",
              tuple((name, TYPE_WORDS[name].removeprefix("an ").removeprefix("a ").capitalize()) for name in JOB_TYPES)),
        Field("avoid_clearance", "No security clearance jobs", "Leave out jobs that require a security clearance.", "switch"),
    )),
    ("Applying", (
        Field("tailor_every_application", "Tailor every resume", "Each application goes with a resume tailored to its job.", "switch"),
        Field("accept_site_terms", "Accept site terms", "AIHawk accepts a site's applicant terms for you (Oracle).", "switch"),
        Field("max_browsers", "Windows at once", f"Browser windows filling forms at once, 1 to {MAX_BROWSERS} (fewer when memory is low).", "number", low=1, high=MAX_BROWSERS),
        Field("max_per_site", "Windows on one site", f"Windows on one site's forms at once (Workday, Ashby…), 1 to {MAX_BROWSERS}.", "number", low=1, high=MAX_BROWSERS),
        Field("headless", "Hide browser windows", "Applications run with no window to watch.", "switch"),
        Field("auto_approve", "Auto-approve forms", "In the terminal, filled forms are sent without review. The web page never stops for review.", "switch"),
    )),
)
FIELDS = {field.name: field for _, fields in SECTIONS for field in fields}


def current(config: Any) -> dict[str, str]:
    """Each setting as the page shows it now."""
    filters = config.filters
    return {
        "goals": config.goals, "wants": config.wants, "avoid": config.avoid,
        "places": ", ".join(filters.locations), "exclude": ", ".join(filters.exclude), "remote": filters.remote,
        "max_age_days": str(config.max_age_days), "verified_only": _on(config.verified_only),
        "level": config.level, "experience_years": "" if config.experience_years is None else str(config.experience_years),
        "years_allowance": str(config.years_allowance),
        "min_salary": str(config.min_salary or ""), "exclude_job_types": ",".join(config.exclude_job_types),
        "avoid_clearance": _on(config.avoid_clearance),
        "tailor_every_application": _on(config.tailor_every_application), "accept_site_terms": _on(config.accept_site_terms),
        "max_browsers": str(config.max_browsers), "max_per_site": str(config.max_per_site),
        "headless": _on(config.headless), "auto_approve": _on(config.auto_approve),
    }


def _on(value: bool) -> str:
    return "on" if value else "off"


def problem(field: Field, value: str) -> str:
    """What is wrong with what was typed for `field`, or nothing."""
    if field.kind == "number" and value and (not value.isdigit() or not field.low <= int(value) <= field.high):
        return f"{field.label}: type a whole number from {field.low} to {field.high}."
    if field.kind == "textarea" and len(value) > PROFILE_CHARS:
        return f"{field.label}: keep it under {PROFILE_CHARS} characters."
    if field.kind == "multi" and any(part not in {name for name, _ in field.choices} for part in filter(None, value.split(","))):
        return f"{field.label}: choose among the choices."
    if field.kind == "choice" and value not in {name for name, _ in field.choices}:
        return f"{field.label}: choose one of the choices."
    return ""


def form_values(form: Any) -> dict[str, str]:
    """A posted form as one text a name: a field with several boxes ticked (a "multi") gives them joined with commas."""
    return {key: ",".join(str(value) for value in form.getlist(key)) for key in form}


def save_settings(session: Any, form: dict[str, str], only: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
    """The settings that changed, saved one by one: the labels of those saved, and what was wrong with those not saved. When
    a search setting changed, the jobs not tried yet are dropped, as the terminal does, so the next search is the new one's.
    With `only`, the form holds those settings alone, and the others are left as they are."""
    before = current(session.config)
    saved, problems, searched = [], [], False
    for name, field in FIELDS.items():
        if only and name not in only:
            continue
        # A text, number or choice the form does not hold is left as it is: only a box left unticked means off.
        if field.kind not in ("switch", "multi") and name not in form:
            continue
        value = (form.get(name) or "").strip() if field.kind != "switch" else ("on" if form.get(name) else "off")
        if name == "min_salary" and value == "0":
            value = ""
        if value == before[name]:
            continue
        if wrong := problem(field, value):
            problems.append(wrong)
            continue
        try:
            session.change_setting(name, value)
        except ConfigError as error:
            problems.append(f"{field.label}: {error}")
            continue
        saved.append(field.label)
        searched = searched or name in SEARCH_SETTINGS
    if searched:
        session.store.forget_untried()
    return saved, problems


# The questions.


def question_rows(answers: dict[str, str]) -> list[dict[str, Any]]:
    """The common form questions with what each holds now."""
    return [
        {"name": question.name, "asked": question.asked, "hint": question.hint, "choices": list(question.choices), "now": answers.get(question.name, "")}
        for question in QUESTIONS
    ]


def other_answers(answers: dict[str, str]) -> list[tuple[str, str]]:
    """The person's other answers: what forms taught AIHawk, and those they added, less the common questions' and AIHawk's own."""
    common = {question.name for question in QUESTIONS}
    return sorted((name, value) for name, value in answers.items() if name not in common and name not in HIDDEN_ANSWERS and not name.startswith("_"))


def save_answers(store: Any, form: dict[str, str], asked: list[str]) -> int:
    """Every answer on the Questions page that changed, saved; how many. An emptied answer is cleared. The common questions
    count as asked from here on, so the terminal does not ask them again."""
    answers = store.answers()
    changed = 0

    def keep(name: str, value: str) -> None:
        nonlocal changed
        value = value.strip()
        if value != answers.get(name, "").strip():
            store.set_answer(name, value)
            changed += 1

    for question in QUESTIONS:
        if f"q:{question.name}" in form:
            keep(question.name, form[f"q:{question.name}"])
    for name, _ in other_answers(answers):
        if f"a:{name}" in form:
            keep(name, form[f"a:{name}"])
    for number, question in enumerate(asked):
        if form.get(f"ask:{number}", "").strip():
            keep(question, form[f"ask:{number}"])
    if (name := form.get("new_name", "").strip()) and form.get("new_value", "").strip():
        keep(name.lower().replace(" ", "_"), form["new_value"])
    sponsorship = form.get("sponsorship", "")
    if sponsorship in ("no", "yes"):
        keep(NEEDS_SPONSORSHIP, sponsorship)
        where = form.get("work_country", "").strip()
        if where:
            words = "without visa sponsorship" if sponsorship == "no" else "with visa sponsorship"
            keep(WORK_AUTHORIZATION, f"Authorized to work in {where} {words}")
    if not answers.get(COMMON_ASKED):
        store.set_answer(COMMON_ASKED, "yes", source="aihawk")
    return changed


def work_country(answers: dict[str, str]) -> str:
    """The country the work-rights answer names, for its field."""
    text = answers.get(WORK_AUTHORIZATION, "")
    prefix = "Authorized to work in "
    if text.startswith(prefix):
        return text[len(prefix):].replace(" without visa sponsorship", "").replace(" with visa sponsorship", "")
    return ""
