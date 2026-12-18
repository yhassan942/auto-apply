"""A local copy of Oracle Recruiting Cloud's way in, for trying the Oracle script (signin.oracle) in a real browser.

    python tests/sites/oracle_local.py                  # serves http://127.0.0.1:8766

The email page carries what was read on Ford's Oracle site on 2026-12-18: an email input named `primary-email`, a hidden
robots-only input named `honey-pot`, the applicant terms box inside `.legal-disclaimer-container`, and a NEXT button. The code
page after it is not read from a real site: six boxes of one digit each (`pin-code-1` to `pin-code-6`) that move on as a digit
is typed, and a VERIFY button. The form after the code is a bare page with Oracle's pagination buttons.

AIHAWK_TEST_CODE fixes the code; STATE says what was sent, and whether the robots-only field was ever filled.
"""

from __future__ import annotations

import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST, PORT = "127.0.0.1", 8766
JOB_PATH = "/hcmUI/CandidateExperience/en/sites/CX_1/job/72609"
STATE: dict[str, object] = {"email": "", "terms": False, "honeypot": "", "codes": [], "verified": False}

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title></head><body>{body}</body></html>"""

POSTING = """<h1>Full Stack Software Engineer</h1>
<button class="button job-details__apply-button" onclick="location.href=location.pathname + '/apply/email'">Apply Now</button>"""

EMAIL = """<h1>Get started by using your email or phone number</h1>
<form method="post" action="{path}">
  <div class="input-row"><label class="input-row__label input-row__label--required" for="primary-email-1">Email Address</label>
    <input class="input-row__control" type="email" id="primary-email-1" name="primary-email"></div>
  <div class="input-row" style="position:absolute;left:-9999px"><label for="honey-pot-0">honeypot</label>
    <input class="input-row__control" type="text" id="honey-pot-0" name="honey-pot"></div>
  <label class="input-row legal-disclaimer-container"><input type="checkbox" name="terms" value="yes">
    I understand and accept the terms of the <a href="#">Applicant Privacy Policy</a></label>
  {error}
  <button type="button" class="button apply-flow-pagination__button">CANCEL</button>
  <button type="submit" class="button apply-flow-pagination__button theme-color-1">NEXT</button>
</form>"""

PIN = """<h1>Confirm your identity</h1><p>Enter the code we sent to {email}.</p>
<form method="post" action="{path}" id="pin">
  {boxes}
  <input type="hidden" name="code" id="code">
  {error}
  <button type="submit" class="button">VERIFY</button>
</form>
<script>
  const boxes = Array.from(document.querySelectorAll('input[id^="pin-code"]'));
  boxes.forEach((box, at) => box.addEventListener('input', () => {{
    const digits = box.value.replace(/\\D/g, '');
    box.value = digits.slice(0, 1);
    // A code typed or pasted into one box spreads over the next ones, as Oracle's boxes do.
    digits.slice(1).split('').forEach((digit, more) => {{ if (boxes[at + 1 + more]) boxes[at + 1 + more].value = digit; }});
    const next = boxes[Math.min(at + digits.length, boxes.length - 1)];
    if (next) next.focus();
  }}));
  document.getElementById('pin').addEventListener('submit', () => {{
    document.getElementById('code').value = boxes.map((box) => box.value).join('');
  }});
</script>"""

FORM = """<h1>Contact Information</h1><input name="first-name">
<div class="apply-flow-pagination"><button class="button apply-flow-pagination__button">NEXT</button></div>"""


def code() -> str:
    return os.environ.get("AIHAWK_TEST_CODE", "424242")


class Handler(BaseHTTPRequestHandler):
    server_version = "OracleLocal/1"

    def log_message(self, format: str, *args: object) -> None:
        pass

    def reply(self, title: str, body: str) -> None:
        data = PAGE.format(title=title, body=body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, where: str) -> None:
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path == JOB_PATH:
            self.reply("Full Stack Software Engineer", POSTING)
        elif path == JOB_PATH + "/apply/email":
            self.reply("Apply", EMAIL.format(path=path, error=""))
        elif path == JOB_PATH + "/apply/pin":
            boxes = "".join(f'<input id="pin-code-{n}" maxlength="6" inputmode="numeric" size="1">' for n in range(1, 7))
            self.reply("Confirm", PIN.format(path=path, email=STATE["email"], boxes=boxes, error=""))
        elif path == JOB_PATH + "/apply/section/1":
            self.reply("Apply", FORM)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        fields = {name: values[0] for name, values in urllib.parse.parse_qs(self.rfile.read(length).decode(), keep_blank_values=True).items()}
        if path == JOB_PATH + "/apply/email":
            STATE["honeypot"] = fields.get("honey-pot", "") or str(STATE["honeypot"])
            if fields.get("terms") != "yes" or not fields.get("primary-email"):
                error = '<p class="input-row__error" role="alert">Accept the terms and enter your email.</p>'
                self.reply("Apply", EMAIL.format(path=path, error=error))
                return
            STATE["email"], STATE["terms"] = fields["primary-email"], True
            self.redirect(JOB_PATH + "/apply/pin")
        elif path == JOB_PATH + "/apply/pin":
            STATE["codes"].append(fields.get("code", ""))  # type: ignore[union-attr]
            if fields.get("code") == code():
                STATE["verified"] = True
                self.redirect(JOB_PATH + "/apply/section/1")
            else:
                self.redirect(JOB_PATH + "/apply/pin")
        else:
            self.send_error(404)


if __name__ == "__main__":
    print(f"open http://{HOST}:{PORT}{JOB_PATH}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
