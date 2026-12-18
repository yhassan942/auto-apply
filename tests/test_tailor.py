"""The tailored resume: the check that refuses what the CV does not state, the passes, the base read once, the LaTeX that cannot
run a command, the PDF, and the resume that goes with the job. No network, and no tectonic: a stand-in typesets."""

from __future__ import annotations

import asyncio
import copy
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pypdf import PdfWriter

from aihawk import render
from aihawk.config import ConfigError
from aihawk.database import Job
from aihawk.render import escape, latex, render_pdf, template_text
from aihawk.session import Session
from aihawk.store import Fit, Store, Stored, Variant
from aihawk.tailor import MAX_PASSES, TailorError, base_resume, new_claims, plain_text, tailor

CV = """Jane Doe
jane@example.com · Rome
Python developer.
Backend Engineer, Acme, Rome, 2019-2023
- Built REST APIs in Django serving 2 million users.
- Set up CI with GitHub Actions and Docker.
- Mentored 3 junior developers.
BSc Computer Science, Sapienza, 2018
Skills: Python, Django, PostgreSQL, Docker"""

BASE: dict[str, Any] = {
    "name": "Jane Doe",
    "headline": "Python developer.",
    "contact": {"email": "jane@example.com", "phone": "", "location": "Rome", "links": []},
    "summary": "",
    "skills": ["Python", "Django", "PostgreSQL", "Docker"],
    "experience": [
        {
            "title": "Backend Engineer",
            "company": "Acme",
            "location": "Rome",
            "dates": "2019-2023",
            "bullets": ["Built REST APIs in Django serving 2 million users.", "Set up CI with GitHub Actions and Docker.", "Mentored 3 junior developers."],
        }
    ],
    "projects": [],
    "education": [{"degree": "BSc Computer Science", "school": "Sapienza", "dates": "2018", "details": []}],
    "other": [],
}

JOB = Job("acme-1", "Bestco", "Senior Python Engineer", "Rome", "https://jobs.example/1", "https://jobs.example/1", "Python, Django, Kubernetes, AWS.")
FIT = Fit(0.6, ("Python", "Django"), ("Kubernetes", "AWS"), ())


def draft(**changes: Any) -> dict[str, Any]:
    resume = copy.deepcopy(BASE)
    resume.update(changes)
    return resume


def bullets(*lines: str) -> list[dict[str, Any]]:
    job = copy.deepcopy(BASE["experience"][0])
    job["bullets"] = list(lines)
    return [job]


CLEAN = draft(
    summary="Backend Engineer who built Django REST APIs serving 2 million users.",
    skills=["Django", "Python", "Docker"],
    experience=bullets("Built Django REST APIs in Python serving 2 million users.", "Set up CI with Docker and GitHub Actions."),
)


class Gateway:
    """Answers each request by what it asks for: the resume, a tailored draft (the next of `drafts`), or the fit verdicts (the next
    certainty of `scores`, or an exception)."""

    def __init__(self, drafts: list[dict[str, Any]] | None = None, scores: list[Any] | None = None, copies: list[dict[str, Any]] | None = None) -> None:
        self.drafts, self.scores, self.copies = list(drafts or []), list(scores or []), list(copies or [BASE])
        self.requests: list[dict[str, Any]] = []

    def asked(self, name: str) -> list[dict[str, Any]]:
        return [request for request in self.requests if request["response_format"]["json_schema"]["name"] == name]

    async def complete(self, **request: Any) -> Any:
        self.requests.append(request)
        name = request["response_format"]["json_schema"]["name"]
        if name == "resume":
            content: Any = self.copies.pop(0) if len(self.copies) > 1 else self.copies[0]
        elif name == "tailored_resume":
            content = self.drafts.pop(0)
        else:
            value = self.scores.pop(0)
            if isinstance(value, BaseException):
                raise value
            content = {"verdicts": [{"id": "p00", "yes": value, "matched": ["Python"], "missing": ["Kubernetes"], "blockers": []}]}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(content)))], usage=None)


def tailored(gateway: Gateway, fit: Fit | None = FIT, passes: int = MAX_PASSES) -> Any:
    return asyncio.run(tailor(gateway, "openai/forms", "openai/decide", CV, BASE, JOB, fit, "Is it in line?", passes=passes))  # type: ignore[arg-type]


# The check.


def test_a_draft_that_reorders_and_rephrases_the_cv_claims_nothing_new() -> None:
    assert new_claims(BASE, CLEAN, CV, FIT.missing) == []


