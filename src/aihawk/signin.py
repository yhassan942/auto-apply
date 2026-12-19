"""A Workday account signed in to, or made, by code before the form's model starts: no model turn, no token.

A model reaching a Workday form spent its turns on the way in: Apply Manually, Sign in with email, the sign-in form, Create
Account, the code mailed to verify the address. Each of those pages has fixed `data-automation-id` values (plugins/workday.md),
so the way in is a short script: some ten browser calls where the model took dozens of turns.

The script reads which page is showing, does that page's one thing, and waits for the next. It stops, with the form for the
model, on the first step of the application ("My Information" and after). It ends the application as blocked, and never
guesses, where the person is needed: a password Workday refuses (never tried twice: a few wrong ones lock the account, the
person's only way back to that company), a code that never came. Any page it does not know is left as it is, for the model to
go on from, as before.

The code a site mails is read in a second browser, opened on a copy of the person's profile and its mailbox sign-in, so the
form's page is never left: going back to it would mean signing in again, and Workday mails a new code each time.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shutil
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

# The pages of the way in, by the control only that page shows; "form" is the application's own steps.
STAGE = r"""(() => {
  const one = (name) => document.querySelector(`[data-automation-id="${name}"]`);
  const shown = (el) => !!el && !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  // The page's errors, and those shown beside a field it marks invalid (a password it refuses says so only there).
  const beside = Array.from(document.querySelectorAll('[aria-invalid="true"]')).filter(shown)
    .flatMap((el) => (el.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean).map((id) => document.getElementById(id)));
  const errors = Array.from(new Set([...document.querySelectorAll('[data-automation-id="errorMessage"], [role="alert"]'), ...beside]))
    .filter(shown).map((el) => el.innerText.trim()).filter(Boolean).join(' | ').slice(0, 400);
  const checked = !!(one('createAccountCheckbox') && one('createAccountCheckbox').checked);
  // Some sites' Create Account form has no terms box (eBay's, recorded on 2026-12-05).
  const box = !!one('createAccountCheckbox');
  let stage = 'unknown';
  if (shown(one('verificationCode'))) stage = 'verify';
  else if (shown(one('createAccountSubmitButton'))) stage = 'create';
  else if (shown(one('signInSubmitButton'))) stage = 'email';
  else if (shown(one('SignInWithEmailButton'))) stage = 'options';
  else if (shown(one('applyManually'))) stage = 'start';
  else if (shown(one('bottom-navigation-next-button')) || shown(one('pageFooterNextButton'))) stage = 'form';
  else if (shown(one('adventureButton'))) stage = 'posting';
  return {stage, errors, checked, box, url: location.href};
})()"""
WAY_IN = ("posting", "start", "options", "email", "create", "verify")

# The longest a page is waited for after a click, and how often it is read meanwhile.
PAGE_WAIT_S = 20.0
PAGE_POLL_S = 0.5
# How long a Workday page is waited for when the browser lands on it: the app draws its page after the address loads.
FIRST_WAIT_S = 15.0
# The most pages the way in may go through: start, options, sign in, create, verify, a second code and some to spare.
MOST_PAGES = 14
# The most codes tried on one form: a second when the first was an older message's.
MOST_CODES = 2

# What a blocked way in ends with, as apply.py's reasons: the person signs in or reads the mail themselves.
LOGIN = "login"
NO_CODE = "no_code"
MAILBOX_SIGNED_OUT = "mailbox_signed_out"
MAILBOX_SIGNED_OUT_WORDS = "The mailbox is not signed in."

# Words in Workday's error that say there is no account for the email, or that one exists already.
NO_ACCOUNT = re.compile(r"does not exist|no account|not registered|create an account", re.IGNORECASE)
# A sign-in Workday refuses until the address is verified by the link it mailed (Accenture's, 2026-12-19): the password was right.
UNVERIFIED = re.compile(r"verify your (account|email)|not (been )?verified|request a verification email", re.IGNORECASE)
EXISTS = re.compile(r"already exists|already registered|already in use|sign in instead", re.IGNORECASE)

# Reads the code a site mailed: the vendor whose mail it is, and the codes already tried; "" when none came. With link=True it
# reads the confirmation link instead, one on `host`'s site or one whose words say it confirms.
CodeReader = Callable[..., Awaitable[str]]


class MailboxSignedOut(Exception):
    """The mailbox sent its browser to a sign-in page: the person signs in to it once, and the application is sent again."""


@dataclass(frozen=True)
class SignIn:
    """How the way in went: on the form (reached), stopped for the person (reason), or neither, a page left for the model."""

    reached: bool
    made_account: bool = False
    reason: str = ""
    summary: str = ""
    steps: int = 0


@dataclass(frozen=True)
class Account:
    """What signing in needs: the candidate's email, the account password from the answers, whether this site has an account of
    theirs already, and how to read a code the site mails."""

    email: str
    password: str
    known: bool
    read_code: CodeReader | None = None
    # Whether the person lets AIHawk accept a site's applicant terms for them (accept_site_terms): Oracle's way in asks it.
    accept_terms: bool = False


async def _page(session: Any) -> dict[str, Any]:
    result = await session.call_tool("browser_evaluate", {"expression": STAGE})
    text = "".join(getattr(part, "text", "") for part in getattr(result, "content", []) or [])
    try:
        page = json.loads(text) if not getattr(result, "isError", False) else {}
    except ValueError:
        page = {}
    return page if isinstance(page, dict) and page.get("stage") else {"stage": "unknown", "errors": "", "checked": False, "url": ""}


async def _next(session: Any, before: dict[str, Any]) -> dict[str, Any]:
    """The page once it differs from `before` (another page, a new error), or as it is when PAGE_WAIT_S is over. A page that
    shows none of the way in's controls is one still drawing, waited past: once an account is made, Workday goes on by itself
    to the form's first step, through a blank page and sometimes its sign-in page."""
    deadline = time.monotonic() + PAGE_WAIT_S
    while True:
        page = await _page(session)
        moved = (page["stage"], page.get("errors"), page.get("url")) != (before["stage"], before.get("errors"), before.get("url"))
        if (moved and page["stage"] != "unknown") or time.monotonic() >= deadline:
            return page
        await asyncio.sleep(PAGE_POLL_S)


