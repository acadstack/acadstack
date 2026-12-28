"""The daily summary emails (daily_summary.py). No email leaves the machine:
the mail server is replaced by one that records what it is given."""

import re
import smtplib
import sys
from datetime import datetime as DT, timedelta
from types import SimpleNamespace

import pytest

import common as C
import daily_summary as DS
import models as M
import settings
from conftest import enrol, make_offering, make_user, set_event_window

SESSION = "2026-I"
# After the summary hour (6) of tomorrow, so that it covers what a test does now
TOMORROW = DT.now().replace(hour=6, minute=5, second=0, microsecond=0) + timedelta(days=1)


class MailServer:
    """Stands in for smtplib.SMTP. Refuses the addresses in `refused`, takes
    the emails to those in `unanswered` without replying in time, and closes a
    connection after `limit` emails."""
    def __init__(self):
        self.sent, self.refused, self.attempts = [], set(), 0
        self.unanswered = set()
        self.connections, self.limit, self.down = 0, None, False

    def __call__(self, host, port, timeout):
        if self.down:
            raise ConnectionRefusedError
        self.connections += 1
        return Connection(self)

    def to(self, login_id):
        return [m.get_content() for m in self.sent if m["To"] == f"{login_id}@example.com"]


class Connection:
    def __init__(self, server):
        self.server, self.emails, self.closed = server, 0, False

    def starttls(self): pass
    def login(self, user, password): pass
    def close(self): self.closed = True

    def _check_open(self):
        if self.closed or self.emails == self.server.limit:
            raise smtplib.SMTPServerDisconnected("Connection closed")

    def noop(self):
        self._check_open()
        return 250, b"OK"

    def send_message(self, msg):
        self.server.attempts += 1
        self._check_open()
        if msg["To"] in self.server.refused:
            raise smtplib.SMTPRecipientsRefused({msg["To"]: (550, b"No such user")})
        self.emails += 1
        self.server.sent.append(msg)
        if msg["To"] in self.server.unanswered:
            self.close()    # as smtplib does
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed: timed out")


@pytest.fixture
def mail(db, monkeypatch):
    server, errors = MailServer(), []
    monkeypatch.setattr(smtplib, "SMTP", server)
    monkeypatch.setitem(C.emailer.config, "dryrun", False)
    # A job that fails sends nothing, which some tests expect for other reasons
    monkeypatch.setattr(DS, "logging", SimpleNamespace(
        info=lambda msg: None, exception=lambda msg: errors.append(repr(sys.exception()))))
    yield server
    assert errors == []


def run_job(now=TOMORROW):
    DS.send_daily_summaries(now=now)
    M.db.connect(reuse_if_open=True)


@pytest.fixture
def setup(db):
    """A student with one request that waits for the instructor, then for the
    batch advisor."""
    for ev in ("SESSION", "COURSE_REG", "ADD_DROP", "WITHDRAW"):
        set_event_window(SESSION, ev)
    stu = make_user("stu", degree="BTE", year_of_entry="2024", current_status="REG")
    ins, adv = make_user("ins", role="FAC"), make_user("adv", role="FAC")
    M.StudentAdvisor.create(student=stu, advisor=adv)
    make_user("aca", role="ACA")
    co = make_offering(instructor=ins, acad_session=SESSION, dept_name="CSE")
    return {"stu": stu, "co": co, "ce": enrol(stu, co, enrol_status="IPEN")}


async def post(client, auth, login_id, url, data=None):
    await auth.login(login_id)
    body = await (await client.post(f"/acadstack/{url}", json=data or {})).get_json()
    assert body["status"] == "OK", body
    return body["body"]


async def decide(client, auth, login_id, ce, status):
    await post(client, auth, login_id, "change_enroll_status", {"ids": [ce.id], "status": status})


# ---- decisions on a student's enrolments ----

