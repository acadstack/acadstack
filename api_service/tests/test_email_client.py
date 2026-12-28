"""Tests for the email queue. No email is sent: the function that talks to the
mail server is replaced, or the mail server is a local one that never replies."""

import asyncio
import smtplib
import socket
import threading
import time

import pytest

import acadstack_app
import common as C
from email_client import Emailer


@pytest.fixture
def stuck_mail_server(monkeypatch):
    """A mail server that answers nothing until the returned event is set.
    Yields (event, the subjects whose sending has started)."""
    release, started = threading.Event(), []

    def send(self, is_fake, sender, password, host, port, to, subject, *rest):
        started.append(subject)
        release.wait(20)
    monkeypatch.setattr(Emailer, "_send_mail", send)
    yield release, started
    release.set()


async def test_a_full_email_queue_does_not_hold_up_requests(client, stuck_mail_server):
    async def queue_emails():
        for i in range(1100):
            C.emailer.send_mail("x@example.com", f"s{i}", "b")

    release, _ = stuck_mail_server
    # Without this, a blocked event loop would hang the test until the emails go.
    timer = threading.Timer(3, release.set)
    timer.start()
    sending = asyncio.create_task(queue_emails())
    res = await client.get("/acadstack/current_user")
    timer.cancel()
    assert res.status_code == 200
    assert not release.is_set(), "The request waited until the emails were sent"
    await sending


async def test_a_backlog_does_not_delay_sign_in_emails(client, stuck_mail_server):
    release, started = stuck_mail_server
    for i in range(50):
        C.emailer.send_mail("x@example.com", f"s{i}", "b")
    C.emailer.send_mail("x@example.com", "code", "b", urgent=True)
    for _ in range(100):
        if "code" in started:
            break
        await asyncio.sleep(0.02)
    assert "code" in started and len(started) < 50


async def test_sent_emails_leave_the_queue(client, stuck_mail_server):
    release, _ = stuck_mail_server
    C.emailer.send_mail("x@example.com", "s", "b")
    assert len(C.emailer.pending_tasks) == 1
    release.set()
    for _ in range(100):
        if not C.emailer.pending_tasks:
            break
        await asyncio.sleep(0.02)
    assert not C.emailer.pending_tasks


@pytest.fixture
def silent_mail_server(monkeypatch):
    """Points the emailer at a server that accepts connections but never replies."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        for k, v in (("dryrun", False), ("host", "127.0.0.1"), ("port", server.getsockname()[1])):
            monkeypatch.setitem(C.emailer.config, k, v)
        yield


def test_a_mail_server_that_never_replies_does_not_hold_a_thread(app, silent_mail_server,
                                                                 monkeypatch):
    assert 0 < Emailer.SMTP_TIMEOUT <= 60
    monkeypatch.setattr(Emailer, "SMTP_TIMEOUT", 0.2)
    failed = []
    start = time.monotonic()
    C.emailer.send_mail("x@example.com", "s", "b", use_executor=False,
                        on_failure=lambda: failed.append(True))
    assert time.monotonic() - start < 5 and failed == [True]


def test_on_failure_is_not_called_for_a_sent_email(app):
    failed = []
    C.emailer.send_mail("x@example.com", "s", "b", use_executor=False,
                        on_failure=lambda: failed.append(True))
    assert failed == []


@pytest.mark.parametrize("value, dry_run", [
    (None, False), ("", False), ("false", False), ("False", False), ("0", False),
    ("no", False), ("off", False), ("true", True), ("1", True), ("yes", True),
    ("flase", True)])  # when in doubt, no email is sent
def test_dry_run_setting(monkeypatch, value, dry_run):
    if value is None:
        monkeypatch.delenv("EMAIL_DRYRUN", raising=False)
    else:
        monkeypatch.setenv("EMAIL_DRYRUN", value)
    assert acadstack_app._load_config_from_env()["email"]["dryrun"] is dry_run


@pytest.mark.parametrize("sender, shown", [
    ("noreply@example.edu", "noreply@example.edu"), ("", "user@example.com"),
    (None, "user@example.com")])
def test_sender_address(monkeypatch, sender, shown):
    """Some mail services log in with a name that is not an email address."""
    monkeypatch.setenv("EMAIL_USER", "user@example.com")
    if sender is None:
        monkeypatch.delenv("EMAIL_FROM", raising=False)
    else:
        monkeypatch.setenv("EMAIL_FROM", sender)
    logins, senders = [], []

    class FakeServer:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self): pass
        def login(self, user, password): logins.append(user)
        def noop(self): return 250, b""
        def send_message(self, msg): senders.append(msg["From"])
        def close(self): pass
    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    emailer = Emailer({**acadstack_app._load_config_from_env()["email"], "dryrun": False})
    emailer.send_mail("x@example.com", "s", "b", use_executor=False)
    emailer.send_batch([(1, "x@example.com", "s", "b")], on_sent=lambda key: None)
    assert logins == ["user@example.com"] * 2
    assert senders == [f"AcadStack System <{shown}>"] * 2