async def _first(session: Any, wait_s: float) -> dict[str, Any]:
    """The page the browser landed on, given `wait_s` to draw a page of the way in."""
    deadline = time.monotonic() + wait_s
    while True:
        page = await _page(session)
        if page["stage"] != "unknown" or time.monotonic() >= deadline:
            return page
        await asyncio.sleep(PAGE_POLL_S)


def _control(name: str) -> str:
    return f'[data-automation-id="{name}"]'


def _covering(name: str) -> str:
    """The clear layer Workday lays over some buttons (Create Account, Sign In): a click_filter beside the button, which holds
    the click, while the button under it is hidden from the page (aria-hidden). Seen on Accenture's site on 2026-12-19."""
    return f'div:has(> {_control(name)}) > {_control("click_filter")}'


def _has_cover(name: str) -> str:
    return f"!!document.querySelector('{_covering(name)}')"


def _script_click(selector: str) -> str:
    """A click by the page's own script, when the browser's click is refused."""
    return f"(() => {{ const el = document.querySelector('{selector}'); if (!el) return false; el.click(); return true; }})()"


async def is_workday(session: Any, vendor: str) -> dict[str, Any] | None:
    """The page, when it is a Workday page of the way in or Workday's form: on a Workday host it is given time to draw. None
    on any other page."""
    page = await _first(session, FIRST_WAIT_S if vendor == "workday" else 0.0)
    if page["stage"] in WAY_IN or (vendor == "workday" and page["stage"] == "form"):
        return page
    return None