async def test_a_decision_is_reported_once(client, auth, setup, mail):
    settings.save("app_url", "https://acadstack.example.edu/acadstack/")
    await decide(client, auth, "ins", setup["ce"], "reject")
    run_job()
    [body] = mail.to("stu")
    assert "CS101 CS101 title (2026-I), Credit: Instructor Rejected" in body
    assert "https://acadstack.example.edu/acadstack/" in body
    run_job()
    run_job(TOMORROW + timedelta(days=1))
    assert len(mail.to("stu")) == 1


async def test_the_instructors_approval_alone_is_no_news_to_the_student(client, auth, setup, mail):
    await decide(client, auth, "ins", setup["ce"], "approve")
    run_job()
    assert mail.to("stu") == []
    await decide(client, auth, "adv", setup["ce"], "approve")
    other = enrol(setup["stu"], make_offering("CS102", acad_session=SESSION), enrol_status="IPEN")
    run_job(TOMORROW + timedelta(days=1))
    [body] = mail.to("stu")
    assert "CS101 title (2026-I), Credit: Enrolled" in body
    assert "still waiting:\n- CS102 CS102 title (2026-I), Credit: Pending Instructor Approval" in body
    assert other.id


async def test_the_students_own_drop_is_no_news(client, auth, setup, mail):
    await decide(client, auth, "aca", setup["ce"], "approve")
    await post(client, auth, "stu", f"drop_withdraw_course/{setup['ce'].id}/DROP")
    run_job()
    assert mail.to("stu") == []


async def test_removal_and_changed_type_are_news(client, auth, setup, mail):
    await post(client, auth, "aca", f"drop_withdraw_course/{setup['ce'].id}/DROP")
    ce2 = enrol(setup["stu"], make_offering("CS102", acad_session=SESSION))
    await post(client, auth, "aca", "coe_save", {"id": ce2.id, "txn_no": ce2.txn_no,
                                                 "enrol_status": "ENRO", "enrol_type": "A"})
    run_job()
    [body] = mail.to("stu")
    assert "Credit: Academic section Rejected" in body
    assert re.search(r"CS102 .*Audit: Enrolled", body)


async def test_a_grade_is_no_news_to_the_student(client, auth, setup, mail, grading_schemes):
    ce = enrol(setup["stu"], make_offering("CS102", acad_session=SESSION))
    await post(client, auth, "aca", "coe_save", {"id": ce.id, "txn_no": ce.txn_no,
                                                 "enrol_status": "ENRO", "grade": "A"})
    assert M.CourseEnrollment.get_by_id(ce.id).grade == "A"
    run_job()
    assert mail.to("stu") == []


async def test_bulk_enrolment_is_news(client, auth, setup, mail):
    co = make_offering("CS102", acad_session=SESSION)
    await auth.login("aca")
    await client.get(f"/acadstack/co_bulkenrol/STU/{co.id}")
    run_job()
    assert "CS102 title (2026-I), Credit: Enrolled" in mail.to("stu")[0]


# ---- when summaries are sent ----

@pytest.mark.parametrize("now, hours, expected", [
    ((10, 6, 5), [6], (10, 6)),
    ((10, 5, 5), [6], (9, 6)),
    ((10, 13, 5), [14, 6], (10, 6)),
    ((10, 23, 5), [14, 6], (10, 14)),
    ((10, 0, 5), [0], (10, 0)),
])
def test_latest_summary_time(now, hours, expected):
    assert DS.latest_summary_time(DT(2026, 3, *now), hours) == DT(2026, 3, *expected)


def decided(ce, at):
    M.CourseEnrollment.update(enrol_status="ENRO", decided_at=at).where(
        M.CourseEnrollment.id == ce.id).execute()


def test_a_missed_hour_is_caught_up_and_later_news_waits(setup, mail):
    at_six = TOMORROW.replace(minute=0)
    decided(setup["ce"], at_six + timedelta(minutes=30))
    run_job(TOMORROW + timedelta(hours=1))
    assert mail.to("stu") == []     # not before the next summary hour
    decided(setup["ce"], at_six - timedelta(minutes=30))
    run_job(TOMORROW + timedelta(hours=8))
    assert len(mail.to("stu")) == 1


