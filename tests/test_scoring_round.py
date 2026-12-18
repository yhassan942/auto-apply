"""A scoring round: the next postings the search ranked best, each scored by how sure the decision model is that the job is in
line, and the ones it gave no answer for set aside."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from openai import BadRequestError

from aihawk import scoring as scoring_module
from aihawk import session as session_module
from aihawk.config import Config, Filters
from aihawk.database import Job
from aihawk.scoring import NOT_JUDGED, NotAnswering
from aihawk.session import WIDE, Session, _places
from aihawk.store import Fit, Store


@pytest.fixture(autouse=True)
def values(monkeypatch: pytest.MonkeyPatch) -> dict[str, float | None]:
    """How sure Jev is of each posting: half, unless a test says otherwise; None is no answer."""
    given: dict[str, float | None] = {}

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        values = [given.get(job.id, 0.5) for job in jobs]
        return [Fit(value, ("Python",), ("Go",)) if isinstance(value, float) else value for value in values]

    monkeypatch.setattr(session_module, "fits", scripted)
    return given


def session_with(tmp_path: Path, count: int) -> Session:
    """`count` postings, the title's fit rising with the number: p000 is the worst."""
    (tmp_path / "cv.md").write_text("# Ada Rossi\n", encoding="utf-8")
    session = Session(tmp_path)
    for number in range(count):
        session.store.add(Job(f"p{number:03d}", f"Firm {number}", f"Engineer {number}", "Rome", "u", "a", "", number / count))
    # The scripted verdict never calls the client, so a placeholder stands in for it.
    session._client = SimpleNamespace()  # type: ignore[assignment]
    return session


def ids(numbers: range) -> set[str]:
    return {f"p{number:03d}" for number in numbers}


def read(session: Session) -> int:
    return asyncio.run(session.read(lambda line: None))


def scored(session: Session) -> dict[str, float | None]:
    return {item.job.id: item.score for item in session.store.with_status("scored")}


def test_a_round_reads_the_best_titles_one_full_request_and_scores_every_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session_module, "WIDE", 20)
    session = session_with(tmp_path, 30)
    assert read(session) == 20
    assert set(scored(session)) == ids(range(10, 30))
    assert {item.job.id for item in session.store.with_status("new")} == ids(range(10))
    assert WIDE == 100


def test_the_score_is_the_models_certainty_from_1_to_5(tmp_path: Path, values: dict[str, float | None]) -> None:
    values.update({"p000": 1.0, "p001": 0.0, "p002": 0.85})
    session = session_with(tmp_path, 3)
    read(session)
    assert scored(session) == {"p000": 5.0, "p001": 1.0, "p002": 4.4}
    assert [item.job.id for item in session.store.all()] == ["p000", "p002", "p001"]


def test_a_posting_the_model_gave_no_answer_for_is_set_aside_and_said_once(tmp_path: Path, values: dict[str, float | None]) -> None:
    values.update({"p001": None})
    session = session_with(tmp_path, 3)
    said: list[str] = []
    assert asyncio.run(session.read(said.append)) == 2
    assert [item.job.id for item in session.store.with_status("passed_over")] == ["p001"]
    assert said == ["1 of 3 jobs could not be read."]
    # Not asked again: the next round has nothing left.
    assert read(session) == 0


def test_a_failed_request_is_said_with_its_reason_and_the_others_are_scored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def complete(**request: Any) -> Any:
        prompt = request["messages"][1]["content"]
        if "Engineer 7 at" in prompt:
            raise BadRequestError("too big", response=httpx.Response(400, request=httpx.Request("POST", "https://provider.test")),
                                  body={"error": {"message": "maximum context length exceeded", "code": "context_length_exceeded"}})
        names = [name for name in (f"p{index:02d}" for index in range(20)) if f'<posting id="{name}">' in prompt]
        content = json.dumps({"verdicts": [{"id": name, "yes": 75} for name in names]})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=None)

    # The real verdict, over a scripted endpoint: a posting too large to read alone is one failed verdict, not a crash.
    monkeypatch.setattr(session_module, "fits", scoring_module.fits)
    session = session_with(tmp_path, 20)
    session._client = SimpleNamespace(complete=complete)  # type: ignore[assignment]
    said: list[str] = []
    assert asyncio.run(session.read(said.append)) == 19
    assert scored(session)["p008"] == 4.0 and "p007" not in scored(session)
    assert len(said) == 1 and said[0] == "1 of 20 jobs could not be read. The AI service did not accept the request: maximum context length exceeded."


