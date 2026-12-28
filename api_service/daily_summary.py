"""The daily summary: one email per user with the decisions on their requests
and the tasks that wait for them.

A summary is sent at each hour of the summary_hours setting and reports
everything up to that hour. The job runs every hour and sends the latest
summary to those who have not got it yet, so an email that failed, or an hour
at which the server was down, is caught up later. Tasks are those that the
Pending Tasks screen (webapp/src/components/PendingTasks.vue) shows the user,
but for enrolment requests that the academic calendar lets no one decide now.
"""

import logging
from collections import defaultdict
from datetime import datetime as DT, timedelta
from functools import cache

import api_common as apiVC
import api_course_enrolment as apiCE
import common as C
import models as DB
import policy as P
import settings as ST
import validation_checks as VAL
from create_email import daily_summary_body

fn = DB.ORM.fn

# A summary reports no decision older than this, e.g. after the summaries have
# been off for a while.
NEWS_MAX_AGE = timedelta(days=7)


def latest_summary_time(now, hours):
    """The latest time up to now at which a summary was due."""
    today = now.replace(minute=0, second=0, microsecond=0)
    times = [today.replace(hour=h) - timedelta(days=d) for h in hours for d in (0, 1)]
    return max(t for t in times if t <= now)


def send_daily_summaries(config=None, now=None):
    """The hourly job. Runs on a scheduler thread, so with DB connections of
    its own."""
    try:
        with DB.db.connection_context():
            if not ST.get("daily_summary_enabled"):
                return
            as_of = latest_summary_time(now or DT.now(), ST.get("summary_hours"))
            emails = summary_emails(as_of)

        sent = []

        def on_sent(user_id):
            with DB.db.connection_context():
                DB.SummaryEmail.insert(user=user_id, as_of=as_of).on_conflict(
                    conflict_target=[DB.SummaryEmail.user],
                    update={DB.SummaryEmail.as_of: as_of,
                            DB.SummaryEmail.upd_ts: DT.now()}).execute()
            sent.append(user_id)

        C.emailer.send_batch(emails, on_sent)
        logging.info(f"Sent {len(sent)} of {len(emails)} daily summaries as of {as_of}.")
    except Exception:
        logging.exception("Error when sending the daily summaries.")


def summary_emails(as_of):
    """(user id, address, subject, body) of each summary as of that time which
    has something to report and has not been sent yet."""
    users = (DB.User.select(DB.User.id, DB.User.login_id, DB.User.email, DB.User.first_name,
                            DB.User.role, DB.Person.dept_name, DB.SummaryEmail.as_of)
             .join(DB.Person, DB.ORM.JOIN.LEFT_OUTER).switch(DB.User)
             .join(DB.SummaryEmail, DB.ORM.JOIN.LEFT_OUTER)
             .where((DB.User.is_deleted == False) & (DB.User.is_locked == False) &
                    (DB.SummaryEmail.as_of.is_null() | (DB.SummaryEmail.as_of < as_of)))
             .namedtuples())
    news = _News(as_of)
    window_open = cache(VAL.is_request_window_open)
    app_url = ST.get("app_url")
    emails = []
    for u in users:
        since = max(u.as_of or DT.min, as_of - NEWS_MAX_AGE)
        actor = P.Actor(u.id, u.login_id, u.role, u.dept_name, P.perms_of(u.role))
        sections = (_tasks(actor, as_of, window_open) + news.of_teacher(u.id, since) +
                    news.of_student(u.id, since))
        if "offerings.edit:dept" in actor.perms:
            sections += news.of_dept(actor, since)
        if "roster.acad_section" in actor.perms:
            sections += news.of_grades(since)
        if sections:
            emails.append((u.id, u.email, "Your AcadStack summary",
                           daily_summary_body(u.first_name or u.login_id, sections, as_of, app_url)))
    return emails