@pytest.mark.parametrize(
    ("changed", "claim"),
    [
        (draft(skills=["Python", "Kubernetes"]), "the skill 'Kubernetes'"),
        (draft(summary="Built APIs serving 5 million users."), "the number 5"),
        (draft(summary="Shipped Django services on AWS."), "'AWS'"),
        (draft(summary="Ran services on kubernetes."), "'Kubernetes', which the posting asks for"),
        (draft(summary="Worked closely with Stripe."), "'Stripe'"),
        (draft(experience=[{**BASE["experience"][0], "title": "Lead Engineer"}]), "a job the CV does not list, or changed"),
        (draft(experience=[]), "a job was left out"),
        (draft(education=[{**BASE["education"][0], "degree": "MSc Computer Science"}]), "a school the CV does not list"),
        (draft(contact={**BASE["contact"], "phone": "+39 000"}), "the contact details were changed"),
        (draft(name="Janet Doe"), "the name was changed"),
        (draft(projects=[{"name": "Payments platform", "bullets": []}]), "a project the CV does not list"),
    ],
)
def test_what_the_cv_does_not_state_is_a_claim(changed: dict[str, Any], claim: str) -> None:
    assert any(claim in said for said in new_claims(BASE, changed, CV, FIT.missing))


def test_a_short_name_is_matched_as_a_whole_word() -> None:
    assert new_claims(BASE, draft(skills=["Go"]), CV + "\nWorked with Google Cloud.") == ["the skill 'Go', which the CV does not state"]


def test_a_capital_that_starts_a_sentence_names_nothing() -> None:
    assert new_claims(BASE, draft(summary="Delivered REST APIs. Mentored 3 junior developers."), CV) == []


def test_the_text_scored_holds_every_part() -> None:
    text = plain_text(CLEAN)
    assert "Jane Doe" in text and "Backend Engineer · Acme · Rome · 2019-2023" in text and "- Set up CI with Docker and GitHub Actions." in text
    assert "Skills: Django, Python, Docker" in text and "BSc Computer Science · Sapienza · 2018" in text


# The passes.


def test_a_refused_draft_is_told_to_the_next_and_the_first_good_fit_ends_the_passes() -> None:
    gateway = Gateway(drafts=[draft(skills=["Python", "Kubernetes"]), CLEAN], scores=[90])
    made = tailored(gateway)
    assert made.resume == CLEAN and made.fit is not None and made.fit.certainty == 0.9 and made.drafts == 2 and not made.base
    assert any("Kubernetes" in claim for claim in made.refused)
    second = gateway.asked("tailored_resume")[1]["messages"][1]["content"]
    assert "Fix every one" in second and "Kubernetes" in second
    # The tailored resume is what the decision model scored, not the CV.
    assert "Built Django REST APIs in Python" in gateway.asked("fit_verdicts")[0]["messages"][1]["content"]


def test_the_passes_go_on_while_the_fit_rises_and_keep_the_best() -> None:
    better = draft(**{**CLEAN, "summary": "Python and Django backend engineer."})
    gateway = Gateway(drafts=[CLEAN, better, CLEAN], scores=[65, 75, 70])
    made = tailored(gateway)
    assert made.resume == better and made.fit.certainty == 0.75 and made.drafts == 3  # type: ignore[union-attr]


def test_a_fit_that_stops_rising_ends_the_passes() -> None:
    gateway = Gateway(drafts=[CLEAN, CLEAN, CLEAN], scores=[70, 60])
    made = tailored(gateway)
    assert made.drafts == 2 and made.fit.certainty == 0.7  # type: ignore[union-attr]
    assert len(gateway.asked("tailored_resume")) == 2


def test_when_no_draft_passes_the_base_stands() -> None:
    gateway = Gateway(drafts=[draft(skills=["Kubernetes"])] * MAX_PASSES)
    made = tailored(gateway)
    assert made.base and made.resume == BASE and made.fit == FIT and made.drafts == MAX_PASSES
    assert not gateway.asked("fit_verdicts")


def test_a_draft_whose_score_got_no_answer_is_kept_unscored() -> None:
    import httpx
    from openai import APIConnectionError

    gateway = Gateway(drafts=[CLEAN], scores=[APIConnectionError(request=httpx.Request("POST", "https://provider.test"))])
    made = tailored(gateway)
    assert made.resume == CLEAN and made.fit is None and not made.base


# The base.