def test_the_jobs_an_older_store_left_waiting_with_no_score_are_read_again(tmp_path: Path) -> None:
    store = Store(tmp_path / "jobs.db")
    for name in ("waiting", "passed", "done"):
        store.add(Job(name, "Firm", "Engineer", "Rome", name, "a", ""))
    store.set_statuses(["waiting"], "shortlisted")
    store.set_statuses(["passed"], "passed_over")
    store.set_score("done", 4.0)
    store._db.execute("PRAGMA user_version = 2")
    store._db.commit()
    store.close()
    store = Store(tmp_path / "jobs.db")
    assert {item.job.id for item in store.with_status("new")} == {"waiting", "passed"}
    assert [item.job.id for item in store.with_status("scored")] == ["done"]


def test_with_no_postings_left_nothing_is_read(tmp_path: Path) -> None:
    session = session_with(tmp_path, 0)
    assert read(session) == 0


@pytest.mark.parametrize(
    ("cities", "locations", "places"),
    [(["Lyon"], ["France"], "Lyon, France"), ([], ["Italy"], "Italy"), (["Lyon"], [], "Lyon"), ([], [], "")],
)
def test_the_places_a_posting_names_have_no_empty_part(cities: list[str], locations: list[str], places: str) -> None:
    assert _places(Config(workspace=Path("."), filters=Filters(cities=tuple(cities), locations=tuple(locations)))) == places


def test_a_posting_whose_request_got_no_answer_stays_new_and_the_round_says_so_once_the_others_are_kept(tmp_path: Path, values: dict[str, float | None]) -> None:
    values.update({"p001": NOT_JUDGED})  # type: ignore[dict-item]
    session = session_with(tmp_path, 3)
    said: list[str] = []
    with pytest.raises(NotAnswering):
        asyncio.run(session.read(said.append))
    assert [item.job.id for item in session.store.with_status("new")] == ["p001"]
    assert set(scored(session)) == {"p000", "p002"}
    assert not session.store.with_status("passed_over") and said == []


def test_a_round_nobody_answered_sets_nothing_aside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def unreachable(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        return [NOT_JUDGED] * len(jobs)

    monkeypatch.setattr(session_module, "fits", unreachable)
    session = session_with(tmp_path, 3)
    with pytest.raises(NotAnswering):
        read(session)
    assert len(session.store.with_status("new")) == 3 and not session.store.with_status("passed_over")


def test_the_jobs_a_round_set_aside_for_want_of_an_answer_are_read_again(tmp_path: Path) -> None:
    store = Store(tmp_path / "jobs.db")
    for name in ("lost", "kept"):
        store.add(Job(name, "Firm", "Engineer", "Rome", name, "a", ""))
    store.set_statuses(["lost", "kept"], "passed_over")
    store.set_score("kept", 3.0)
    store._db.execute("PRAGMA user_version = 4")
    store._db.commit()
    store.close()
    store = Store(tmp_path / "jobs.db")
    assert [item.job.id for item in store.with_status("new")] == ["lost"]
    assert [item.job.id for item in store.with_status("scored")] == ["kept"]
    # Once: a job set aside again after the migration stays set aside.
    store.set_statuses(["lost"], "passed_over")
    store.close()
    assert [item.job.id for item in Store(tmp_path / "jobs.db").with_status("passed_over")] == ["lost"]


def test_forgetting_the_untried_keeps_every_job_that_was_tried(tmp_path: Path) -> None:
    store = Store(tmp_path / "jobs.db")
    for name in ("new", "scored", "passed", "sent", "refused", "failed"):
        store.add(Job(name, "Firm", "Engineer", "Rome", name, "a", ""))
    store.set_score("scored", 4.0)
    store.set_statuses(["passed"], "passed_over")
    for name in ("sent", "refused", "failed"):
        store.set_status(name, {"sent": "submitted"}.get(name, name), "")
    store.forget_untried()
    assert sorted(item.job.id for item in store.all()) == ["failed", "refused", "sent"]


def test_a_round_keeps_the_fit_behind_each_score(tmp_path: Path) -> None:
    session = session_with(tmp_path, 3)
    read(session)
    assert session.store.fit("p002") == Fit(0.5, ("Python",), ("Go",))


def test_a_closed_posting_is_set_aside_before_the_model_reads_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, 3)
    session.store.add(Job("gone", "Firm", "Engineer gone", "Rome", "https://acme.example/gone", "https://acme.example/gone", "", 0.9))
    read_by_model: list[str] = []

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        read_by_model.extend(job.id for job in jobs)
        return [Fit(0.5, (), ()) for _ in jobs]

    async def one_closed(urls: list[str], client: Any = None) -> list[str]:
        return ["closed" if url.endswith("/gone") else "unclear" for url in urls]

    monkeypatch.setattr(session_module, "fits", scripted)
    monkeypatch.setattr(session_module, "verdicts", one_closed)
    said: list[str] = []
    assert asyncio.run(session.read(said.append)) == 3
    assert "gone" not in read_by_model
    assert [item.job.id for item in session.store.with_status("closed")] == ["gone"]
    assert said == ["Of 4 jobs, 1 had closed: left out."]


