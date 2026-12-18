"""Oracle's way in by code (signin.oracle): on a scripted copy of its pages, then on a local copy in a real browser."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aihawk.signin import MAILBOX_SIGNED_OUT, NO_CODE, TERMS, Account, MailboxSignedOut, SignIn, is_oracle, oracle
from fakes import load_script

EMAIL = "ada@example.com"


def _result(text: str = "", error: bool = False) -> SimpleNamespace:
    return SimpleNamespace(isError=error, content=[SimpleNamespace(type="text", text=text)])


class FakeOracle:
    """Oracle's way in as a little state machine: the posting, the email page, the code page, the form."""

    def __init__(self, code: str = "424242", stage: str = "posting", terms: bool = True) -> None:
        self.code, self.stage, self.terms = code, stage, terms
        self.ticked, self.errors = False, ""
        self.fields: dict[str, str] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> SimpleNamespace:
        self.calls.append((name, arguments))
        if name == "browser_evaluate":
            page = {"stage": self.stage, "errors": self.errors, "terms": self.terms and self.stage == "email", "ticked": self.ticked,
                    "url": f"https://ford.fa.oraclecloud.com/{self.stage}"}
            return _result(json.dumps(page))
        control = arguments["selector"].split('"')[1]
        if name == "browser_type":
            self.fields[control] = arguments["text"]
        elif name == "browser_click":
            self.click(control)
        return _result("done")

    def click(self, control: str) -> None:
        if control == "apply":
            self.stage = "email"
        elif control == "terms":
            self.ticked = True
        elif control == "go" and self.stage == "email":
            if self.terms and not self.ticked:
                self.errors = "Accept the terms."
            else:
                self.stage = "verify"
        elif control == "go" and self.stage == "verify":
            self.stage = "form" if self.fields.get("code") == self.code else "verify"
            self.errors = "" if self.stage == "form" else f"Wrong code {self.fields.get('code')}"


def reader(*codes: str) -> tuple[Any, list[str]]:
    asked: list[str] = []
    left = list(codes)

    async def read(vendor: str, tried: set[str]) -> str:
        asked.append(vendor)
        return left.pop(0) if left else ""

    return read, asked


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aihawk.signin.PAGE_POLL_S", 0.0)
    monkeypatch.setattr("aihawk.signin.PAGE_WAIT_S", 0.05)


def run(page: FakeOracle, account: Account) -> SignIn:
    return asyncio.run(oracle(page, account))


def test_the_email_the_terms_and_the_mailed_code_reach_the_form() -> None:
    read, asked = reader("424242")
    page = FakeOracle()
    done = run(page, Account(EMAIL, "", known=False, read_code=read, accept_terms=True))
    assert done.reached and not done.reason
    assert page.fields == {"email": EMAIL, "code": "424242"}
    assert page.ticked and asked == ["oracle"]


def test_with_no_leave_to_accept_the_terms_it_stops_for_the_person_and_types_nothing() -> None:
    page = FakeOracle()
    done = run(page, Account(EMAIL, "", known=False, read_code=reader("424242")[0]))
    assert (done.reached, done.reason) == (False, TERMS)
    assert "accept_site_terms" in done.summary
    assert page.fields == {} and not page.ticked


def test_a_site_with_no_terms_box_needs_no_leave() -> None:
    page = FakeOracle(terms=False)
    done = run(page, Account(EMAIL, "", known=False, read_code=reader("424242")[0]))
    assert done.reached


def test_an_old_code_is_followed_by_the_next_and_no_code_stops() -> None:
    read, asked = reader("111111", "424242")
    assert run(FakeOracle(), Account(EMAIL, "", known=False, read_code=read, accept_terms=True)).reached
    assert asked == ["oracle", "oracle"]
    none = run(FakeOracle(), Account(EMAIL, "", known=False, read_code=reader()[0], accept_terms=True))
    assert none.reason == NO_CODE
    unread = run(FakeOracle(), Account(EMAIL, "", known=False, read_code=None, accept_terms=True))
    assert unread.reason == NO_CODE and "no mailbox" in unread.summary


def test_a_signed_out_mailbox_is_said_so() -> None:
    async def signed_out(vendor: str, tried: set[str]) -> str:
        raise MailboxSignedOut

    done = run(FakeOracle(), Account(EMAIL, "", known=False, read_code=signed_out, accept_terms=True))
    assert done.reason == MAILBOX_SIGNED_OUT


def test_a_page_it_does_not_know_is_left_for_the_model() -> None:
    done = run(FakeOracle(stage="unknown"), Account(EMAIL, "", known=False, accept_terms=True))
    assert not done.reached and not done.reason and "does not know" in done.summary


def test_only_oracle_hosts_are_read_for_oracle() -> None:
    assert asyncio.run(is_oracle(FakeOracle(), "workday")) is None
    assert asyncio.run(is_oracle(FakeOracle(), "oracle")) is not None


@pytest.mark.browser
def test_the_local_oracle_is_gone_through_by_code_in_a_real_browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aihawk.apply import _open_browser, _server

    monkeypatch.setenv("AIHAWK_TEST_CODE", "424242")
    monkeypatch.setattr("aihawk.signin.PAGE_WAIT_S", 10.0)
    monkeypatch.setattr("aihawk.signin.PAGE_POLL_S", 0.3)
    site = load_script("tests/sites", "oracle_local")
    server = ThreadingHTTPServer(("127.0.0.1", 0), site.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    read, asked = reader("424242")

    async def go() -> SignIn:
        async with _server(tmp_path, tmp_path / "browser") as (session, _):
            await _open_browser(session, tmp_path / "profile")
            try:
                await session.call_tool("browser_navigate", {"url": f"{base}{site.JOB_PATH}"})
                page = await is_oracle(session, "oracle")
                assert page is not None and page["stage"] == "posting"
                return await oracle(session, Account(EMAIL, "", known=False, read_code=read, accept_terms=True), page)
            finally:
                await session.call_tool("browser_close", {})

    try:
        done = asyncio.run(go())
        assert done.reached, done.summary
        assert site.STATE["email"] == EMAIL and site.STATE["terms"] and site.STATE["verified"]
        assert site.STATE["honeypot"] == "" and asked == ["oracle"]
    finally:
        server.shutdown()