def test_a_failed_email_is_sent_by_the_next_run(setup, mail):
    decided(setup["ce"], DT.now())
    mail.refused = {"stu@example.com"}
    run_job()
    assert mail.to("stu") == [] and M.SummaryEmail.select().where(
        M.SummaryEmail.user == setup["stu"]).count() == 0
    mail.refused = set()
    run_job(TOMORROW + timedelta(hours=1))
    assert len(mail.to("stu")) == 1


def test_nothing_is_sent_when_off_and_no_old_news_when_on_again(setup, mail):
    decided(setup["ce"], TOMORROW - timedelta(days=8))
    settings.save("daily_summary_enabled", False)
    run_job()
    assert mail.sent == []
    settings.save("daily_summary_enabled", True)
    run_job()
    assert mail.to("stu") == []
    decided(setup["ce"], TOMORROW - timedelta(days=6))
    run_job()
    assert len(mail.to("stu")) == 1


@pytest.mark.parametrize("field", ["is_locked", "is_deleted"])
def test_locked_and_deleted_users_get_none(setup, mail, field):
    decided(setup["ce"], DT.now())
    M.User.update({field: True}).where(M.User.id == setup["stu"].id).execute()
    run_job()
    assert mail.to("stu") == []


@pytest.mark.parametrize("value", [[], [24], [6, 6], ["6"], [[6]], 6, [True], None])
def test_invalid_summary_hours_are_refused(db, value):
    with pytest.raises(ValueError):
        settings.save("summary_hours", value)


# ---- the mail server ----

def many_decisions(n):
    co = make_offering("CS900", acad_session=SESSION)
    for i in range(n):
        decided(enrol(make_user(f"many{i}"), co), DT.now())


def test_few_connections_are_used_and_a_closed_one_is_replaced(db, mail):
    many_decisions(12)
    mail.limit = 4
    run_job()
    assert len(mail.sent) == 12 == M.SummaryEmail.select().count()
    assert mail.connections <= 5


def test_the_job_gives_up_when_the_mail_server_is_down(db, mail):
    many_decisions(30)
    mail.down = True
    run_job()
    assert mail.sent == [] and M.SummaryEmail.select().count() == 0
    mail.down, mail.refused = False, {f"many{i}@example.com" for i in range(30)}
    run_job()
    assert mail.attempts <= C.emailer.BATCH_CONNECTIONS * C.emailer.BATCH_MAX_FAILURES
    mail.refused = set()
    run_job()
    assert len(mail.sent) == 30


def test_wrong_addresses_do_not_keep_others_from_getting_theirs(mail):
    wrong = [f"wrong{i}@example.com" for i in range(20)]
    right = [f"right{i}@example.com" for i in range(2000)]
    mail.refused = set(wrong)
    sent = []
    C.emailer.send_batch([(a, a, "s", "b") for a in wrong + right], sent.append)
    assert sorted(sent) == sorted(right)


def test_an_email_whose_reply_is_lost_is_not_sent_again(mail):
    """On a connection that is already in use, too."""
    addresses = [f"a{i}@example.com" for i in range(10)]
    mail.unanswered = {"a3@example.com", "a7@example.com"}
    sent = []
    C.emailer.send_batch([(a, a, "s", "b") for a in addresses], sent.append)
    assert sorted(m["To"] for m in mail.sent) == addresses
    assert sorted(sent) == [a for a in addresses if a not in mail.unanswered]


def test_a_refused_address_costs_no_new_connection(mail):
    addresses = [f"a{i}@example.com" for i in range(40)]
    mail.refused = set(addresses[::10])
    sent = []
    C.emailer.send_batch([(a, a, "s", "b") for a in addresses], sent.append)
    assert len(sent) == 36
    assert mail.connections <= C.emailer.BATCH_CONNECTIONS
    assert mail.attempts == 40


# ---- staff ----