def test_a_round_whose_postings_all_closed_scores_nothing_and_leaves_none_new(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, 2)

    async def all_closed(urls: list[str], client: Any = None) -> list[str]:
        return ["closed"] * len(urls)

    monkeypatch.setattr(session_module, "verdicts", all_closed)
    assert read(session) == 0
    assert session.store.with_status("new") == []
    assert len(session.store.with_status("closed")) == 2


YC = "https://account.ycombinator.com/authenticate?continue=https%3A%2F%2Fwww.workatastartup.com%2Fapplication%3Fsignup_job_id%3D1"


def test_a_posting_behind_a_sign_in_left_to_you_is_set_aside_unscored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, 2)
    session.store.add(Job("yc", "Startup", "Engineer yc", "Remote", YC, YC, "", 0.9))
    read_by_model: list[str] = []

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        read_by_model.extend(job.id for job in jobs)
        return [Fit(0.5, (), ()) for _ in jobs]

    monkeypatch.setattr(session_module, "fits", scripted)
    said: list[str] = []
    assert asyncio.run(session.read(said.append)) == 2
    assert "yc" not in read_by_model
    assert [item.job.id for item in session.store.with_status("walled")] == ["yc"]
    assert said == ["Of 3 jobs, 1 need you to sign in on their site: left out."]


def test_a_walled_site_set_to_try_is_kept(tmp_path: Path) -> None:
    (tmp_path / "aihawk.yaml").write_text("walled_sites: try\n", encoding="utf-8")
    session = session_with(tmp_path, 1)
    session.store.add(Job("yc", "Startup", "Engineer yc", "Remote", YC, YC, "", 0.9))
    assert read(session) == 2
    assert session.store.with_status("walled") == []


def test_a_workday_posting_is_kept_since_its_account_is_made_by_code(tmp_path: Path) -> None:
    url = "https://acme.wd5.myworkdayjobs.com/careers/job/Remote/Engineer_R1"
    session = session_with(tmp_path, 1)
    session.store.add(Job("wd", "Acme", "Engineer wd", "Remote", url, url, "", 0.9))
    assert read(session) == 2
    assert session.store.with_status("walled") == []


def test_a_board_posting_found_on_the_employers_own_board_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, 1)
    session.store.add(Job("yc", "Startup", "Engineer yc", "Remote", YC, YC, "", 0.9))

    async def found_on_lever(url: str, walled_sites: Any, client: Any = None, job: Any = None, person: Any = None) -> Any:
        return SimpleNamespace(url="https://jobs.lever.co/startup/1", stop="", words="")

    monkeypatch.setattr(session_module, "route", found_on_lever)
    assert read(session) == 2
    assert session.store.with_status("walled") == []


def test_repeats_are_set_aside_before_any_check_or_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, 0)
    for number, title in enumerate(["Sr Java Developer", "Sr. Java Developer (Remote)", "Python Developer"]):
        session.store.add(Job(f"r{number}", "Rapinno Tech Inc", title, "Rome", f"https://r.example/{number}", "", "", 0.9 - number / 10))
    checked: list[str] = []

    async def record(urls: list[str], client: Any = None) -> list[str]:
        checked.extend(urls)
        return ["unclear"] * len(urls)

    monkeypatch.setattr(session_module, "verdicts", record)
    said: list[str] = []
    assert asyncio.run(session.read(said.append)) == 2
    assert [item.job.id for item in session.store.with_status("duplicate")] == ["r1"]
    assert "https://r.example/1" not in checked
    assert said == ["Of 3 jobs, 1 repeated a job already listed: left out."]