async def workday(session: Any, account: Account, page: dict[str, Any] | None = None) -> SignIn:
    """Through Workday's way in to the form's first step: signed in when the site has an account of the candidate's, made when
    it has none. See the module's docstring for where it stops."""
    page = page or await _page(session)
    want_create = not account.known
    signed, created, made = False, False, False
    # Set once the link Workday mailed was opened: followed at most once per form.
    linked = False
    # Set when the create form was just sent: the next page says whether the account was made.
    sent_create = False
    tried: set[str] = set()
    steps = 0

    async def act(name: str, arguments: dict[str, Any]) -> bool:
        nonlocal steps
        steps += 1
        return not getattr(await session.call_tool(name, arguments), "isError", True)

    async def evaluate(expression: str) -> str:
        result = await session.call_tool("browser_evaluate", {"expression": expression})
        return "".join(getattr(part, "text", "") for part in getattr(result, "content", []) or [])

    async def press(control: str) -> bool:
        """A button clicked: its clear layer when Workday lays one over it (the button itself is hidden then and takes no
        click), else the button; by the page's script when the browser's click was refused."""
        selector = _covering(control) if "true" in await evaluate(_has_cover(control)) else _control(control)
        if await act("browser_click", {"selector": selector}):
            return True
        return "true" in await evaluate(_script_click(selector))

    def stop(reason: str, summary: str) -> SignIn:
        return SignIn(False, made, reason, summary, steps)

    for _ in range(MOST_PAGES):
        stage, errors = page["stage"], page.get("errors", "")
        if sent_create:
            sent_create = False
            # Made when Workday moves on with no error: to the code it mailed, to its sign-in page, or straight to the form.
            made = made or (stage in ("verify", "form", "email", "options") and not errors)
        if stage == "form":
            return SignIn(True, made, steps=steps)
        if stage == "posting":
            await press("adventureButton")
        elif stage == "start":
            await press("applyManually")
        elif stage == "options":
            await press("SignInWithEmailButton")
        elif stage == "email" and signed and UNVERIFIED.search(errors) and not linked:
            # The account is there and the password right, but Workday wants the address verified by the link it mailed:
            # the link is read and opened in the mailbox's own browser, and the sign-in done again on the form's page.
            linked = True
            if account.read_code is None:
                return stop(NO_CODE, f"Workday asked to verify {account.email} by a link it mailed, and no mailbox is set up to read it.")
            try:
                link = await account.read_code("workday", set(), link=True, host=urlsplit(page.get("url", "")).hostname or "", open_link=True)
            except MailboxSignedOut:
                return stop(MAILBOX_SIGNED_OUT, MAILBOX_SIGNED_OUT_WORDS)
            if not link:
                return stop(NO_CODE, f"Workday asked to verify {account.email} by a link, and none came to the mailbox.")
            # Opened in the mailbox's browser: the form's page is still on the sign-in form, signed in to again now.
            signed = False
            continue
        elif stage == "email":
            if signed and NO_ACCOUNT.search(errors) and not created:
                want_create = True
            elif signed:
                return stop(LOGIN, f"Workday refused the sign-in for {account.email}: {errors or 'no reason shown'}. The password was not "
                            "tried again, since a few wrong ones lock the account: sign in yourself, or reset the password to the "
                            "account_password from your answers.")
            if want_create and not created:
                await press("createAccountLink")
            else:
                await act("browser_type", {"selector": _control("email"), "text": account.email})
                await act("browser_type", {"selector": _control("password"), "text": account.password})
                await press("signInSubmitButton")
                signed = True
        elif stage == "create":
            if created:
                if EXISTS.search(errors) and not signed:
                    # An account made before AIHawk knew of it: signed in to with the account password, once.
                    want_create = False
                    await press("signInLink")
                else:
                    return stop(LOGIN, f"Workday did not make the account for {account.email}: {errors or 'no reason shown'}.")
            else:
                await act("browser_type", {"selector": _control("email"), "text": account.email})
                await act("browser_type", {"selector": _control("password"), "text": account.password})
                await act("browser_type", {"selector": _control("verifyPassword"), "text": account.password})
                if page.get("box", True) and not page.get("checked"):
                    await act("browser_click", {"selector": _control("createAccountCheckbox")})
                await press("createAccountSubmitButton")
                created = sent_create = True
        elif stage == "verify":
            if len(tried) >= MOST_CODES or account.read_code is None:
                why = "the code it mailed was refused" if tried else "no mailbox is set up to read the code it mailed"
                return stop(NO_CODE, f"Workday asked to verify {account.email} and {why}.")
            try:
                code = await account.read_code("workday", tried)
            except MailboxSignedOut:
                return stop(MAILBOX_SIGNED_OUT, MAILBOX_SIGNED_OUT_WORDS)
            if not code:
                return stop(NO_CODE, f"Workday asked to verify {account.email} with a code, and none came to the mailbox.")
            tried.add(code)
            await act("browser_type", {"selector": _control("verificationCode"), "text": code})
            await press("verifyButton")
        else:
            # A page of its own: the model goes on from it, told nothing of what was done (the account, if any, is kept).
            return SignIn(False, made, steps=steps, summary=f"the way in stopped at a page it does not know: {page.get('url', '')}")
        page = await _next(session, page)
    return SignIn(False, made, steps=steps, summary="the way in went through too many pages")