def test_the_cv_is_read_into_parts_once_and_again_when_it_changes(tmp_path: Path) -> None:
    kept = tmp_path / "base-resume.json"
    gateway = Gateway()
    assert asyncio.run(base_resume(gateway, "openai/forms", CV, kept)) == BASE  # type: ignore[arg-type]
    asyncio.run(base_resume(gateway, "openai/forms", CV, kept))  # type: ignore[arg-type]
    assert len(gateway.asked("resume")) == 1
    asyncio.run(base_resume(gateway, "openai/forms", CV + "\nItalian", kept))  # type: ignore[arg-type]
    assert len(gateway.asked("resume")) == 2


def test_a_reading_that_adds_to_the_cv_is_read_again_then_refused(tmp_path: Path) -> None:
    invented = draft(skills=["Rust"])
    gateway = Gateway(copies=[invented, BASE])
    assert asyncio.run(base_resume(gateway, "openai/forms", CV, tmp_path / "a.json")) == BASE  # type: ignore[arg-type]
    assert "Rust" in gateway.asked("resume")[1]["messages"][1]["content"]
    with pytest.raises(TailorError):
        asyncio.run(base_resume(Gateway(copies=[invented]), "openai/forms", CV, tmp_path / "b.json"))  # type: ignore[arg-type]


# The LaTeX and the PDF.


def test_every_value_is_escaped_so_no_text_runs_a_command() -> None:
    assert escape(r"\input{/etc/passwd} 100% #1 a_b ~^$ & [x]") == (
        r"\textbackslash{}input\{/etc/passwd\} 100\% \#1 a\_b \textasciitilde{}\textasciicircum{}\$ \& {[}x{]}"
    )
    source = latex(draft(summary=r"\write18{rm -rf ~}", experience=bullets("[Led] the team")), template_text(Path("/nowhere")))
    assert r"\write18" not in source and r"\textbackslash{}write18" in source
    assert r"\item {[}Led{]} the team" in source
    assert "{\\LARGE\\bfseries Jane Doe}" in source and r"\textbf{Backend Engineer}, Acme" in source


def test_a_template_beside_the_settings_is_used_and_a_broken_one_is_said(tmp_path: Path) -> None:
    (tmp_path / "resume.tex").write_text(r"\VAR{name} / \VAR{skills | join(', ')}", encoding="utf-8")
    assert latex(BASE, template_text(tmp_path)) == "Jane Doe / Python, Django, PostgreSQL, Docker"
    with pytest.raises(ConfigError, match="resume template"):
        latex(BASE, r"\VAR{nothing_by_this_name}")


def test_without_tectonic_the_person_is_told_where_to_get_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(render.shutil, "which", lambda name: None)
    with pytest.raises(ConfigError, match="tectonic"):
        render_pdf(BASE, tmp_path, "jane", template_text(tmp_path))


def fake_tectonic(monkeypatch: pytest.MonkeyPatch, works: bool = True) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if works:
            writer = PdfWriter()
            writer.add_blank_page(612, 792)
            writer.write(Path(command[-1]).with_suffix(".pdf"))
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 1, "", "error: Undefined control sequence.\nerror: halted")

    # Not shutil.which itself: pypdf looks for its own programs with it.
    monkeypatch.setattr(render, "tectonic", lambda: "/usr/bin/tectonic")
    monkeypatch.setattr(render.subprocess, "run", run)
    return calls


def test_the_pdf_is_typeset_beside_its_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_tectonic(monkeypatch)
    pdf = render_pdf(BASE, tmp_path / "out", "jane", template_text(tmp_path))
    assert pdf == tmp_path / "out" / "jane.pdf" and pdf.is_file() and (tmp_path / "out" / "jane.tex").is_file()
    assert calls[0][:2] == ["/usr/bin/tectonic", "--chatter"] and "--outdir" in calls[0]


def test_what_tectonic_said_is_told_when_it_makes_no_pdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_tectonic(monkeypatch, works=False)
    with pytest.raises(ConfigError, match="Undefined control sequence"):
        render_pdf(BASE, tmp_path, "jane", template_text(tmp_path))


# Kept with the job, and sent with it.


def test_a_variant_is_kept_per_job_newest_first(tmp_path: Path) -> None:
    store = Store(tmp_path / "jobs.db")
    assert store.variant("a") is None
    store.add_variant("a", Variant(BASE, None, 3, ("x",), True, tmp_path / "1.pdf", "openai/forms"))
    store.add_variant("a", Variant(CLEAN, Fit(0.8, ("Python",), ("Go",), ()), 1, (), False, tmp_path / "2.pdf", "openai/forms"))
    kept = store.variant("a")
    assert kept is not None and kept.resume == CLEAN and kept.fit == Fit(0.8, ("Python",), ("Go",), ()) and kept.pdf == tmp_path / "2.pdf"
    store.close()


