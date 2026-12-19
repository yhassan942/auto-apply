"""Form fields answered with no model call: the standard ones by rule, the rest from answers kept from earlier forms."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from aihawk.known import Known, Learned, answers_from, name_from_cv
from aihawk.store import Store

CV = "# Ada Rossi\nada@example.org, +1 201 555 0142, Jersey City, NJ. linkedin.com/in/ada-rossi\nPython at Acme, 2019 - 2023."
ANSWERS = "needs_sponsorship: no\nwork_authorization: Authorized to work in United States without visa sponsorship\nlocation: Jersey City, NJ"


def field(label: str, kind: str = "text", options: list[str] | None = None, required: bool = True) -> dict[str, Any]:
    return {"key": "f1", "label": label, "kind": kind, "options": options or [], "required": required}


def known(answers: str = ANSWERS, memory: Any = None, company: str = "Faropoint") -> Known:
    return Known(answers_from(answers), CV, company, "Software Engineer", "job-1", memory)


def test_contact_fields_come_from_the_answers_and_the_cv() -> None:
    k = known()
    assert k.standard(field("First Name")) == "Ada" and k.standard(field("Last Name")) == "Rossi"
    assert k.standard(field("Full name")) == "Ada Rossi" and k.standard(field("Name")) == "Ada Rossi"
    assert k.standard(field("Email")) == "ada@example.org"
    assert k.standard(field("Phone")) == "+1 201 555 0142"
    assert k.standard(field("LinkedIn Profile")) == "linkedin.com/in/ada-rossi"
    assert k.standard(field("Current location")) == "Jersey City, NJ"
    assert k.standard(field("Resume/CV", "file")) == "resume"
    # Not the person's own: a company's, a school's, a reference's name, or a phone's type.
    for label in ("Company name", "School name", "Reference name", "Phone type", "Cover letter"):
        assert k.standard(field(label)) is None, label


def test_the_persons_answer_wins_over_the_cv() -> None:
    k = known(ANSWERS + "\nemail: work@example.org\nfirst_name: Adaline")
    assert k.standard(field("Email address")) == "work@example.org" and k.standard(field("First name")) == "Adaline"


def test_work_rights_are_answered_from_the_answers_and_never_when_a_condition_is_assumed() -> None:
    k = known()
    yes_no = ["Yes", "No"]
    assert k.standard(field("Are you legally authorized to work in the United States?", "radio", yes_no)) == "Yes"
    assert k.standard(field("Will you now or in the future require visa sponsorship?", "select", yes_no)) == "No"
    assert k.standard(field("Do you require sponsorship?", "radio", ["Yes, I will", "No, I will not"])) == "No, I will not"
    # A question that rests on a condition, a place the answers do not name, or a person who has not said: the model's.
    assert k.standard(field("Given that we sponsor your visa, could you relocate?", "radio", yes_no)) is None
    assert k.standard(field("Are you authorized to work in Canada?", "radio", yes_no)) is None
    assert known("location: Milan").standard(field("Will you require visa sponsorship?", "radio", yes_no)) is None


def test_self_identification_declines_unless_the_person_answered_and_consent_is_ticked_when_required() -> None:
    k = known()
    assert k.standard(field("Gender", "choice", ["Male", "Female", "Decline To Self Identify"], False)) == "Decline To Self Identify"
    assert k.standard(field("Veteran status", "select", ["I am a veteran", "I am not a veteran", "I don't wish to answer"])) == "I don't wish to answer"
    assert known(ANSWERS + "\ngender: Female").standard(field("Gender", "select", ["Male", "Female", "Prefer not to say"])) == "Female"
    assert k.standard(field("I agree to the privacy notice", "checkbox")) == "yes"
    assert k.standard(field("I agree to receive marketing", "checkbox", required=False)) is None
    assert k.standard(field("How did you hear about us?", "select", ["Company website", "LinkedIn", "Referral"])) == "Company website"


def test_the_name_is_read_from_the_cv_only_when_its_first_line_is_one() -> None:
    assert name_from_cv("# Ada Rossi\nada@example.org") == "Ada Rossi"
    assert name_from_cv("Jean-Luc O'Neil\n") == "Jean-Luc O'Neil"
    assert name_from_cv("Senior Python Engineer with 5 years\nAda") == ""
    assert name_from_cv("ada@example.org") == ""


class Kept:
    def __init__(self, *items: Learned) -> None:
        self.items = list(items)

    def learned(self) -> list[Learned]:
        return self.items


def test_an_earlier_answer_is_reused_for_the_same_question_and_fitted_to_the_options() -> None:
    memory = Kept(
        Learned("How many years of Python experience do you have?", "5", "text", "Acme"),
        Learned("Are you comfortable working in the office 3 days a week?", "Yes", "radio", "Acme"),
        Learned("Which languages do you use?", "Python | SQL", "checkboxes", "Acme"),
    )
    k = known(memory=memory)
    assert k.recalled(field("How many years of Python experience do you have")) == "5"
    assert k.recalled(field("Are you comfortable working in the office 3 days per week?", "radio", ["Yes", "No"])) == "Yes"
    assert k.recalled(field("Which languages do you use?", "checkboxes", ["Python", "Go", "SQL"])) == "Python | SQL"
    # A different question, or options the answer does not fit, is the model's.
    assert k.recalled(field("How many years of Go experience do you have?")) is None
    assert k.recalled(field("Are you comfortable working in the office 3 days a week?", "radio", ["Agree", "Disagree"])) is None


def test_an_answer_written_for_one_company_is_a_draft_never_reused_as_it_was() -> None:
    memory = Kept(Learned("Why do you want to work at Acme?", "Acme builds billing systems, my field.", "textarea", "Acme", True))
    k = known(memory=memory)
    question = field("Why do you want to work at Faropoint?", "textarea")
    assert k.recalled(question) is None
    assert k.drafts(question) == ["Acme builds billing systems, my field."]
    assert k.keeps(question, "Faropoint's data team fits me.") == Learned("Why do you want to work at Faropoint?", "Faropoint's data team fits me.", "textarea", "Faropoint", True)
    # Never kept: a salary, a date, a question that assumes something.
    assert k.keeps(field("Desired salary"), "120000") is None
    assert k.keeps(field("Earliest start"), "2026-12-20") is None
    assert k.keeps(field("If we offered relocation, would you move?"), "Yes") is None


def test_the_store_keeps_a_forms_answers_only_once_it_was_sent(tmp_path: Path) -> None:
    store = Store(tmp_path / "jobs.db")
    first = Learned("How many years of Python experience do you have?", "5", "text", "Acme")
    store.learn("a", [first])
    assert store.learned() == []
    store.settle_learned("a", sent=False)
    store.learn("b", [first])
    assert store.settle_learned("b", sent=True) == 1 and store.learned() == [first]
    # The same question answered again replaces the earlier answer.
    newer = Learned("How many years of Python experience do you have?", "6", "text", "Kira")
    store.learn("c", [newer])
    store.settle_learned("c", sent=True)
    assert store.learned() == [newer]
    # A form the person corrected at review keeps nothing.
    store.learn("d", [Learned("Do you have a driving licence?", "Yes", "radio", "Kira")])
    store.forget_pending("d")
    store.settle_learned("d", sent=True)
    assert store.learned() == [newer]
    store.close()
    # Pending answers left by an app closed during an application are dropped when the store opens.
    store = Store(tmp_path / "jobs.db")
    store.learn("e", [Learned("Do you have a driving licence?", "Yes", "radio", "Kira")])
    store.close()
    store = Store(tmp_path / "jobs.db")
    store.settle_learned("e", sent=True)
    assert store.learned() == [newer]
    assert store.forget_learned() == 1 and store.learned() == []
    store.close()


COMMON = ANSWERS + (
    "\nsalary_expectation: 70000-85000 USD\nearliest_start_date: 2 weeks after an offer\nnotice_period: None\nwilling_to_relocate: Yes"
    "\nwilling_to_travel: Occasionally\nhighest_degree: Bachelor of Science in Computer Science\nschool: Rutgers University"
    "\ngraduation_date: May 2026\ngpa: 3.6\nyears_of_experience: Less than 1\nover_18: Yes\nbackground_check: Yes\ndrug_test: Yes"
)


def test_a_common_question_is_answered_however_the_form_words_it() -> None:
    k = known(COMMON)
    for label, expected in (
        ("What is your yearly compensation expectation?", "70000-85000 USD"),
        ("Desired salary", "70000-85000 USD"),
        ("Salary requirements (annual)", "70000-85000 USD"),
        ("What are your pay expectations for this role?", "70000-85000 USD"),
        ("When can you start?", "2 weeks after an offer"),
        ("Earliest start date", "2 weeks after an offer"),
        ("How soon could you join us?", "2 weeks after an offer"),
        ("What is your notice period?", "None"),
        ("Are you willing to relocate?", "Yes"),
        ("Are you open to travel up to 25%?", "Occasionally"),
        ("Highest level of education completed", "Bachelor of Science in Computer Science"),
        ("University attended", "Rutgers University"),
        ("School name", "Rutgers University"),
        ("Expected graduation date", "May 2026"),
        ("Cumulative GPA", "3.6"),
        ("How many years of professional experience do you have?", "Less than 1"),
        ("Are you at least 18 years of age?", "Yes"),
        ("Will you consent to a background check?", "Yes"),
        ("Are you willing to take a drug test?", "Yes"),
    ):
        assert k.standard(field(label)) == expected, label


def test_a_common_answer_is_fitted_to_the_options_or_left_to_the_model() -> None:
    k = known(COMMON)
    assert k.standard(field("Would you be willing to relocate?", "radio", ["Yes", "No"])) == "Yes"
    assert k.standard(field("Are you 18 or older?", "select", ["Yes, I am", "No, I am not"])) == "Yes, I am"
    # No option says the person's answer: the model chooses, with the answer beside it.
    assert k.standard(field("Expected salary range", "select", ["Under $50k", "$50k-$100k", "Over $100k"])) is None


def test_a_question_that_only_looks_like_a_common_one_is_not_answered_with_it() -> None:
    k = known(COMMON)
    for label in (
        "Current salary",
        "What is your hourly rate expectation?",
        "Do you have a bachelor's degree?",
        "Years of experience with Python",
        "How many years of experience do you have in React?",
        "High school name",
        "Do you require relocation assistance?",
        "I have read the applicant privacy notice",
        "Given that the role pays 60000, would you still apply?",
        "Minimum GPA required",
    ):
        assert k.standard(field(label)) is None, label
    # Nothing answered: the model is asked, as before.
    assert known().standard(field("What is your yearly compensation expectation?")) is None
