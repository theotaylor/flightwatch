from datetime import date
from pathlib import Path
from typing import ClassVar

import pytest

from flightwatch import cli, notify
from flightwatch.config import load_trip
from flightwatch.history import Change, History
from flightwatch.store import Store

TRIP = Path(__file__).parents[1] / "trips" / "mexico-2027.yaml"
ALERT = Change("best_drop", "alert", "Best plan is $50 cheaper")
NOTE = Change("best_rise", "info", "Best plan is $30 more expensive")
MONDAY, TUESDAY = date(2026, 12, 7), date(2026, 12, 8)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("FLIGHTWATCH_SMTP_USER", "sender@example.com")
    monkeypatch.setenv("FLIGHTWATCH_SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("FLIGHTWATCH_EMAIL_TO", "a@example.com, b@example.com")


def test_should_send_on_alert_or_weekly_day():
    assert notify.should_send([ALERT], TUESDAY, "Monday")
    assert not notify.should_send([NOTE], TUESDAY, "Monday")
    assert notify.should_send([], MONDAY, "monday")
    assert not notify.should_send([], MONDAY, None)


def test_settings_strip_app_password_spaces(env):
    _user, password, to = notify.settings()
    assert password == "abcdefghijklmnop"
    assert to == ["a@example.com", "b@example.com"]


def test_settings_report_missing(monkeypatch):
    for k in ("FLIGHTWATCH_SMTP_USER", "FLIGHTWATCH_SMTP_PASSWORD", "FLIGHTWATCH_EMAIL_TO"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(notify.NotifyConfigError, match="FLIGHTWATCH_SMTP_PASSWORD"):
        notify.settings()


def test_message_has_text_and_html():
    msg = notify.build_message("s@example.com", ["a@example.com"], "subj", "plain", "<b>html</b>")
    types = [p.get_content_type() for p in msg.iter_parts()]
    assert types == ["text/plain", "text/html"]
    assert msg["To"] == "a@example.com"


def test_subject_counts_alerts():
    assert notify.subject("Trip", [ALERT, NOTE], 1798) == "flightwatch · Trip · best $1798 · 1 change"
    assert notify.subject("Trip", [], None) == "flightwatch · Trip · no plan · weekly summary"


class FakeSMTP:
    sent: ClassVar[list] = []

    def __init__(self, host, port, timeout):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        self.user = user

    def send_message(self, msg):
        FakeSMTP.sent.append((self.host, self.port, self.user, msg["Subject"]))


def test_send_uses_gmail_ssl():
    msg = notify.build_message("s@example.com", ["a@example.com"], "subj", "t", "<p>h</p>")
    notify.send(msg, "s@example.com", "pw", smtp_factory=FakeSMTP)
    assert FakeSMTP.sent[-1] == ("smtp.gmail.com", 465, "s@example.com", "subj")


def test_load_dotenv_does_not_override(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# comment\nFLIGHTWATCH_X='from file'\nFLIGHTWATCH_Y=keep\n")
    monkeypatch.setenv("FLIGHTWATCH_Y", "from env")
    monkeypatch.delenv("FLIGHTWATCH_X", raising=False)
    notify.load_dotenv(f)
    import os
    assert os.environ["FLIGHTWATCH_X"] == "from file"
    assert os.environ["FLIGHTWATCH_Y"] == "from env"


def test_failed_email_does_not_save_the_run(tmp_path, env, monkeypatch):
    db = tmp_path / "t.sqlite"

    def boom(*a, **k):
        raise OSError("smtp down")

    monkeypatch.setattr(notify, "send", boom)
    with pytest.raises(OSError):
        cli.main(["check", str(TRIP), "--db", str(db), "--email-always"])
    store = Store(db)
    assert History(store).last_run(load_trip(TRIP)) is None
    store.close()


def test_html_report_written(tmp_path, monkeypatch):
    out = tmp_path / "r.html"
    cli.main(["check", str(TRIP), "--db", str(tmp_path / "t.sqlite"), "--html", str(out), "--no-save"])
    html = out.read_text()
    assert html.startswith("<!doctype html>") and "First check" in html