async def test_instructor_and_advisor_get_one_email_with_counts(client, auth, setup, mail):
    M.StudentAdvisor.update(advisor=M.User.get(M.User.login_id == "ins")).execute()
    enrol(make_user("stu2"), setup["co"], enrol_status="IPEN")
    enrol(setup["stu"], make_offering("CS102", acad_session=SESSION), enrol_status="APEN")
    run_job()
    [body] = mail.to("ins")
    today = f"{DT.now():%d-%m-%Y}"
    assert f"Enrolment requests for CS101 CS101 title (2026-I): 2 (oldest from {today})" in body
    assert f"Enrolment requests for you as advisor: 1 (oldest from {today})" in body
    assert "Stu" not in body    # counts, not names
    run_job(TOMORROW + timedelta(days=1))
    assert len(mail.to("ins")) == 2     # still waiting


def close_window(event):
    """Ends the calendar window yesterday."""
    M.AcademicCalendar.update(event_value=f"{DT.now() - timedelta(days=1):%Y-%m-%d}").where(
        M.AcademicCalendar.event_code == f"{event}_E").execute()


@pytest.fixture
def phd(db):
    M.VocabItem.create(vocab="Degrees", code="PHD", label="PhD", attrs={"level": "PHD"})


@pytest.mark.parametrize("who, role, status", [
    ("ins", "FAC", "IPEN"), ("adv", "FAC", "APEN"), ("hod", "HOD", "APEN")])
@pytest.mark.parametrize("enrol_type, window, other", [
    ("C", ("COURSE_REG", "ADD_DROP"), ("WITHDRAW",)),
    ("A", ("WITHDRAW",), ("COURSE_REG", "ADD_DROP"))])
async def test_requests_count_only_while_they_can_be_decided(
        client, auth, setup, mail, phd, who, role, status, enrol_type, window, other):
    if role == "HOD":
        make_user("hod", role="HOD")
        M.Person.update(degree="PHD").where(M.Person.id == setup["stu"].person_id).execute()
    M.CourseEnrollment.update(enrol_status=status, enrol_type=enrol_type).execute()
    for ev in other:
        close_window(ev)
    run_job()
    [body] = mail.to(who)
    assert list(counts(body).values()) == [1]
    for ev in window:
        close_window(ev)
    run_job(TOMORROW + timedelta(days=1))
    assert len(mail.to(who)) == 1
    await auth.login(who)
    res = await client.post("/acadstack/change_enroll_status",
                            json={"ids": [setup["ce"].id], "status": "approve"})
    assert "not open" in (await res.get_json())["body"]


@pytest.mark.parametrize("co_status", ["P", "F", "D", "C"])
@pytest.mark.parametrize("who, status", [("ins", "IPEN"), ("adv", "APEN")])
async def test_requests_in_other_offerings_do_not_wait(
        client, auth, setup, mail, who, status, co_status):
    M.CourseEnrollment.update(enrol_status=status).execute()
    M.CourseOffering.update(status=co_status).execute()
    run_job()
    assert mail.to(who) == []
    await auth.login(who)
    res = await client.get("/acadstack/get_instructor_courses_enrol")
    assert (await res.get_json())["body"] == {"instructor_enrol": [], "advisor_enrol": []}


async def test_requests_wait_for_the_coordinator_only(client, auth, setup, mail):
    M.CourseInstructor.create(offering=setup["co"], instructor=make_user("co", role="FAC"))
    run_job()
    assert len(mail.to("ins")) == 1 and mail.to("co") == []
    await auth.login("co")
    res = await client.get("/acadstack/get_instructor_courses_enrol")
    assert (await res.get_json())["body"]["instructor_enrol"] == []