# --- Oracle Recruiting Cloud

# Oracle's way in has no password: an email address and its applicant terms, then a code it mails to that address. The pages
# are told apart by what they show, read on Ford's site on 2026-12-18. Its email page holds a hidden "honey-pot" field that
# only a robot fills: it is never touched. A control is found by its words and marked (data-aihawk), then clicked by that mark.
ORACLE_STAGE = r"""(() => {
  const shown = (el) => !!el && !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const all = (selector) => Array.from(document.querySelectorAll(selector)).filter(shown);
  const words = (el) => (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().toLowerCase();
  const mark = (el, name) => { document.querySelectorAll(`[data-aihawk="${name}"]`).forEach((old) => old.removeAttribute('data-aihawk')); if (el) el.setAttribute('data-aihawk', name); return !!el; };
  const button = (re) => all('button, [role=button], a.button').find((el) => re.test(words(el)));
  const errors = all('.input-row__error, [role=alert], .error-message, .notification--error').map((el) => el.innerText.trim()).filter(Boolean).join(' | ').slice(0, 400);
  const email = all('input[name="primary-email"], input[type=email]').find((el) => !/honey/i.test(el.name + el.id));
  const codes = all('input[autocomplete="one-time-code"], input[id^="pin-code"], input[name^="pin"], input[aria-label*="code" i], input[id*="verification" i]');
  let stage = 'unknown';
  if (codes.length) {
    stage = 'verify';
    mark(codes[0], 'code');
    mark(button(/^(verify|submit|next|continue|confirm)/), 'go');
  } else if (email) {
    stage = 'email';
    mark(email, 'email');
    const terms = all('input[type=checkbox]').find((el) => /accept|terms|agree/i.test((el.closest('label, .input-row') || el).innerText || ''))
      || all('.legal-disclaimer-container input, .legal-disclaimer-container [role=checkbox], .legal-disclaimer-container label')[0];
    mark(terms, 'terms');
    var ticked = !!terms && (terms.checked === true || terms.getAttribute('aria-checked') === 'true');
    mark(button(/^next/), 'go');
  } else if (/\/apply\/(section|[^/]*form)/i.test(location.pathname) || (all('.apply-flow-pagination__button').length && !email)) {
    stage = 'form';
  } else if (button(/^apply( now)?$/)) {
    stage = 'posting';
    mark(button(/^apply( now)?$/), 'apply');
  }
  return {stage, errors, terms: !!document.querySelector('[data-aihawk="terms"]'), ticked: typeof ticked === 'boolean' ? ticked : false,
          codes: codes.length, url: location.href};
})()"""
ORACLE_WAY_IN = ("posting", "email", "verify")
TERMS = "terms"
TERMS_WORDS = (
    "Oracle asks you to accept its applicant terms before you apply, and AIHawk accepts no terms for you unless you say so: "
    "turn on accept_site_terms in Settings, or apply on the site yourself."
)


