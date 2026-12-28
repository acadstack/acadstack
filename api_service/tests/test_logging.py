"""Tests for the log on stderr: what reaches it, and that sign-in codes and the
details in a request do not. No email is sent: the emailer is on dry run."""

import io
import logging
import os
import subprocess
import sys

import pytest

import acadstack_app
from conftest import make_offering, make_user

API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE, RESET_KEY = "493817", "QZ7XK2WD"


def run_app(folder, code, **env):
    """Runs ``code`` after importing acadstack_app, in a new process that works
    in ``folder``. Returns its stderr."""
    # The email templates are found from the working directory
    os.symlink(os.path.join(API_DIR, "email_templates"), folder / "email_templates")
    env = {**{k: v for k, v in os.environ.items() if k != "LOG_LEVEL"},
           "PYTHONPATH": API_DIR, **env}
    res = subprocess.run([sys.executable, "-c", "import acadstack_app, logging\n" + code],
                         cwd=folder, env=env, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return res.stderr


SEND_CODES = f"""
import common, create_email
common.emailer.configure({{"dryrun": True, "user": "", "password": "", "host": "", "port": 0}})
create_email.send_login_code("stu@example.com", "{CODE}", 10)
create_email.send_password_reset_code("stu@example.com", "{RESET_KEY}")
"""


def test_messages_are_logged_once_on_stderr(tmp_path):
    log = run_app(tmp_path, """
logging.debug("a debug message")
logging.info("an info message")
logging.warning("a warning")
# Quart adds a handler of its own unless the root logger has one
acadstack_app.create_app(is_testing=True).logger.error("a Quart error")
""")
    assert "INFO:: an info message" in log
    for message in ("an info message", "a warning", "a Quart error"):
        assert log.count(message) == 1
    assert "a debug message" not in log
    assert not list(tmp_path.glob("*.log*"))


def test_codes_of_dry_run_emails_are_not_logged(tmp_path):
    log = run_app(tmp_path, SEND_CODES)
    assert "stu@example.com" in log
    assert "AcadStack sign-in code" in log and "Password reset Key" in log
    assert CODE not in log and RESET_KEY not in log


def test_developer_can_see_dry_run_emails(tmp_path):
    log = run_app(tmp_path, SEND_CODES, LOG_LEVEL="DEBUG")
    assert CODE in log and RESET_KEY in log


@pytest.fixture
def info_log():
    """What is logged during the test at INFO and higher, as a StringIO."""
    root = logging.getLogger()
    handler = logging.StreamHandler(io.StringIO())
    handler.setLevel(logging.INFO)
    handler.setFormatter(acadstack_app.LogFormatter("%(levelname)s:: %(message)s"))
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield handler.stream
    root.setLevel(level)
    root.removeHandler(handler)


async def test_saving_a_user_logs_only_the_ids(client, auth, db, info_log):
    make_user("aca", role="ACA")
    stu = make_user("stu", role="STU", degree="BTE")
    await auth.login("aca")
    res = await client.post("/acadstack/user_save", json={
        "id": stu.id, "login_id": "stu", "first_name": "Zebedee", "txn_no": 1,
        "email": "zebedee@example.com", "person": {"mobile": "9876543210", "txn_no": 1}})
    assert (await res.get_json())["status"] == "OK"
    log = info_log.getvalue()
    assert f"Saving user details: id={stu.id}, login_id='stu'" in log
    for detail in ("Zebedee", "zebedee@example.com", "9876543210"):
        assert detail not in log


async def test_requests_with_names_are_not_logged_whole(client, auth, db, info_log):
    sup = make_user("sup", role="FAC")
    stu = make_user("stu", role="STU")
    co = make_offering(instructor=sup)
    await auth.login("sup")
    await client.post("/acadstack/co_save", json={
        "id": co.id, "acad_session": co.acad_session, "course": {"id": co.course_id},
        "instructors": [{"first_name": "Zebedee"}]})
    await client.post("/acadstack/dc_create", json={
        "student": {"user_id": stu.id, "first_name": "Zebedee"},
        "effective_from": "2026-01-01", "remarks": "Zebedee",
        "members": [{"role": r, "user_id": sup.id, "first_name": "Zebedee"}
                    for r in ("SU", "CP", "ME")]})
    log = info_log.getvalue()
    assert "Saving course offering details" in log and "Saving DC details" in log
    assert "Zebedee" not in log


# The last two make a terminal erase what stands before the forged text
@pytest.mark.parametrize("trick", ["\n", "\r", "\u2028", "\x1b[2K\x1b[1G", "\x08"])
async def test_submitted_text_cannot_forge_a_log_line(client, info_log, trick):
    forged = "28-12-2026@02:43:12 PM INFO:: forged"
    for url in ("gen_prk", "reset_password"):
        await client.post(f"/acadstack/{url}", json={
            "login_id": f"x{trick}{forged}", "email": "x@example.com"})
    lines = info_log.getvalue().splitlines()
    assert sum(forged in line for line in lines) == 2
    assert not any(line.startswith(forged) for line in lines)
    assert all(line.isprintable() for line in lines)
