"""What the check before scoring found, kept with each job; the list it decides; and the recheck of jobs scored before."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aihawk import session as session_module
from aihawk.config import Config
from aihawk.database import Job
from aihawk.session import Session
from aihawk.store import Fit, Store, Stored
from aihawk.tui import OPEN_MARK, AIHawk


def job(job_id: str, company: str = "", title: str = "Engineer", url: str = "") -> Job:
    return Job(job_id, company or f"Firm {job_id}", title, "Rome", url or f"https://{job_id}.example/job", "", "", 0.5)


def test_a_store_from_before_gets_the_column_and_keeps_its_jobs(tmp_path: Path) -> None:
    path = tmp_path / "jobs.db"
    Store(path).add(job("a"))
    connection = sqlite3.connect(path)
    connection.execute("ALTER TABLE jobs DROP COLUMN checked")
    connection.commit()
    connection.close()
    store = Store(path)
    assert store.get("a").checked == ""  # type: ignore[union-attr]
    store.set_checks({"a": "open"})
    assert store.get("a").checked == "open"  # type: ignore[union-attr]


@pytest.fixture
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    (tmp_path / "cv.md").write_text("# Ada\n", encoding="utf-8")

    async def scripted(client: Any, model: str, cv: str, jobs: list[Job], asked: str, why: Any) -> list[Any]:
        return [Fit(0.5, (), ()) for _ in jobs]

    monkeypatch.setattr(session_module, "fits", scripted)
    made = Session(tmp_path)
    made._client = SimpleNamespace()  # type: ignore[assignment]
    return made


def by_host(verdict: dict[str, str]) -> Any:
    async def answer(urls: list[str], client: Any = None) -> list[str]:
        return [verdict.get(url.split("/")[2].split(".")[0], "unclear") for url in urls]

    return answer


def test_a_round_keeps_what_each_kept_job_was_found(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    for job_id in ("a", "b", "c"):
        session.store.add(job(job_id))
    monkeypatch.setattr(session_module, "verdicts", by_host({"a": "open", "c": "closed"}))
    asyncio.run(session.read(lambda line: None))
    assert {item.job.id: (item.status, item.checked) for item in session.store.all()} == {
        "a": ("scored", "open"), "b": ("scored", "unclear"), "c": ("closed", ""),
    }


def test_recheck_sets_aside_scored_jobs_and_keeps_the_tried_ones_as_they_are(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    for item in (job("sent", "Acme", "Engineer"), job("again", "Acme", "Engineer"), job("gone"), job("fine")):
        session.store.add(item)
        session.store.set_score(item.id, 3.0)
    session.store.set_status("sent", "submitted")
    monkeypatch.setattr(session_module, "verdicts", by_host({"gone": "closed", "fine": "open"}))
    said: list[str] = []
    assert asyncio.run(session.recheck(said.append)) == 2
    statuses = {item.job.id: (item.status, item.checked) for item in session.store.all()}
    assert statuses == {"sent": ("submitted", ""), "again": ("duplicate", ""), "gone": ("closed", ""), "fine": ("scored", "open")}
    assert said == ["Of 3 jobs, 1 repeated a job already listed: left out.", "Of 2 jobs, 1 had closed: left out."]


def listed(item: Stored, verified_only: bool = False) -> bool:
    screen = SimpleNamespace(session=SimpleNamespace(config=Config(workspace=Path("."), verified_only=verified_only)))
    return AIHawk.listed(screen, item)  # type: ignore[arg-type]


@pytest.mark.parametrize("status", ["closed", "walled", "duplicate", "capped"])
def test_a_job_set_aside_is_never_listed_even_with_a_score(status: str) -> None:
    assert not listed(Stored(job("a"), status, 4.0, None))


def test_verified_only_lists_the_open_jobs_and_the_tried_ones() -> None:
    assert listed(Stored(job("a"), "scored", 4.0, None, "unclear"))
    assert not listed(Stored(job("a"), "scored", 4.0, None, "unclear"), verified_only=True)
    assert listed(Stored(job("a"), "scored", 4.0, None, "open"), verified_only=True)
    assert listed(Stored(job("a"), "submitted", 4.0, None, ""), verified_only=True)


def test_an_open_job_has_a_tick_beside_its_score() -> None:
    screen = SimpleNamespace(selected=set(), with_location=False, word_widths=(20, 20))
    assert AIHawk.row(screen, Stored(job("a"), "scored", 4.4, None, "open"))[1] == "4.4" + OPEN_MARK  # type: ignore[arg-type]
    assert AIHawk.row(screen, Stored(job("a"), "scored", 4.4, None, "unclear"))[1] == "4.4"  # type: ignore[arg-type]