def _marked(name: str) -> str:
    return f'[data-aihawk="{name}"]'


async def _oracle_page(session: Any) -> dict[str, Any]:
    result = await session.call_tool("browser_evaluate", {"expression": ORACLE_STAGE})
    text = "".join(getattr(part, "text", "") for part in getattr(result, "content", []) or [])
    try:
        page = json.loads(text) if not getattr(result, "isError", False) else {}
    except ValueError:
        page = {}
    return page if isinstance(page, dict) and page.get("stage") else {"stage": "unknown", "errors": "", "url": ""}


async def is_oracle(session: Any, vendor: str) -> dict[str, Any] | None:
    """The page, when it is one of Oracle's way in: on an Oracle host it is given time to draw. None on any other page."""
    if vendor != "oracle":
        return None
    deadline = time.monotonic() + FIRST_WAIT_S
    while True:
        page = await _oracle_page(session)
        if page["stage"] != "unknown" or time.monotonic() >= deadline:
            return page if page["stage"] in ORACLE_WAY_IN else None
        await asyncio.sleep(PAGE_POLL_S)


async def oracle(session: Any, account: Account, page: dict[str, Any] | None = None) -> SignIn:
    """Through Oracle's way in to the form: Apply, the email and the applicant terms (only with the person's leave), then the
    code Oracle mails. Any page it does not know is left for the model, as Workday's are."""
    page = page or await _oracle_page(session)
    tried: set[str] = set()
    steps = 0
    sent_email = False

    async def act(name: str, arguments: dict[str, Any]) -> bool:
        nonlocal steps
        steps += 1
        return not getattr(await session.call_tool(name, arguments), "isError", True)

    def stop(reason: str, summary: str) -> SignIn:
        return SignIn(False, False, reason, summary, steps)

    for _ in range(MOST_PAGES):
        stage = page["stage"]
        if stage == "form":
            return SignIn(True, steps=steps)
        if stage == "posting":
            await act("browser_click", {"selector": _marked("apply")})
        elif stage == "email":
            if sent_email:
                return SignIn(False, steps=steps, summary=f"Oracle did not take the email: {page.get('errors') or 'no reason shown'}")
            if page.get("terms") and not page.get("ticked"):
                if not account.accept_terms:
                    return stop(TERMS, TERMS_WORDS)
                await act("browser_click", {"selector": _marked("terms")})
            await act("browser_type", {"selector": _marked("email"), "text": account.email})
            await act("browser_click", {"selector": _marked("go")})
            sent_email = True
        elif stage == "verify":
            if len(tried) >= MOST_CODES or account.read_code is None:
                why = "the code it mailed was refused" if tried else "no mailbox is set up to read the code it mailed"
                return stop(NO_CODE, f"Oracle asked to verify {account.email} and {why}.")
            try:
                code = await account.read_code("oracle", tried)
            except MailboxSignedOut:
                return stop(MAILBOX_SIGNED_OUT, MAILBOX_SIGNED_OUT_WORDS)
            if not code:
                return stop(NO_CODE, f"Oracle asked to verify {account.email} with a code, and none came to the mailbox.")
            tried.add(code)
            # A code in boxes of one digit each moves to the next box as it is typed: the whole code goes in the first.
            await act("browser_type", {"selector": _marked("code"), "text": code})
            await act("browser_click", {"selector": _marked("go")})
        else:
            return SignIn(False, steps=steps, summary=f"the way in stopped at a page it does not know: {page.get('url', '')}")
        before = page
        deadline = time.monotonic() + PAGE_WAIT_S
        while True:
            page = await _oracle_page(session)
            moved = (page["stage"], page.get("errors"), page.get("url")) != (before["stage"], before.get("errors"), before.get("url"))
            if (moved and page["stage"] != "unknown") or time.monotonic() >= deadline:
                break
            await asyncio.sleep(PAGE_POLL_S)
    return SignIn(False, steps=steps, summary="the way in went through too many pages")