async def test_author_hears_of_decisions_by_others_only(client, auth, setup, mail):
    ins = M.User.get(M.User.login_id == "ins")
    make_user("dean", role="DEA")
    crs = M.Course.create(code="NEW1", title="New one", ltp="3-0-2-7-4", status="CAP", author=ins)
    saved = await post(client, auth, "dean", "cour_save",
                       {"id": crs.id, "txn_no": 1, "status": "APP", "decided_at": None})
    assert saved["decided_at"]
    # A draft that the author submits
    dra = M.Course.create(code="NEW2", title="New two", ltp="3-0-2-7-4", status="DRA", author=ins)
    await post(client, auth, "ins", "cour_save",
               {"id": dra.id, "txn_no": 1, "status": "HAP", "decided_at": "2026-01-01"})
    assert M.Course.get_by_id(dra.id).decided_at is None
    run_job()
    [body] = mail.to("ins")
    assert "Course NEW1 New one: Approved" in body and "NEW2" not in body


async def test_instructor_hears_of_an_opened_offering(client, auth, mail, db):
    ins = make_user("ins", role="FAC")
    make_user("hod", role="HOD")
    co = make_offering(status="P", instructor=ins, dept_name="CSE")
    ci = co.instructors[0]
    data = {"id": co.id, "txn_no": 1, "status": "E", "acad_session": SESSION,
            "course": {"id": co.course_id}, "dept_name": "CSE", "section": "A",
            "decided_at": "2020-01-01",
            "instructors": [{"id": ci.id, "txn_no": 1, "instructor": {"id": ins.id},
                             "is_coordinator": True}],
            "course_categories": [{"degree": "BTE", "dept": "CSE", "category": "PC",
                                   "for_entry_years": "2024"}]}
    await post(client, auth, "hod", "co_save", data)
    assert M.CourseOffering.get_by_id(co.id).decided_at > DT.now() - timedelta(minutes=1)
    run_job()
    assert "Offering CS101 CS101 title (2026-I): Enrolling" in mail.to("ins")[0]
    assert mail.to("hod") == []


@pytest.mark.parametrize("creator, role, told", [("hod", "HOD", True), ("ins", "FAC", False)])
async def test_instructor_hears_of_an_offering_created_by_others(
        client, auth, mail, db, creator, role, told):
    ins = make_user("ins", role="FAC")
    if creator != "ins":
        make_user(creator, role=role)
    M.AcademicSession.create(code=SESSION)
    course = M.Course.create(code="CS101", title="Intro", ltp="3-0-2-7-4", status="APP")
    saved = await post(client, auth, creator, "co_save", {
        "status": "E", "acad_session": SESSION, "course": {"id": course.id},
        "dept_name": "CSE", "section": "A",
        "instructors": [{"instructor": {"id": ins.id}, "is_coordinator": True}],
        "course_categories": [{"degree": "BTE", "dept": "CSE", "category": "PC",
                               "for_entry_years": "2024"}]})
    assert bool(saved["decided_at"]) == told
    run_job()
    assert ["Offering CS101 Intro (2026-I): Enrolling" in b for b in mail.to("ins")] == \
        ([True] if told else [])
    assert mail.to("hod") == []     # the creator


@pytest.mark.parametrize("status, label", [("D", "Declined"), ("C", "Canceled")])
@pytest.mark.parametrize("by, role", [("dean", "DEA"), ("hod", "HOD")])
async def test_hod_hears_of_decisions_by_others_on_the_departments_offerings(
        client, auth, mail, db, status, label, by, role):
    ins = make_user("ins", role="FAC")
    make_user("hod", role="HOD")
    make_user("hod2", role="HOD", dept_name="EE")
    if by != "hod":
        make_user(by, role=role)
    co = make_offering(instructor=ins, dept_name="CSE")
    ci = co.instructors[0]
    await post(client, auth, by, "co_save", {
        "id": co.id, "txn_no": 1, "status": status, "acad_session": SESSION,
        "course": {"id": co.course_id}, "dept_name": "CSE", "section": "A",
        "instructors": [{"id": ci.id, "txn_no": 1, "instructor": {"id": ins.id},
                         "is_coordinator": True}],
        "course_categories": [{"degree": "BTE", "dept": "CSE", "category": "PC",
                               "for_entry_years": "2024"}]})
    run_job()
    line = f"Offering CS101 CS101 title (2026-I): {label}"
    assert line in mail.to("ins")[0]
    assert [line in b for b in mail.to("hod")] == ([] if by == "hod" else [True])
    assert mail.to("hod2") == []