def make_session(tmp_path: Path, gateway: Gateway) -> Session:
    session = Session(tmp_path)
    session._client = gateway  # type: ignore[assignment]
    session.config.cv.write_text(CV, encoding="utf-8")
    kept = session.config.data_dir / "cvs"
    kept.mkdir(parents=True, exist_ok=True)
    (kept / "original-cv.pdf").write_bytes(b"%PDF own")
    session.store.add(JOB)
    return session


def test_the_tailored_resume_goes_with_that_job_and_the_own_cv_with_the_others(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_tectonic(monkeypatch)
    session = make_session(tmp_path, Gateway(drafts=[CLEAN], scores=[60, 90]))
    session.store.add(Job("other", "Firm", "Engineer", "Rome", "https://jobs.example/2", "https://jobs.example/2", "x"))
    item = session.store.get(JOB.id)
    assert item is not None
    variant = asyncio.run(session.tailor(item, lambda line: None))
    assert variant.pdf.is_file() and variant.pdf.name == "Jane-Doe-resume.pdf" and variant.fit.certainty == 0.9  # type: ignore[union-attr]
    assert session._cv_for(item) == variant.pdf
    assert session._cv_for(session.store.get("other")).name == "original-cv.pdf"  # type: ignore[arg-type]
    session.close()


def test_when_the_base_stands_the_own_cv_goes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_tectonic(monkeypatch)
    session = make_session(tmp_path, Gateway(drafts=[draft(skills=["Rust"])] * MAX_PASSES, scores=[60]))
    item: Stored | None = session.store.get(JOB.id)
    assert item is not None
    variant = asyncio.run(session.tailor(item, lambda line: None))
    assert variant.base and session._cv_for(item).name == "original-cv.pdf"
    session.close()




def test_dash_styles_grouped_skills_and_role_words_state_nothing_new() -> None:
    from aihawk.tailor import new_claims, skill_items

    cv = "Jane Roe\nAcme Inc | Engineer | Sep 2025 – Present\nClipForge — Clip tool\nLanguages: Python, Java, C/C++\nBuilt APIs in Python."
    base = {"name": "Jane Roe", "contact": {}, "experience": [{"title": "Engineer", "company": "Acme Inc", "location": "", "dates": "Sep 2025 – Present", "bullets": ["Built APIs in Python."]}],
            "education": [], "projects": [{"name": "ClipForge — Clip tool", "bullets": []}], "skills": ["Languages: Python, Java, C/C++"]}
    draft = {"name": "Jane Roe", "contact": {}, "experience": [{"title": "Engineer", "company": "Acme Inc", "location": "", "dates": "Sep 2025 - Present", "bullets": ["As a Java Developer, built APIs in Python."]}],
             "education": [], "projects": [{"name": "ClipForge, Clip tool", "bullets": []}], "skills": ["Languages: Java, C/C++, Python"]}
    assert new_claims(base, draft, cv) == []
    assert skill_items("Cloud: AWS (S3, IAM), Git") == ["AWS (S3, IAM)", "Git"]
    # What is new is still refused: a skill, and a changed date.
    worse = {**draft, "skills": ["Languages: Python, Rust"], "experience": [{**draft["experience"][0], "dates": "Sep 2024 - Present"}]}
    claims = new_claims(base, worse, cv)
    assert any("'Rust'" in claim for claim in claims) and any("sep 2024" in claim for claim in claims)


def test_a_number_from_one_job_is_not_said_of_another() -> None:
    from aihawk.tailor import new_claims

    cv = "Jane Roe\nAcme | Engineer | 2025\n- Cut costs by 40%.\nBeta | Intern | 2024\n- Built tools."
    jobs = [{"title": "Engineer", "company": "Acme", "location": "", "dates": "2025", "bullets": ["Cut costs by 40%."]},
            {"title": "Intern", "company": "Beta", "location": "", "dates": "2024", "bullets": ["Built tools."]}]
    base = {"name": "Jane Roe", "contact": {}, "experience": jobs, "education": [], "projects": [], "skills": []}
    moved = {**base, "experience": [jobs[0], {**jobs[1], "bullets": ["Built tools that cut costs by 40%."]}]}
    assert new_claims(base, moved, cv) == ["the number 40 under Beta, where the CV does not give it"]
    assert new_claims(base, base, cv) == []


def test_jobs_keep_the_cv_s_order() -> None:
    from aihawk.tailor import new_claims

    cv = "Jane Roe\nAcme | Engineer | 2025\n- Built.\nBeta | Intern | 2024\n- Built."
    jobs = [{"title": "Engineer", "company": "Acme", "location": "", "dates": "2025", "bullets": ["Built."]},
            {"title": "Intern", "company": "Beta", "location": "", "dates": "2024", "bullets": ["Built."]}]
    base = {"name": "Jane Roe", "contact": {}, "experience": jobs, "education": [], "projects": [], "skills": []}
    assert new_claims(base, {**base, "experience": jobs[::-1]}, cv) == ["the jobs were put in another order: keep them as the CV lists them"]


def test_copied_runs_generated_words_and_the_master_profile() -> None:
    from aihawk.tailor import copied_runs, new_claims

    posting = "You will design and build scalable backend services for millions of riders using Java and AWS."
    assert copied_runs("Designed and built scalable backend services for millions of riders in Java.", posting) == [
        "scalable backend services for millions of riders"
    ]
    # Words the person's own CV already says are theirs, whatever the posting says too.
    assert copied_runs("Built scalable backend services for millions of riders.", posting, own="scalable backend services for millions of riders") == []
    assert copied_runs("anything", "") == []
    cv = "Jane Roe\nAcme | Engineer | 2025\n- Built APIs in Python."
    job = {"title": "Engineer", "company": "Acme", "location": "", "dates": "2025", "bullets": ["Built APIs in Python."]}
    base = {"name": "Jane Roe", "contact": {}, "experience": [job], "education": [], "projects": [], "skills": []}
    buzz = {**base, "experience": [{**job, "bullets": ["Leveraged Python to build robust APIs."]}]}
    claims = new_claims(base, buzz, cv)
    assert any("'Leveraged'" in claim for claim in claims) and any("'robust'" in claim for claim in claims)
    # A fact in the master profile is as true as the CV: its skill and its number may go on.
    more = {**base, "skills": ["Docker"], "experience": [{**job, "bullets": ["Built APIs in Python for 40 users."]}]}
    assert new_claims(base, more, cv) != []
    assert new_claims(base, more, cv, facts="Used Docker at Acme. The APIs served 40 users.") == []


def test_a_draft_s_jobs_are_put_back_in_the_cv_s_order_each_once() -> None:
    from aihawk.tailor import in_cv_order, new_claims

    jobs = [{"title": "Engineer", "company": "Acme", "location": "", "dates": "2025", "bullets": ["Built Git hooks."]},
            {"title": "Intern", "company": "Beta", "location": "", "dates": "2024", "bullets": ["Built."]}]
    base = {"name": "Jane Roe", "contact": {}, "experience": jobs, "education": [], "projects": [], "skills": []}
    draft = {**base, "experience": [jobs[1], jobs[0], jobs[1]]}
    assert in_cv_order(base, draft)["experience"] == jobs
    hyphen = {**base, "experience": [{**jobs[0], "bullets": ["Built Git-based hooks."]}, jobs[1]]}
    assert new_claims(base, hyphen, "Jane Roe\nAcme | Engineer | 2025\n- Built Git hooks.\nBeta | Intern | 2024\n- Built.") == []


def test_an_unlabeled_skills_line_is_put_back_on_its_own() -> None:
    from aihawk.tailor import skill_lines_apart

    base = {"skills": ["Languages: Python", "Fluent English & Arabic"]}
    draft = {"skills": ["Languages: Python", "AI Tooling: Cursor, Fluent English & Arabic"]}
    assert skill_lines_apart(base, draft)["skills"] == ["Languages: Python", "AI Tooling: Cursor", "Fluent English & Arabic"]
    kept = {"skills": ["Languages: Python", "Fluent English & Arabic"]}
    assert skill_lines_apart(base, kept) == kept


def test_an_unlabeled_whole_line_stands_on_its_own_on_the_page() -> None:
    from aihawk.render import skill_groups

    groups = skill_groups(["Languages: Python", "Java", "Fluent English & Arabic & Intermediate Spanish"])
    assert groups == [{"label": "Languages", "items": ["Python", "Java"]}, {"label": "", "items": ["Fluent English & Arabic & Intermediate Spanish"]}]
    assert skill_groups(["Python", "Java"]) == [{"label": "", "items": ["Python", "Java"]}]