# --- the code, read in the mailbox in a browser of its own

# The host a signed-in mailbox stays on: anywhere else is its sign-in page.
MAIL_HOSTS = {"gmail": "mail.google.com", "outlook": "outlook.live.com"}
# The mailboxes as the reader opens them: where a search for recent mail goes, by the words searched.
SEARCH = {
    "gmail": lambda words, since="1h": "https://mail.google.com/mail/u/0/#search/" + quote(f"newer_than:{since} {words}", safe=""),
    "outlook": lambda words, since="1h": "https://outlook.live.com/mail/0/",
}
# The words a site's mail is searched by: its sender's domain, else what its message says.
# Workday mails from each company's own address on workday.com (accenture@otp.workday.com, 2026-12-19) or myworkday.com.
SENDERS = {"workday": "{from:workday.com from:myworkday.com}", "oracle": "{oraclecloud.com verification code pin}"}
# How far back a link is looked for: one is mailed when the account is made, and the sign-in that needs it may come later.
LINK_SINCE = "1d"
# Any other site's mail: a recent message that names a code or a confirmation.
ANY_SENDER = "{code verification verify passcode confirm activate}"
# A confirmation link in a message: its address or its words say it verifies, confirms or activates.
CONFIRMS = re.compile(r"verif|confirm|activat|validat", re.IGNORECASE)
# The links of the first message a search shows, opened: Gmail's and Outlook's message bodies.
OPEN_FIRST = {
    "gmail": "(() => { const row = document.querySelector('tr.zA'); if (row) row.click(); return !!row; })()",
    "outlook": "(() => { const row = document.querySelector('[role=option]'); if (row) row.click(); return !!row; })()",
}
# The first message a search shows, for a real click: Gmail often ignores a click its page's own script makes on a row.
FIRST_ROW = {"gmail": "tr.zA", "outlook": "[role=option]"}
# The text of the message opened: a code is often in its body only, not in the line the search shows of it.
BODY = {"gmail": ".a3s", "outlook": '[aria-label="Message body"]'}
LINKS = {
    "gmail": "Array.from(document.querySelectorAll('.a3s a[href]')).map(a => [a.href, (a.innerText || '').trim().slice(0, 60)])",
    "outlook": "Array.from(document.querySelectorAll('[aria-label=\"Message body\"] a[href]')).map(a => [a.href, (a.innerText || '').trim().slice(0, 60)])",
}
# A code: four to eight digits, written within some words after a word that names it.
CODE = re.compile(r"(?:code|verif\w*|passcode|one[- ]time)[^0-9]{0,60}?\b(\d{4,8})\b", re.IGNORECASE | re.DOTALL)
# How long a code is waited for, and how often the mailbox is read again meanwhile.
MAIL_WAIT_S = 150.0
MAIL_POLL_S = 15.0
# One reader at a time: every reader opens the same copy of the profile.
MAIL_LOCK = asyncio.Lock()


async def _open_first(session: Any, provider: str, tool_text: Callable[[Any], str]) -> bool:
    """The newest message the search shows, opened: by a real click on its row, else by the page's script. Whether its body
    is showing."""
    clicked = not getattr(await session.call_tool("browser_click", {"selector": FIRST_ROW[provider]}), "isError", True)
    if not clicked:
        clicked = tool_text(await session.call_tool("browser_evaluate", {"expression": OPEN_FIRST[provider]})).strip() == "true"
    if not clicked:
        return False
    for _ in range(10):
        await asyncio.sleep(1)
        shown = tool_text(await session.call_tool("browser_evaluate", {"expression": f"!!document.querySelector('{BODY[provider]}')"}))
        if shown.strip() == "true":
            return True
    return False