def test_academic_section_gets_the_offerings_with_grades_from_instructors(setup, mail):
    def grade(code, by):
        ce = enrol(setup["stu"], make_offering(code, acad_session=SESSION), grade="A")
        M.GradeChange.create(enrolment=ce, old_grade="NA", new_grade="A", changed_by=by)
    grade("CS201", "ins")
    grade("CS202", "aca")
    run_job()
    [body] = mail.to("aca")
    assert "CS201 CS201 title (2026-I)" in body and "CS202" not in body
    assert "Stu" not in body


def counts(body):
    return {what: int(n) for what, n in re.findall(r"^- (.+): (\d+) \(oldest", body, re.M)}


@pytest.mark.parametrize("role", ["FAC", "HOD", "ACA", "DEA"])
async def test_tasks_are_those_of_the_pending_tasks_screen(client, auth, mail, phd, role):
    """Asks the endpoints what PendingTasks.vue asks for each course stage."""
    set_event_window(SESSION, "COURSE_REG")
    me = make_user("me", role=role, dept_name="CSE")
    peer = make_user("peer", role="FAC", dept_name="CSE")
    far = make_user("far", role="FAC", dept_name="EE")
    for i, status in enumerate(["DRA", "HAP", "HAR", "CAP", "CAR", "APP"]):
        for author in (me, peer, far):
            M.Course.create(code=f"N{i}{author.login_id}", title="t", ltp="3-0-2-7-4",
                            status=status, author=author)
    n = 0
    for co_status in ("P", "E", "R", "F"):
        for ins, dept in ((me, "CSE"), (peer, "CSE"), (far, "EE")):
            n += 1
            co = make_offering(f"O{n}", acad_session=SESSION, status=co_status,
                               instructor=ins, dept_name=dept)
            M.CourseInstructor.create(offering=co, instructor=make_user(f"co{n}", role="FAC"))
            for j, (st, degree, sdept) in enumerate((
                    ("IPEN", "BTE", "CSE"), ("APEN", "BTE", "CSE"), ("APEN", "PHD", "CSE"),
                    ("APEN", "PHD", "EE"), ("ENRO", "PHD", "CSE"))):
                stu = make_user(f"s{n}_{j}", degree=degree, dept_name=sdept)
                M.StudentAdvisor.create(student=stu, advisor=me if j % 2 else peer)
                enrol(stu, co, enrol_status=st)

    await auth.login("me")

    async def found(url, data):
        res = await (await client.post(f"/acadstack/{url}", json=data)).get_json()
        assert not res["body"]["has_next"]
        return len(res["body"]["courses"])

    async def enrolments(url):
        return (await (await client.get(f"/acadstack/{url}")).get_json())["body"]

    if role == "FAC":
        e = await enrolments("get_instructor_courses_enrol")
        expected = {"Enrolment requests for you as advisor": len(e["advisor_enrol"]),
                    "Your courses returned for correction":
                        await found("cour_find", {"status": ["HAR"], "author": me.id})}
        for r in e["instructor_enrol"]:
            code, title = r["course"].split(" ", 1)
            key = f"Enrolment requests for {code} {title} ({r['acad_session']})"
            expected[key] = expected.get(key, 0) + 1
        assert len(expected) == 4    # offerings E and R
    elif role == "HOD":
        expected = {"Enrolment requests for you as advisor":
                        len(await enrolments("get_advisor_courses_enrol")),
                    "New courses to forward": await found("cour_find", {"status": ["HAP"], "dept": "CSE"}),
                    "New courses returned to your department":
                        await found("cour_find", {"status": ["CAR"], "dept": "CSE"}),
                    "Course offerings to open for enrolment":
                        await found("co_find", {"status": "P", "dept": "CSE"})}
    else:
        expected = {"New courses to approve": await found("cour_find", {"status": "CAP"})}
    assert all(expected.values())
    run_job()
    assert counts(mail.to("me")[0]) == expected
