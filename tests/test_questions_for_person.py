"""Questions a form stopped on: named by finish_form, kept with the job, answered once by the person, and the job sent again."""

from __future__ import annotations

from pathlib import Path

from aihawk.apply import MOST_MISSING, Outcome, Report, _not_ready, _questions
from aihawk.database import Job
from aihawk.store import Store


def store_with(tmp_path: Path, *ids: str) -> Store:
    store = Store(tmp_path / "jobs.db")
    for job_id in ids:
        store.add(Job(job_id, f"Firm {job_id}", "Engineer", "Rome", f"https://{job_id}.example/", "", "", 0.5))
    return store


def test_finish_form_s_questions_are_kept_plain_once_and_only_for_missing_info() -> None:
    assert _questions(["  Can you work on-site?\n (Yes / No) ", "Can you work on-site? (Yes / No)", 3, ""]) == ("Can you work on-site? (Yes / No)",)
    assert len(_questions([f"Q{n}" for n in range(40)])) == MOST_MISSING
    assert _questions("not a list") == ()
    missing = _not_ready(Report("blocked", "two left", blocked_by="missing_info", missing=("A?", "B?")))
    assert missing.missing == ("A?", "B?")
    assert _not_ready(Report("blocked", "captcha", blocked_by="captcha", missing=("A?",))).missing == ()


def test_a_question_waits_for_every_job_asking_it_until_answered_then_those_jobs_go_again(tmp_path: Path) -> None:
    store = store_with(tmp_path, "a", "b", "c")
    for job_id, questions in (("a", ("Can you work on-site?",)), ("b", ("Can you work on-site?", "Clearance?")), ("c", ())):
        store.set_status(job_id, "blocked", "stopped", "missing_info")
        store.set_missing(job_id, questions)
    waiting = store.questions_for_person()
    assert list(waiting) == ["Can you work on-site?", "Clearance?"]
    assert [item.job.id for item in waiting["Can you work on-site?"]] == ["a", "b"]
    assert store.ready_to_retry() == []
    store.set_answer("Can you work on-site?", "Yes")
    assert list(store.questions_for_person()) == ["Clearance?"]
    assert [item.job.id for item in store.ready_to_retry()] == ["a"]
    assert "Can you work on-site?: Yes" in store.answers_text()
    # Sent at last: no longer waiting on anything.
    store.set_status("a", "submitted")
    store.set_missing("a", ())
    assert store.ready_to_retry() == []


def test_the_outcome_carries_its_questions() -> None:
    assert Outcome("blocked", "x", reason="missing_info", missing=("A?",)).missing == ("A?",)