def link_in(links: list[Any], host: str, tried: set[str]) -> str:
    """The confirmation link among a message's links ([address, words] each): one on the site's own domain first, then any whose
    address or words say it confirms; never one tried already; "" when there is none."""
    site = ".".join((host or "").lower().split(".")[-2:])
    found = [(str(pair[0]), str(pair[1])) for pair in links if isinstance(pair, list) and len(pair) == 2 and str(pair[0]).startswith("https://")]
    fresh = [(href, words) for href, words in found if href not in tried]
    ours = [href for href, words in fresh if site and (urlsplit(href).hostname or "").endswith(site) and CONFIRMS.search(href + " " + words)]
    confirming = [href for href, words in fresh if CONFIRMS.search(href + " " + words)]
    return next(iter(ours or confirming), "")


def codes_in(text: str) -> list[str]:
    """The codes a mailbox's page shows, the newest message first as the page lists it."""
    return [match.group(1) for match in CODE.finditer(text)]


def mailbox_reader(profile: Path, copy: Path, home: Path, provider: str) -> CodeReader | None:
    """A reader of codes in the person's mailbox (gmail or outlook), in a browser of its own on a copy of `profile`; None for
    any other mailbox."""
    if provider not in SEARCH:
        return None

    async def read(vendor: str, tried: set[str], link: bool = False, host: str = "", open_link: bool = False) -> str:
        # open_link: the link found is opened here, in the mailbox's own browser, not in the form's: a form's page that is
        # left asks the person to confirm leaving it, and stops there.
        # Imported here: apply.py imports this module, and the browser server is its.
        from aihawk.apply import _address_now, _open_browser, _server, tool_text

        url = SEARCH[provider](SENDERS.get(vendor, ANY_SENDER), LINK_SINCE if link else "1h")
        async with MAIL_LOCK:
            shutil.rmtree(copy, ignore_errors=True)
            if profile.is_dir():
                shutil.copytree(profile, copy, ignore=shutil.ignore_patterns(*PROFILE_SKIPPED), dirs_exist_ok=True)
            async with _server(home, home) as (session, _):
                await _open_browser(session, copy)
                try:
                    deadline = time.monotonic() + MAIL_WAIT_S
                    while True:
                        await session.call_tool("browser_navigate", {"url": url})
                        await asyncio.sleep(3)
                        if urlsplit(await _address_now(session)).hostname != MAIL_HOSTS[provider]:
                            raise MailboxSignedOut(provider)
                        if not link:
                            # A code the search's own lines show: no message opened.
                            text = tool_text(await session.call_tool("browser_read_text", {"selector": "body"}))
                            fresh = [code for code in codes_in(text) if code not in tried]
                            if fresh:
                                return fresh[0]
                        if await _open_first(session, provider, tool_text):
                            if link:
                                with contextlib.suppress(ValueError):
                                    links = json.loads(tool_text(await session.call_tool("browser_evaluate", {"expression": LINKS[provider]})))
                                    if isinstance(links, list) and (found := link_in(links, host, tried)):
                                        if open_link:
                                            await session.call_tool("browser_navigate", {"url": found})
                                            await asyncio.sleep(5)
                                        return found
                            else:
                                body = tool_text(await session.call_tool("browser_read_text", {"selector": BODY[provider]}))
                                fresh = [code for code in codes_in(body) if code not in tried]
                                if fresh:
                                    return fresh[0]
                        if time.monotonic() >= deadline:
                            return ""
                        await asyncio.sleep(MAIL_POLL_S)
                finally:
                    await session.call_tool("browser_close", {})

    return read


# What a profile's copy leaves out: what one browser holds while it runs, and caches.
PROFILE_SKIPPED = ("parent.lock", "lock", ".parentlock", "cache2", "startupCache", "crashes", "minidumps")
