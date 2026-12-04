"""Email the check result through Gmail SMTP.

Credentials and recipients come from the environment (or a local ``.env``
file), never from the trip file, so the repository can be public:

* ``FLIGHTWATCH_SMTP_USER``      Gmail address that sends the email
* ``FLIGHTWATCH_SMTP_PASSWORD``  Gmail app password (not the account password)
* ``FLIGHTWATCH_EMAIL_TO``       comma-separated recipients
"""

from __future__ import annotations

import os
import smtplib
from collections.abc import Callable
from datetime import date
from email.message import EmailMessage
from pathlib import Path

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465  # SSL


class NotifyConfigError(RuntimeError):
    pass


def load_dotenv(path: str | Path = ".env") -> None:
    """Load KEY=VALUE lines into os.environ (existing variables win)."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def settings() -> tuple[str, str, list[str]]:
    user = os.environ.get("FLIGHTWATCH_SMTP_USER", "")
    password = os.environ.get("FLIGHTWATCH_SMTP_PASSWORD", "").replace(" ", "")
    to = [a.strip() for a in os.environ.get("FLIGHTWATCH_EMAIL_TO", "").split(",") if a.strip()]
    missing = [n for n, v in (("FLIGHTWATCH_SMTP_USER", user), ("FLIGHTWATCH_SMTP_PASSWORD", password),
                              ("FLIGHTWATCH_EMAIL_TO", to)) if not v]
    if missing:
        raise NotifyConfigError(f"missing environment variables: {', '.join(missing)}")
    return user, password, to


def should_send(changes, today: date, weekly_day: str | None) -> bool:
    """Send on any alert, and on the weekly summary day even without changes."""
    if any(c.severity == "alert" for c in changes):
        return True
    return bool(weekly_day) and today.strftime("%A").lower() == weekly_day.lower()


def subject(trip_name: str, changes, best_cost: int | None) -> str:
    n = sum(c.severity == "alert" for c in changes)
    best = f"best ${best_cost}" if best_cost is not None else "no plan"
    what = f"{n} change{'s' if n != 1 else ''}" if n else "weekly summary"
    return f"flightwatch · {trip_name} · {best} · {what}"


def build_message(sender: str, to: list[str], subj: str, text: str, html: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subj
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg


def send(msg: EmailMessage, user: str, password: str,
         smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP_SSL) -> None:
    with smtp_factory(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)