class _News:
    """What changed up to as_of, read once for all users. The of_ methods
    return a user's [(heading, lines)], without the headings that have none."""

    def __init__(self, as_of):
        self.lists = apiVC._workflow_lists()
        oldest = as_of - NEWS_MAX_AGE

        def in_time(column):
            return (column > oldest) & (column <= as_of)

        CE, CO, Course = DB.CourseEnrollment, DB.CourseOffering, DB.Course
        enrolments = (CE.select(CE.id, CE.student_id, CE.enrol_type, CE.enrol_status,
                                CE.decided_at, CO.acad_session, Course.code, Course.title)
                      .join(CO).join(Course).order_by(CE.id))
        self.decided = _by(enrolments.where(in_time(CE.decided_at)).namedtuples(), "student")
        self.waiting = _by(enrolments.where(CE.enrol_status << ["IPEN", "APEN"]).namedtuples(),
                           "student")
        self.courses = _by(
            Course.select(Course.author_id, Course.code, Course.title, Course.status,
                          Course.decided_at)
            .where(in_time(Course.decided_at)).order_by(Course.id).namedtuples(), "author")
        self.offerings = _by(
            CO.select(DB.CourseInstructor.instructor_id, CO.acad_session, CO.status,
                      CO.decided_at, Course.code, Course.title)
            .join(Course).switch(CO).join(DB.CourseInstructor)
            .where(in_time(CO.decided_at)).order_by(CO.id).namedtuples(), "instructor")
        self.dept_offerings = _by(
            CO.select(CO.dept_name, CO.txn_login_id, CO.acad_session, CO.status,
                      CO.decided_at, Course.code, Course.title)
            .join(Course).where(in_time(CO.decided_at) & CO.dept_name.is_null(False))
            .order_by(CO.id).namedtuples(), "dept_name")

        # Grades that the academic section entered itself are no news to it
        by_section = DB.User.select(DB.User.login_id).where(
            DB.User.role << P.roles_with("roster.acad_section"))
        latest = fn.MAX(DB.GradeChange.ins_ts)
        self.grades = list(
            DB.GradeChange.select(CO.acad_session, Course.code, Course.title,
                                  latest.alias("changed_at"))
            .join(CE).join(CO).join(Course)
            .where(in_time(DB.GradeChange.ins_ts) &
                   DB.GradeChange.changed_by.not_in(by_section))
            .group_by(CO.id, CO.acad_session, Course.code, Course.title)
            .order_by(Course.code).namedtuples())

    def _label(self, item_list, code):
        return apiVC.label_for_static_data_item(code, self.lists[item_list])

    def _enrolment(self, e):
        return (f"{_course(e)}, {self._label('EnrolTypes', e.enrol_type)}: "
                f"{self._label('EnrolStatuses', e.enrol_status)}")

    def _offering(self, o):
        return f"Offering {_course(o)}: {self._label('OfferingStatuses', o.status)}"

    def of_student(self, user_id, since):
        decided = [e for e in self.decided[user_id] if e.decided_at > since]
        if not decided:
            return []
        ids = {e.id for e in decided}
        return _with_lines(
            ("Decisions on your enrolments", [self._enrolment(e) for e in decided]),
            ("Your requests still waiting",
             [self._enrolment(e) for e in self.waiting[user_id] if e.id not in ids]))

    def of_teacher(self, user_id, since):
        return _with_lines(("Changes to your courses and offerings", [
            f"Course {c.code} {c.title}: {self._label('CourseStatuses', c.status)}"
            for c in self.courses[user_id] if c.decided_at > since] + [
            self._offering(o) for o in self.offerings[user_id] if o.decided_at > since]))

    def of_dept(self, actor, since):
        """For the head of the department. An offering that they saved last is
        no news to them."""
        return _with_lines(("Changes to your department's offerings", [
            self._offering(o) for o in self.dept_offerings[actor.dept]
            if o.decided_at > since and o.txn_login_id != actor.login_id]))

    def of_grades(self, since):
        return _with_lines(("Grades entered or changed by instructors",
                            [_course(g) for g in self.grades if g.changed_at > since]))


def _by(rows, column):
    groups = defaultdict(list)
    for r in rows:
        groups[getattr(r, column)].append(r)
    return groups


def _course(r):
    return f"{r.code} {r.title} ({r.acad_session})"


def _with_lines(*sections):
    return [(heading, lines) for heading, lines in sections if lines]


def _count(what, n, oldest):
    return f"{what}: {n} (oldest from {oldest:%d-%m-%Y})"


def _tasks(actor, as_of, window_open):
    """The tasks on the actor's Pending Tasks screen that waited at as_of. The
    drafts and proposed offerings that it shows an author wait for no action
    of theirs, or for someone else's. window_open:
    validation_checks.is_request_window_open."""
    lines = []

    def add(what, times):
        times = [t for t in times if t <= as_of]
        if times:
            lines.append(_count(what, len(times), min(times)))

    def can_decide(enrol_type, acad_session):
        return actor.has("enrolments.edit:any") or window_open(enrol_type, acad_session)

    def add_enrolments(rows):
        add("Enrolment requests for you as advisor",
            [r["upd_ts"] for r in rows if can_decide(r["enrol_type"], r["acad_session"])])

    def add_courses(what, *conditions):
        add(what, [c.upd_ts for c in DB.Course.select(DB.Course.upd_ts)
                   .join(DB.User).join(DB.Person).where(*conditions)])

    # As courseStage in webapp/src/main.js
    if actor.has("courses.edit:any") and actor.has("courses.edit_approved"):
        add_courses("New courses to approve", DB.Course.status == "CAP")
    elif actor.has("courses.edit:any"):
        if actor.can("enrolments.pending_advisor"):
            add_enrolments(apiCE.pending_for_hod(actor))
        of_dept = DB.Person.dept_name == actor.dept
        add_courses("New courses to forward", DB.Course.status == "HAP", of_dept)
        add_courses("New courses returned to your department", DB.Course.status == "CAR", of_dept)
        add("Course offerings to open for enrolment",
            [o.upd_ts for o in DB.CourseOffering.select(DB.CourseOffering.id, DB.CourseOffering.upd_ts)
             .join(DB.Course).switch(DB.CourseOffering).join(DB.CourseInstructor).join(DB.User)
             .where((DB.CourseOffering.status == "P") &
                    (DB.CourseOffering.dept_name == actor.dept)).distinct()])
    elif actor.has("courses.edit:own"):
        if actor.can("enrolments.pending_instructor"):
            per_course = defaultdict(list)
            for r in apiCE.pending_for_instructor(actor.id).join_from(
                    DB.CourseOffering, DB.Course).select(
                    DB.CourseEnrollment.upd_ts, DB.CourseEnrollment.enrol_type,
                    DB.CourseOffering.acad_session, DB.Course.code,
                    DB.Course.title).order_by(DB.Course.code).namedtuples():
                if can_decide(r.enrol_type, r.acad_session):
                    per_course[_course(r)].append(r.upd_ts)
            for course, times in per_course.items():
                add(f"Enrolment requests for {course}", times)
            add_enrolments(apiCE.pending_for_batch_advisor(actor.id))
        add_courses("Your courses returned for correction", DB.Course.status == "HAR",
                    DB.Course.author == actor.id)
    return _with_lines(("Waiting for you under My Work", lines))