def test_jobs_above_the_persons_level_are_set_aside_before_the_model_reads_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "aihawk.yaml").write_text("level: entry\nexperience_years: 0\n", encoding="utf-8")
    session = session_with(tmp_path, 0)
    for job_id, title in (("senior", "Senior Software Engineer"), ("asks", "Software Engineer"), ("fits", "Junior Developer")):
        session.store.add(Job(job_id, f"Firm {job_id}", title, "Rome", f"https://{job_id}.example/", "", "", 0.5))
    monkeypatch.setattr(session.library, "descriptions", lambda urls: ["5+ years of experience" if "asks" in url else "Learn with us" for url in urls])
    read_by_model: list[str] = []

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        read_by_model.extend(job.id for job in jobs)
        return [Fit(0.5, (), ()) for _ in jobs]

    monkeypatch.setattr(session_module, "fits", scripted)
    said: list[str] = []
    assert asyncio.run(session.read(said.append)) == 1
    assert read_by_model == ["fits"]
    assert sorted(item.job.id for item in session.store.with_status("too_senior")) == ["asks", "senior"]
    assert said == ["Of 3 jobs, 1 were above your level: left out.", "Of 2 jobs, 1 were above your level: left out."]


def test_no_application_starts_once_the_daily_budget_is_spent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "aihawk.yaml").write_text("daily_budget: 1.0\n", encoding="utf-8")
    session = session_with(tmp_path, 2)
    session.store.add_usage(("application", "p000", "m", 100, 0, 10, 0.60))
    session.store.add_usage(("scoring", "", "m", 100, 0, 10, 5.0))
    assert not session.budget_spent()
    session.store.add_usage(("application", "p001", "m", 100, 0, 10, 0.45))
    assert session.budget_spent()
    started: list[str] = []

    async def never(*args: Any, **kwargs: Any) -> Any:
        started.append("one")

    monkeypatch.setattr(session, "apply", never)
    said: list[str] = []
    assert asyncio.run(session.send(session.store.all(), said.append, lambda *_: None, lambda *_: None)) == []
    assert started == []
    assert said == ["Today's applications have cost 1.05 $, the daily budget: the 2 left wait for tomorrow."]


def test_one_read_of_the_library_brings_the_descriptions_of_the_next_rounds_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, session_module.WIDE * 2)
    reads: list[int] = []

    def described(urls: list[str]) -> list[str]:
        reads.append(len(urls))
        return ["Build things" for _ in urls]

    monkeypatch.setattr(session.library, "descriptions", described)

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        assert all(job.description == "Build things" for job in jobs)
        return [Fit(0.5, (), ()) for _ in jobs]

    monkeypatch.setattr(session_module, "fits", scripted)
    assert asyncio.run(session.read(lambda line: None)) == session_module.WIDE
    assert asyncio.run(session.read(lambda line: None)) == session_module.WIDE
    assert reads == [session_module.WIDE * 2]


def test_a_posting_the_library_has_no_text_for_is_not_read_again_every_round(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = session_with(tmp_path, session_module.WIDE * 2)
    reads: list[int] = []

    def described(urls: list[str]) -> list[str]:
        reads.append(len(urls))
        return ["" for _ in urls]

    monkeypatch.setattr(session.library, "descriptions", described)

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        return [Fit(0.5, (), ()) for _ in jobs]

    monkeypatch.setattr(session_module, "fits", scripted)
    asyncio.run(session.read(lambda line: None))
    asyncio.run(session.read(lambda line: None))
    assert reads == [session_module.WIDE * 2]


def test_autopilot_sends_every_job_scoring_more_as_it_runs_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aihawk.apply import Outcome

    session = session_with(tmp_path, session_module.WIDE + 5)
    monkeypatch.setattr(session.library, "descriptions", lambda urls: ["Build things" for _ in urls])

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        return [Fit(0.5, (), ()) for _ in jobs]

    monkeypatch.setattr(session_module, "fits", scripted)
    sent: list[str] = []

    async def applied(item: Any, log: Any, note: Any = None, review: Any = None, window: int = 0) -> Outcome:
        assert review is None
        sent.append(item.job.id)
        session.store.set_status(item.job.id, "submitted")
        return Outcome("submitted", "ok")

    monkeypatch.setattr(session, "apply", applied)
    said: list[str] = []
    results = asyncio.run(session.autopilot(said.append, lambda *_: None, lambda *_: None))
    assert sorted(sent) == sorted(f"p{number:03d}" for number in range(session_module.WIDE + 5))
    assert len(results) == len(sent)
    assert said[-1].startswith("Autopilot: no jobs left to score.")


def test_autopilot_starts_nothing_more_once_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aihawk.apply import Outcome

    (tmp_path / "aihawk.yaml").write_text("max_browsers: 1\n", encoding="utf-8")
    session = session_with(tmp_path, 10)
    for number in range(10):
        session.store.set_score(f"p{number:03d}", 0.5)
    sent: list[str] = []

    async def applied(item: Any, log: Any, note: Any = None, review: Any = None, window: int = 0) -> Outcome:
        sent.append(item.job.id)
        return Outcome("submitted", "ok")

    monkeypatch.setattr(session, "apply", applied)
    asyncio.run(session.autopilot(lambda line: None, lambda *_: None, lambda *_: None, stopping=lambda: len(sent) >= 3))
    assert len(sent) == 3


def test_with_tailor_every_application_each_job_is_tailored_before_it_goes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aihawk.apply import Outcome

    (tmp_path / "aihawk.yaml").write_text("tailor_every_application: true\nmax_browsers: 1\n", encoding="utf-8")
    session = session_with(tmp_path, 4)
    for number in range(4):
        session.store.set_score(f"p{number:03d}", 0.5)
    order: list[str] = []

    async def tailored(item: Any, log: Any) -> Any:
        order.append(f"tailor {item.job.id}")
        if item.job.id == "p002":
            raise RuntimeError("no answer")

    async def applied(item: Any, log: Any, note: Any = None, review: Any = None, window: int = 0) -> Outcome:
        order.append(f"apply {item.job.id}")
        return Outcome("submitted", "ok")

    monkeypatch.setattr(session, "tailor", tailored)
    monkeypatch.setattr(session, "_apply", applied)
    monkeypatch.setattr(session, "outreach", lambda item: asyncio.sleep(0))
    said: list[str] = []
    results = asyncio.run(session.send(session.store.all(), said.append, lambda *_: None, lambda *_: None))
    assert len(results) == 4
    for job_id in ("p000", "p001", "p002", "p003"):
        assert order.index(f"tailor {job_id}") < order.index(f"apply {job_id}")
        assert order.count(f"tailor {job_id}") == 1
    assert any("resume not tailored (no answer)" in line for line in said)


def test_dealbreakers_set_jobs_aside_before_scoring(tmp_path: Path) -> None:
    from aihawk.store import Stored

    (tmp_path / "aihawk.yaml").write_text("min_salary: 80000\nexclude_job_types: [contract]\n", encoding="utf-8")
    session = session_with(tmp_path, 4)
    session.store.set_answer("needs_sponsorship", "yes")
    items: list[Stored] = session.store.with_status("new")[:4]
    texts = {
        items[0].job.id: "Salary $60,000 - $70,000.",
        items[1].job.id: "We are unable to sponsor visas.",
        items[2].job.id: "This is a 6-month contract role.",
        items[3].job.id: "Salary $90,000. Sponsorship available.",
    }
    said: list[str] = []
    kept = session._drop_dealbreakers(items, texts, said.append)
    assert [item.job.id for item in kept] == [items[3].job.id]
    notes = {item.job.id: item.note for item in session.store.all() if item.status == "dealbreaker"}
    assert notes[items[0].job.id] == "Left out: it pays up to $70,000 a year, under your $80,000."
    assert notes[items[1].job.id] == "Left out: it does not sponsor visas."
    assert said == ["Of 4 jobs, 3 hit one of your dealbreakers: left out."]


def test_no_dealbreakers_set_nothing_aside(tmp_path: Path) -> None:
    session = session_with(tmp_path, 2)
    items = session.store.with_status("new")
    assert session._drop_dealbreakers(items, {item.job.id: "Unable to sponsor. $10/hr." for item in items}, lambda line: None) == items
