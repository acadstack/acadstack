"""Functions used by other API modules.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "MIT"
__version__ = "0.1"
__status__ = "Development"
"""

import json, logging, os, re, uuid
import numpy as np
import common as C
import models as M
import settings as ST
import policy as P
import transcript as TR
import default_data as DD
from typing import Any, Dict, Type
from functools import lru_cache
from pathlib import Path
from html import escape
from io import BytesIO
from quart import current_app as APP
from quart import (has_request_context, jsonify, request, session)
from quart.blueprints import Blueprint
from datetime import datetime as DT
from decimal import Decimal
from playhouse.shortcuts import model_to_dict

# logger = logging.getLogger('peewee')
# logger.addHandler(logging.StreamHandler())
# logger.setLevel(logging.DEBUG)

B64_HDR = "data:image/jpeg;base64,"

vbp = Blueprint('bp', __name__, template_folder='templates')

# Face encodings are serialized using this encoder 
class NumpyEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return json.JSONEncoder.default(self, obj)


def json_to_np(json_str):
    jobj = json.loads(json_str)
    return np.asarray(jobj["obj"])


def np_to_json(obj):
    return json.dumps({'obj': obj}, cls=NumpyEncoder)


def entry_years_valid(years:str)->bool:
    """Entry years for students are 4-digit years, e.g. 2010, 2018, etc.

    Args:
        years (str): Comma-separated list of strings representing years.
        E.g., "2021, 2022"

    Returns:
        bool: True if valid
    """
    years = "" if not years else years
    years = "".join(years.split())
    return re.match(r"^(\d{4}[,]?)+$", years, re.IGNORECASE)


def entry_years(years):
    """The years of a comma-separated list of entry years, such as "2021, 2022"."""
    return [y for y in "".join((years or "").split()).split(",") if y]


def course_category_for(offering_id, person):
    """The crediting category (such as PC) the offering counts as for a
    student, or None if none applies. The rule is the SQL function
    course_category_for (0001_baseline.sql), which the category-wise credit
    reports use too; saving an offering refuses two rows that a student could
    match equally (api_course_offering)."""
    return M.db.execute_sql("SELECT public.course_category_for(%s, %s, %s, %s)",
                            (offering_id, person.degree, person.dept_name,
                             person.year_of_entry)).fetchone()[0]


def current_login_id():
    if "user" in session:
        u = session['user']
        return u["login_id"]


def logged_in_user():
    if "user" in session:
        u = session['user']
        return M.User.get(M.User.login_id == u["login_id"])


def institute_info():
    """What the web app shows of the institute's identity settings."""
    return {"help_email": ST.get("help_email"), "terms_url": ST.get("terms_url"),
            "guide_url": ST.get("guide_url"),
            "grades_instructions_url": ST.get("grades_instructions_url")}


def get_current_user_and_nav():
    if "user" in session:
        u = session['user']
        actor = P.current_actor()
        nav = init_navbar_items(actor, u.get("degree_level"))
        return ok_json({"user": {**u, "perms": sorted(actor.perms)}, "nav": nav,
                        "institute": institute_info()})
    else:
        return error_json("User not logged in.")


@lru_cache(maxsize=1)
def _login_page():
    return Path(APP.static_folder, "default.html").read_text(encoding="utf-8")


async def index():
    """The login page, with the institute's name and help address filled in
    where the page has placeholders; a blank setting leaves its part out."""
    page = _login_page()
    name, help_email = ST.get("institute_name"), ST.get("help_email")
    terms_url, guide_url = ST.get("terms_url"), ST.get("guide_url")
    page = page.replace("<!--INSTITUTE_META-->", f'<meta name="author" content="{escape(name)}">'
                        if name else "")
    page = page.replace("<!--TERMS_LINE-->",
                        '<p class="text-center font-weight-bold text-danger">By proceeding with '
                        f'the login you agree to the <a href="{escape(terms_url)}" '
                        'target="_blank">terms of use</a> of this service.</p>'
                        if terms_url else "")
    page = page.replace("<!--GUIDE_LINE-->",
                        f'<p><a href="{escape(guide_url)}" target="_blank">User Guide</a></p>'
                        if guide_url else "")
    page = page.replace("<!--HELP_LINE-->", '<span class="text-dark font-weight-bold">Contact us at:</span> '
                        f'<a href="mailto:{escape(help_email)}">{escape(help_email)}</a>'
                        if help_email else "")
    return page, 200, {"Content-Type": "text/html; charset=utf-8"}


# Lists that differ between universities. They are stored in the VocabItem
# table; the lists that code depends on stay in static_data.json.
DB_VOCABS = ("Departments", "Degrees", "CourseSlots", "CourseTypes",
             "MinorConcSpecialization", "PersonCategories", "DegreeType",
             "CourseFreqs", "CalendarEvents")

# The columns that store a list's codes; a code must fit the shortest one.
VOCAB_CODE_COLUMNS = {
    "Departments": (M.Person.dept_name, M.CourseOffering.dept_name, M.CourseCategory.dept),
    "Degrees": (M.Person.degree, M.CourseCategory.degree),
    "CourseSlots": (M.CourseOffering.slot, M.CourseSlotTiming.slot),
    "CourseTypes": (M.CourseCategory.category,),
    "MinorConcSpecialization": (M.Person.deg_type_spec,),
    "PersonCategories": (M.Person.category,),
    "DegreeType": (M.Person.deg_type,),
    "CourseFreqs": (M.Course.freq,),
    "CalendarEvents": (),
}

# The attrs an item of a list may have: name -> allowed values, or None for
# any text.
VOCAB_ATTRS = {
    "Degrees": {"level": ["UG", "PG", "PHD"], "printed_name": None,
                "specialisation": None},
    "CourseTypes": {"group": ["CORE", "ELECTIVE"]},
}


def degree_attrs(code):
    """The attrs (level, printed_name, specialisation) of the program with this
    code; empty if it has none."""
    row = M.VocabItem.get_or_none((M.VocabItem.vocab == "Degrees") &
                                  (M.VocabItem.code == code))
    return row.attrs if row else {}


def degree_print_fields(code, label):
    """The level, printed name and specialisation that reports show for the
    program with this code; the printed name defaults to its label."""
    attrs = degree_attrs(code)
    return {"degree_level": attrs.get("level"),
            "printed_name": attrs.get("printed_name") or label,
            "specialisation": attrs.get("specialisation", "")}


def degree_level(code):
    """The level (UG, PG or PHD) of the program with this code, or None."""
    return degree_attrs(code).get("level")


# One part of a course's credits, such as 3 or 4.5.
CREDIT_PART = r"[0-9]+(\.[0-9]+)?"


def credits_conditions(ltp_field, pattern):
    """Search conditions on a course's credits (one number per part of the
    credit_structure setting, such as 3-1-0-5-3) by a pattern of the same
    shape, matched part by part from the left: "3-1-0" finds 3-1-0-5-3, and an
    empty part matches any value, so "----3" finds every course of 3 credits
    under L-T-P-S-C. Parts are compared as numbers, so 4 finds 4.0. A pattern
    with every part has its last part matched against the course's last part,
    which the rest of the app reads as its credits, so "----3" also finds a
    course saved as 3-0-0-3 under an older structure."""
    parts = [p.strip() for p in pattern.split("-")]
    full = len(parts) == len(ST.get("credit_structure").split("-"))
    conds = []
    for i, part in enumerate(parts):
        if not part:
            continue
        stored = M.ORM.fn.split_part(ltp_field, "-", -1 if full and i == len(parts) - 1 else i + 1)
        if re.fullmatch(CREDIT_PART, part):
            # A stored part that is not a number matches nothing, rather than failing the cast.
            stored = M.ORM.Case(None, [(stored.regexp(f"^{CREDIT_PART}$"), stored.cast("numeric"))])
            conds.append(stored == Decimal(part))
        else:
            conds.append(stored == part)
    return conds


def offered_enrol_types(sd=None):
    """The EnrolTypes of static data sd (default: _workflow_lists()) that the
    university offers: all but those of the hidden_enrol_types setting."""
    hidden = ST.get("hidden_enrol_types")
    return [e for e in (sd or _workflow_lists())["EnrolTypes"] if e["id"] not in hidden]


def check_enrol_type_offered(enrol_type):
    """Raises AcadStackException unless enrol_type is one of the offered types."""
    if not isinstance(enrol_type, str) or \
            enrol_type not in {e["id"] for e in offered_enrol_types() if e["id"]}:
        raise C.AcadStackException("That enrolment type is not offered. Reload the page "
                                   "and choose one of the types shown.")


def _workflow_lists():
    """The lists of static_data.json, with the label_overrides setting applied."""
    sd = C.static_data_json()
    for lst, labels in ST.get("label_overrides").items():
        for e in sd.get(lst, []):
            e["value"] = labels.get(e["id"], e["value"])
    return sd


def static_data_dict():
    acs = __acad_sessions_nearby()
    sd = _workflow_lists()
    sd["EnrolTypes"] = offered_enrol_types(sd)
    sd["AcademicSessions"] = acs
    sd["CreditStructure"] = ST.get("credit_structure").split("-")
    sd["CalendarDateOrder"] = CALENDAR_DATE_ORDER
    sd["CourseGrades"] = [{"id": "", "value": "-Select-"}] + [
        {"id": g, "value": g} for g in valid_grades()]
    for v in DB_VOCABS:
        sd[v] = [{"id": "", "value": "-Select-"}]
    rows = M.VocabItem.select().where(M.VocabItem.is_deleted == False) \
        .order_by(M.VocabItem.vocab, M.VocabItem.sort_order, M.VocabItem.id)
    for r in rows:
        if r.vocab in DB_VOCABS:
            sd[r.vocab].append({"id": r.code, "value": r.label})
    # roster: the kinds of person a role's users count as, e.g. ["student"].
    sd["UserRoles"] = [{"id": "", "value": "-Select-", "roster": []}] + [
        {"id": r.code, "value": r.label,
         "roster": sorted(p.split(".", 1)[1] for p in P.perms_of(r.code) if p.startswith("roster."))}
        for r in M.Role.select().order_by(M.Role.id)]
    return sd


# Pairs of calendar dates where the first may not fall after the second.
# dates_save enforces them; Academic Events shows them as you type.
CALENDAR_DATE_ORDER = [
    ("COURSE_REG_S", "ADD_DROP_S"),
    ("ADD_DROP_S", "WITHDRAW_S"),
    ("CLASSES_S", "MINOR_EXAM_S"),
    ("MINOR_EXAM_E", "MAJOR_EXAM_S"),
    ("FEEDBACK_MID_S", "SHOW_MIDSEM_FB_S"),
    ("FEEDBACK_S", "SHOW_ENDSEM_FB_S"),
    ("GRADE_SUB_E", "RESULT_DECLARATION"),
]


def calendar_event_labels():
    """Label of every calendar event: the workflow events, then the university's
    CalendarEvents, hidden ones included because their dates are kept."""
    labels = {e["id"]: e["value"] for e in _workflow_lists()["WorkflowEvents"]}
    for r in M.VocabItem.select().where(M.VocabItem.vocab == "CalendarEvents"):
        labels.setdefault(r.code, r.label)
    return labels


def calendar_entry_label(event_code, labels):
    """Label of an academiccalendar row: an event's own code, or the code with
    _S or _E for the event's start or end date."""
    if event_code in labels:
        return labels[event_code]
    base, _, end = event_code.rpartition("_")
    if base in labels and end in ("S", "E"):
        return f"{labels[base]} {'starts' if end == 'S' else 'ends'}"
    return event_code


def academic_session_valid(ac_sess:str)->bool:
    return M.AcademicSession.select().where(M.AcademicSession.code == ac_sess).exists()


def session_start_dates(acad_sessions):
    """The SESSION_S date of each of the given academic sessions that has one."""
    rows = M.AcademicCalendar.select().where(
        (M.AcademicCalendar.event_code == "SESSION_S")
        & (M.AcademicCalendar.acad_session << list(acad_sessions)))
    return {r.acad_session: r.event_value for r in rows}


def session_order():
    """The position of every academic session in date order, as {code: index}."""
    codes = [r.code for r in M.AcademicSession.select(M.AcademicSession.code)]
    return {c: i for i, c in enumerate(TR.sort_sessions(codes, session_start_dates(codes)))}


# The class of the advisory locks on the saved credits data; within it, key 0
# is all of it and a student's id their rows.
CREDITS_LOCK = 30715


def lock_credits_data(student=None):
    """Holds until the transaction ends the lock on a student's saved credits
    data (studentcredits), or with no student on all of it. Generating a
    student's figures takes it before reading their grades, and deleting
    figures before reading the rows: a deletion can then not commit between
    generation's reading and its saving, which would leave figures computed
    from the old state. A transaction that takes both takes the lock on all
    of it first: after a student's, it could deadlock with generation."""
    if not M.db.in_transaction():
        raise RuntimeError("lock_credits_data needs a transaction: the lock ends with it.")
    if student is None:
        M.db.execute_sql("SELECT pg_advisory_xact_lock(%s, 0)", [CREDITS_LOCK])
    else:
        M.db.execute_sql("SELECT pg_advisory_xact_lock_shared(%s, 0)", [CREDITS_LOCK])
        M.db.execute_sql("SELECT pg_advisory_xact_lock(%s, %s)", [CREDITS_LOCK, student])


def delete_credits_data(where=None):
    """Deletes all the saved credits data, or the rows where, under the lock
    on all of it. Call it in the transaction that saves the change that made
    them stale."""
    lock_credits_data()
    query = M.StudentCredits.delete()
    (query if where is None else query.where(where)).execute()


def clear_credits_data_of_person(person, old_degree):
    """Deletes the saved credits data of the person's users if their program's
    level changed from that of old_degree: the level decides the grading
    schemes (grading_schemes_of)."""
    if degree_level(person.degree) != degree_level(old_degree):
        delete_credits_data(M.StudentCredits.student << M.User.select(M.User.id).where(
            M.User.person == person.id))


def clear_credits_data(ce, enrolment_changed=False):
    """Deletes the saved credits data (studentcredits) of the enrolment's
    student that a change to its grade or course credits, or with
    enrolment_changed to its type or status or its creation, may have made
    stale. Call it in the transaction that saves the change.

    The saved figures are the core ones of transcript.student_record. A
    session counts there in its semester: the student's latest regular
    session up to it with a confirmed core enrolment (or the first such, if
    none). A graded attempt counts in its own semester, a later one or, with
    the SGPA lock off, that of an earlier attempt at the course, repeats
    being resolved by course code: so the rows go from the semester of the
    first attempt at the course. A changed type or status may also make or
    unmake the session a semester, which moves the extra sessions after it
    to another semester: their rows go too. Semesters are then found
    without the course's own enrolments, which covers the state both before
    and after the change, whether or not it is saved yet."""
    student, code = ce.student_id, ce.course_offering.course.code
    lock_credits_data(student)
    rows = list(M.StudentCredits.select().where(M.StudentCredits.student == student))
    if not rows:
        return
    enrols = list(M.CourseEnrollment.select(M.CourseEnrollment, M.CourseOffering, M.Course)
                  .join(M.CourseOffering).join(M.Course)
                  .where(M.CourseEnrollment.student == student))
    sessions = {e.course_offering.acad_session for e in enrols} | {r.acad_session for r in rows}
    order = {s: i for i, s in enumerate(TR.sort_sessions(sessions, session_start_dates(sessions)))}
    kinds = {r.code: r.kind for r in M.AcademicSession.select()}
    regular = {s for s in sessions if kinds.get(s, "REG") == "REG"}
    semesters = [order[e.course_offering.acad_session] for e in enrols
                 if not (enrolment_changed and e.course_offering.course.code == code)
                 and e.enrol_type.strip().upper() == "C" and e.enrol_status.strip().upper() == "ENRO"
                 and e.course_offering.status.strip().upper() not in ("C", "D")
                 and e.course_offering.acad_session in regular]

    def semester_of(i):
        return max((n for n in semesters if n <= i), default=i)

    own = order[ce.course_offering.acad_session]
    starts = []
    if enrolment_changed:
        starts += [own] + [semester_of(order[s]) for s in sessions - regular if order[s] > own]
    # A grade change always touches a grade other than NA
    if not enrolment_changed or ce.grade != C.NO_GRADE:
        starts.append(semester_of(min(order[e.course_offering.acad_session] for e in enrols
                                      if e.course_offering.course.code == code)))
    start = min(starts)
    stale = [r.id for r in rows if order[r.acad_session] >= start]
    if stale:
        M.StudentCredits.delete().where(M.StudentCredits.id << stale).execute()


def grading_schemes_of(level, acad_sessions):
    """The grading scheme that applies to a student of this program level in
    each of the given sessions, as {session: scheme}. A program without a
    level is taken as PG."""
    schemes, order = ST.get("grading_schemes"), session_order()
    level = level or "PG"
    res = {}
    for s in acad_sessions:
        res[s] = TR.resolve_scheme(schemes, level, s, order)
        if res[s] is None:
            raise C.AcadStackException(
                f"No grading scheme applies to {level} students in session {s}.")
    return res


def grading_rules(level, acad_sessions):
    """The grade rules ({grade: entry}) of the grading scheme that applies to a
    student of this program level in each of the given sessions, as
    {session: rules}."""
    return {s: TR.grade_rules(scheme)
            for s, scheme in grading_schemes_of(level, acad_sessions).items()}


def scheme_grades():
    """Every grade of the grading schemes, in the order first seen."""
    grades = []
    for s in ST.get("grading_schemes"):
        grades += [g["grade"] for g in s["grades"] if g["grade"] not in grades]
    return grades


# Columns of the grades CSV; an evaluation component code can't be one of them.
# CODE (the course code) is in the downloaded grades and ignored on upload.
GRADE_CSV_COLUMNS = ("FIRST_NAME", "LAST_NAME", "ROLL_NO", "GRADE", "CODE")


def valid_grades():
    """The grades an enrolment may be given: no grade yet, or a scheme's grade."""
    return [C.NO_GRADE] + scheme_grades()


def allowed_grades(rules, enrol_type):
    """The grades an enrolment of this type may be given under the grade rules
    ({grade: entry}) of its student's scheme: no grade yet, or a grade of the
    rules; for an audit enrolment, only one allowed for audit."""
    return [C.NO_GRADE] + [g for g, r in rules.items()
                           if enrol_type != "A" or r["allowed_for_audit"]]


def credit_earning_rows():
    """Every (level, session, grade) whose grade earns credit, as three lists
    for SQL: (level, session, grade) IN (SELECT * FROM unnest(levels,
    sessions, grades))."""
    schemes, order = ST.get("grading_schemes"), session_order()
    rows = [(lvl, s, g) for lvl in VOCAB_ATTRS["Degrees"]["level"] for s in order
            for g, e in TR.grade_rules(TR.resolve_scheme(schemes, lvl, s, order)
                                       or {"grades": []}).items()
            if TR.earns_credit(e)]
    return [list(x) for x in zip(*rows)] or [[], [], []]


def check_grading_schemes(schemes):
    """Raises ValueError if a value for the grading_schemes setting names an
    unknown session, has a range that ends before it starts, has two ranges
    of a level that overlap without one being inside the other (so the
    narrowest is always clear), or changes the grades or policy of a closed
    session.
    A value of the wrong shape is left for settings.save to refuse."""
    if not ST.SETTINGS["grading_schemes"][1](schemes):
        return
    order = session_order()
    ranges = []
    for s in schemes:
        for code in (s["from_session"], s["until_session"]):
            if code is not None and code not in order:
                raise ValueError(f"Scheme {s['name']}: unknown academic session {code}.")
        lo, hi = TR.scheme_range(s, order)
        if lo > hi:
            raise ValueError(f"Scheme {s['name']} ends before it starts.")
        for t, t_lo, t_hi in ranges:
            if t["level"] != s["level"] or hi < t_lo or t_hi < lo:
                continue
            if (lo, hi) == (t_lo, t_hi) or not (
                    t_lo <= lo and hi <= t_hi or lo <= t_lo and t_hi <= hi):
                raise ValueError(f"Schemes {t['name']} and {s['name']} overlap; for the "
                                 "same level, one range must lie inside the other.")
        ranges.append((s, lo, hi))

    def rules_of(scheme):
        # What decides a student's results: the grades, in any order, and the
        # policy; not the name or range
        return scheme and {**{k: v for k, v in scheme.items()
                              if k not in ("name", "from_session", "until_session")},
                           "grades": TR.grade_rules(scheme)}

    old = ST.get("grading_schemes")
    closed = {r.acad_session for r in M.AcademicCalendar.select(M.AcademicCalendar.acad_session)
              .where(M.AcademicCalendar.event_code == "SESSION_CLOSED")}
    for acs in (c for c in order if c in closed):
        for lvl in VOCAB_ATTRS["Degrees"]["level"]:
            before = rules_of(TR.resolve_scheme(old, lvl, acs, order))
            if before is not None and \
                    before != rules_of(TR.resolve_scheme(schemes, lvl, acs, order)):
                raise ValueError(f"Session {acs} is closed, and this change alters the "
                                 f"grading rules of its {lvl} students.")


def check_degree_requirements(reqs):
    """Raises ValueError if a value for the degree_requirements setting names a
    program, department or course type not in its list, has a batch range that
    ends before it starts, has two sets of the same program and department
    whose batch ranges overlap (so a student matches at most one), or drops or
    moves a set that students are held to (Person.curriculum). A code
    hidden in its list is accepted if the stored value already uses it, so
    that hiding, say, a discontinued program leaves its sets savable. A value
    of the wrong shape is left for settings.save to refuse."""
    if not ST.SETTINGS["degree_requirements"][1](reqs):
        return
    stored = ST.get("degree_requirements")
    codes = {v: {r.code for r in M.VocabItem.select(M.VocabItem.code)
                 .where((M.VocabItem.vocab == v) & (M.VocabItem.is_deleted == False))}
             for v in ("Degrees", "Departments", "CourseTypes")}
    codes["Degrees"] |= {r["degree"] for r in stored}
    codes["Departments"] |= {r["dept"] for r in stored}
    codes["CourseTypes"] |= {c["category"] for r in stored for c in r["categories"]}
    seen = []
    for r in reqs:
        name = r["name"]
        if r["degree"] not in codes["Degrees"]:
            raise ValueError(f"{name}: unknown program {r['degree']}.")
        if r["dept"] not in codes["Departments"]:
            raise ValueError(f"{name}: unknown department {r['dept']}.")
        for c in r["categories"]:
            if c["category"] not in codes["CourseTypes"]:
                raise ValueError(f"{name}: unknown course type {c['category']}.")
        lo, hi = TR.batch_range(r)
        if lo > hi:
            raise ValueError(f"{name}: the batch range ends before it starts.")
        for t, t_lo, t_hi in seen:
            if (t["degree"], t["dept"]) == (r["degree"], r["dept"]) and lo <= t_hi and t_lo <= hi:
                raise ValueError(f"{t['name']} and {name} are for the same program and "
                                 "department, and their batch ranges overlap.")
        seen.append((r, lo, hi))
    # The students held to a set of their own (Person.curriculum) must still
    # be held to one that fits them. Only students the user details screen
    # reaches count: a deleted user, or one whose role is not a student's,
    # has no Curriculum field to clear. Deleting or un-studenting a user
    # clears it, but a role can lose roster.student in the permissions and
    # keep its users' sets, unchecked here. Left open, as unlikely and loud:
    # if such a set is dropped and the role regains roster.student, the
    # student's transcript reports the set missing until their Curriculum
    # is cleared, which the field, shown again, allows.
    held = (M.Person.select(M.Person.curriculum, M.Person.degree, M.Person.dept_name,
                            M.ORM.fn.COUNT(M.Person.id).alias("n"))
            .join(M.User, on=(M.User.person == M.Person.id))
            .where(M.Person.curriculum.is_null(False) & (M.User.is_deleted != True) &
                   M.User.role.in_(P.roles_with("roster.student")))
            .group_by(M.Person.curriculum, M.Person.degree, M.Person.dept_name))
    for p in held:
        error = curriculum_error(reqs, p.degree, p.dept_name, p.curriculum)
        if error:
            raise ValueError(f"{p.n} student(s) of {p.degree}, {p.dept_name} are held to set "
                             f"{p.curriculum}: {error} Change or clear their curriculum first.")


def curriculum_error(reqs, degree, dept, code):
    """Why a student of this program and department cannot be held to the
    degree requirement set with this code (Person.curriculum); None if they
    can: the set must be of their program, for their department or ALL."""
    req = next((r for r in reqs if r["code"] == code), None)
    if req is None:
        return f"there is no degree requirement set {code}."
    if req["degree"] != degree or req["dept"] not in (dept, "ALL"):
        return (f"set {code} is for {req['degree']}, {req['dept']}, not for "
                f"{degree}, {dept}.")
    return None


def static_data_item(item_key):
    sd = static_data_dict()
    return sd[item_key]


@P.require("app.access")
async def get_static_data():
    try:
        return ok_json(static_data_dict())
    except Exception as ex:
        msg = "Error when loading static data."
        logging.exception(msg)
        return error_json(msg)


@P.require("settings.manage")
async def get_settings():
    return ok_json(ST.all_settings())


@P.require("settings.manage")
async def save_setting():
    fd = await request.get_json(force=True)
    try:
        if fd.get("key") == "grading_schemes":
            check_grading_schemes(fd.get("value"))
        elif fd.get("key") == "degree_requirements":
            check_degree_requirements(fd.get("value"))
        with M.db.atomic():
            # Saved credits data computed under other grading rules is stale
            if fd.get("key") == "grading_schemes" and fd.get("value") != ST.get("grading_schemes"):
                delete_credits_data()
            ST.save(fd.get("key"), fd.get("value"))
    except ValueError as ex:
        return error_json(str(ex))
    return ok_json(ST.all_settings())


def all_vocab():
    items = {v: [] for v in DB_VOCABS}
    for r in M.VocabItem.select().where(M.VocabItem.vocab << DB_VOCABS) \
            .order_by(M.VocabItem.sort_order, M.VocabItem.id):
        items[r.vocab].append({"id": r.id, "code": r.code, "label": r.label,
                               "sort_order": r.sort_order, "attrs": r.attrs,
                               "is_deleted": r.is_deleted})
    return {"items": items, "attrs": VOCAB_ATTRS}


def _vocab_item_error(row, fd):
    """Why the list item can't be saved with the values in fd, or None."""
    code, label = row.code, fd.get("label")
    sort_order, attrs = fd.get("sort_order", row.sort_order), fd.get("attrs", row.attrs)
    declared = VOCAB_ATTRS.get(row.vocab, {})
    if row.id is None:
        max_len = min(f.max_length for f in (M.VocabItem.code, *VOCAB_CODE_COLUMNS[row.vocab]))
        if type(code) is not str or not 0 < len(code) <= max_len:
            return f"A {row.vocab} code must be 1 to {max_len} characters."
        if M.VocabItem.get_or_none((M.VocabItem.vocab == row.vocab) & (M.VocabItem.code == code)):
            return f"{row.vocab} already has the code {code}."
        if row.vocab == "CalendarEvents":
            # An event's dates are stored under its code and <code>_S/_E, so
            # these must not be the date codes of another event.
            dates = lambda c: {c, f"{c}_S", f"{c}_E"}
            taken = [c for c in calendar_event_labels() if dates(c) & dates(code)]
            if taken:
                return f"{code} clashes with the dates of the event {taken[0]}."
    elif fd.get("code") != row.code or fd.get("vocab") != row.vocab:
        return "The list and code of a saved item can't change."
    if type(label) is not str or not 0 < len(label.strip()) <= 200:
        return "The label must be 1 to 200 characters."
    if type(sort_order) is not int:
        return "The sort order must be a whole number."
    if type(attrs) is not dict:
        return "The attributes must be an object."
    for name, value in attrs.items():
        if name not in declared:
            return f"Unknown attribute {name} for {row.vocab}."
        allowed = declared[name]
        if type(value) is not str or (allowed and value not in allowed):
            return f"Invalid value for {name}: {value!r}."
    if row.vocab == "Departments" and row.code == "ALL" and fd.get("is_deleted"):
        return "The ALL department can't be hidden."


@P.require("settings.manage")
async def get_vocab():
    return ok_json(all_vocab())


@P.require("settings.manage")
async def save_vocab():
    """Adds a list item, or changes the label, sort order, attrs or hiding of
    the item with the given id."""
    try:
        fd = await request.get_json(force=True)
        if type(fd) is not dict:
            return error_json("Expected the list item as an object.")
        if fd.get("id"):
            row = M.VocabItem.get_or_none(M.VocabItem.id == int(fd["id"]))
            if row is None:
                return error_json("No such list item.")
        elif fd.get("vocab") in DB_VOCABS:
            code = fd.get("code")
            row = M.VocabItem(vocab=fd["vocab"], code=code.strip() if type(code) is str else code)
        else:
            return error_json(f"Unknown list: {fd.get('vocab')}")
        error = _vocab_item_error(row, fd)
        if error:
            return error_json(error)
        row.label = fd["label"].strip()
        row.sort_order = fd.get("sort_order", row.sort_order)
        row.attrs = fd.get("attrs", row.attrs)
        row.is_deleted = bool(fd.get("is_deleted", row.is_deleted))
        old_level = degree_level(row.code) if row.vocab == "Degrees" else None
        with M.db.atomic():
            save_entity(row)
            # A program's level decides its students' grading schemes
            if row.vocab == "Degrees" and degree_level(row.code) != old_level:
                delete_credits_data()
        return ok_json(all_vocab())
    except Exception as ex:
        msg = "Error when saving the list item."
        logging.exception(msg)
        return error_json(msg)


@P.require("settings.manage")
async def seed_vocab_defaults():
    """Adds the standard list items (default_data.py) that are missing, the
    timings of the slots it adds, and a feedback form of each type that has no
    active one. Existing items are left as they are."""
    added = {"items": 0, "slot_timings": 0, "feedback_forms": 0}
    try:
        with M.db.atomic():
            new_slots = set()
            for vocab, entries in DD.DEFAULT_VOCAB.items():
                rows = M.VocabItem.select().where(M.VocabItem.vocab == vocab)
                codes = {r.code for r in rows}
                order = max((r.sort_order for r in rows), default=0)
                for code, label, *attrs in entries:
                    if code in codes:
                        continue
                    order += 1
                    row = M.VocabItem(vocab=vocab, code=code, label=label,
                                      sort_order=order, attrs=attrs[0] if attrs else {})
                    error = _vocab_item_error(row, {"label": label})
                    if error:
                        raise ValueError(f"Default {vocab} item {code}: {error}")
                    save_entity(row)
                    added["items"] += 1
                    if vocab == "Degrees":
                        # Students of a program missing from the list were
                        # taken as PG (grading_schemes_of)
                        delete_credits_data()
                    if vocab == "CourseSlots":
                        new_slots.add(code)
            timed = {t.slot for t in M.CourseSlotTiming.select(M.CourseSlotTiming.slot)}
            for slot, day, start, end in DD.slot_timings():
                if slot in new_slots and slot not in timed:
                    save_entity(M.CourseSlotTiming(slot=slot, week_day=day,
                                                   start_time=start, end_time=end))
                    added["slot_timings"] += 1
            for form_type, (name, levels, questions) in DD.FEEDBACK_FORMS.items():
                if M.FeedbackForm.select().where((M.FeedbackForm.form_type == form_type)
                                                 & M.FeedbackForm.is_active).exists():
                    continue
                form = M.FeedbackForm(form_name=name, form_type=form_type,
                                      rating_levels=levels)
                save_entity(form)
                for question, is_rated, is_optional, is_text in questions:
                    save_entity(M.FeedbackQuestion(form=form, question=question,
                                                   is_rated=is_rated,
                                                   is_optional=is_optional, is_text=is_text))
                added["feedback_forms"] += 1
        return ok_json({**all_vocab(), "added": added})
    except Exception as ex:
        msg = "Error when adding the standard lists."
        logging.exception(msg)
        return error_json(msg)


@P.require(P.ADMIN_PERM)
async def get_permissions():
    return ok_json(P.all_grants())


@P.require(P.ADMIN_PERM)
async def save_role_permissions():
    fd = await request.get_json(force=True)
    try:
        P.save(fd.get("role"), fd.get("label"), fd.get("permissions"), P.current_actor())
    except ValueError as ex:
        return error_json(str(ex))
    return ok_json(P.all_grants())


def label_for_static_data_item(item_code, items_map):
    long_label = item_code
    for y in items_map:
        ct = item_code
        if ct == y["id"]:
            long_label = y["value"]
            break

    return long_label


def save_entity(obj: M.BaseModel, outside_request=False):
    """Persists the model instance in the DB.
    Args:
        obj (M.BaseModel): Model instance to persist.

    Returns:
        Any: PK of the record inserted in DB.
    """
    in_request = has_request_context() and not outside_request
    curr_user = logged_in_user() if in_request else None
    obj.txn_login_id = curr_user.login_id if curr_user else "None"
    obj.upd_ts = DT.now()
    obj.ins_ts = DT.now()
    return obj.save()


def update_entity(entity:Type[M.BaseModel], obj:M.BaseModel, exclude=[],
                  outside_request=False)->int:
    """Updates the supplied model in the DB.

    Args:
        entity (Type[M.BaseModel]): Type of the model being updated.
        obj (M.BaseModel): Model instance to update.
        exclude (list, optional): List of props/columns to skip. Defaults to [].
        outside_request (bool): Whether invoked outside of HTTP request context.

    Returns:
        int: No. of rows affected in DB.
    """
    txn_no = int(obj.txn_no)
    obj.txn_no = 1 + txn_no # For optimistic locking
    obj.upd_ts = DT.now()
    # Background tasks run without a request, so without a logged-in user.
    if has_request_context() and not outside_request:
        obj.txn_login_id = logged_in_user().login_id
    else:
        obj.txn_login_id = "Out of request"
    # We exclude the insert timestamp from the update
    exclude.append(getattr(entity, "ins_ts"))
    mdict = model_to_dict(obj, recurse=False, exclude=exclude)
    return entity.update(mdict).where(
        (entity.txn_no == obj.txn_no - 1) & # Optimistic locking check
        (entity.id == obj.id)).execute()


def ok_json(obj):
    return jsonify({"status": "OK", "body": obj})


def error_json(obj):
    return jsonify({"status": "ERROR", "body": obj})


def get_upload_folder(sub_dir=None):
    # Ensure that the uploads folder for this user exists
    uf = APP.config['upload_folder']
    if sub_dir:
        uf = os.path.join(uf, sub_dir)
    Path(uf).mkdir(parents=True, exist_ok=True)
    return uf


def get_upload_folder_for_user():
    # Ensure that the uploads folder for this user exists
    uf = os.path.join(APP.config['upload_folder'], session["user"]["login_id"])
    Path(uf).mkdir(parents=True, exist_ok=True)
    return uf


@P.require("app.access")
async def home():
    return ok_json("Welcome HOME!")


@P.require("users.view_active")
async def get_active_users():
    try:
        users = []
        for k in list(APP.active_users.keys()):
            v = APP.active_users.get(k)
            # Older than 30 minutes are inactive
            sec_since_last_access = (DT.now() - v).total_seconds()
            if sec_since_last_access < 1800:
                users.append("{0}. | Last access {1:.2f} min ago".format(k, sec_since_last_access/60))
            else:
                APP.active_users.pop(k, None)
        
        return ok_json(users)
    except Exception as ex:
        msg = "Failed to get active users."
        logging.exception(msg)
        return error_json(msg)


def update_active_users():
    if "user" in session:
        APP.active_users[C.this_user_name_login_id()] = DT.now()


def logout(send_response=True):
    APP.active_users.pop(C.this_user_name_login_id(), None)
    session.pop('user', None)
    if send_response:
        return ok_json("Logged out.")


def init_navbar_items(actor:P.Actor, degree_level:str)->Dict[str, Any]:
    """Builds the navigation menus for the given user. Each nav.json entry
    names the permission of the endpoint its page opens: a scoped code such
    as "fees.view:own" must be held exactly, a plain one at any scope.

    Args:
        actor (P.Actor): The logged-in user.
        degree_level (str): The level of the user's program; the PhD menu is
            shown to users who act only on their own records (students) only
            if it is PHD.

    Returns:
        Dict[str, Any]: JSON object containing the nav bar items.
    """
    try:
        with open(os.path.join(APP.root_path, "nav.json"), "r") as nd:
            nav = json.load(nd)
        links = []
        menus = {}
        for n in nav:
            perm = n.pop("perm")
            if not (actor.has(perm) if ":" in perm else actor.can(perm)):
                continue
            m = n.pop("menu")
            if m:
                if m.upper() == "PHD" and actor.own_records_only and degree_level != "PHD":
                    continue
                menus.setdefault(m, []).append(n)
            else:
                links.append(n)

        return {"menus": menus, "links": links}

    except Exception as ex:
        logging.exception("Error occurred when loading nav data.")


def __current_acad_sessions_with_dates(sem_only=True):
    sql_qry = C.sql_by_id("current_acad_sessions")
    cursor = C.db.execute_sql(sql_qry, [sem_only])
    cas = []
    for row in cursor.fetchall():
        # Row has: (acad_session, start_dt, end_dt)
        cas.append((row[0], row[1], row[2]))
    return cas


def current_acad_session_list(sem_only=True):
    casd = __current_acad_sessions_with_dates(sem_only)
    # Return the earliest starting acad session
    return [x[0] for x in casd]


def current_acad_session():
    casd = __current_acad_sessions_with_dates()
    # Return the earliest starting acad session; None between sessions
    return casd[0][0] if casd else None


def __acad_sessions_nearby():
    """The current session and the next two sessions starting after today."""
    sessions = []
    cas_list = __current_acad_sessions_with_dates()
    if cas_list:
        cas, start_dt, end_dt = cas_list[0]
        sessions.append({"id": cas, "value": f"current session ({start_dt} to {end_dt})"})
    cursor = C.db.execute_sql(C.sql_by_id("upcoming_sessions"))
    kinds = {e["id"]: e["value"] for e in _workflow_lists()["SessionKinds"]}
    for (code, kind), label in zip(cursor.fetchall(), ["upcoming session", "next session"]):
        if kind != "REG":
            label += f" ({kinds.get(kind, kind).lower()})"
        sessions.append({"id": code, "value": label})
    return sessions


def save_file_to_uploads_folder(file_category, data_bytes):
    file_folder = os.path.join(get_upload_folder(), file_category)
    Path(file_folder).mkdir(parents=True, exist_ok=True)
    file_name = str(uuid.uuid4()).replace("-", "")
    file_path = os.path.join(file_folder, file_name)
    with open(file_path, 'wb') as df:
        df.write(data_bytes)
    return file_name


def result_set_from_cursor(cursor):
    ncols = len(cursor.description)
    colnames = [cursor.description[i][0] for i in range(ncols)]
    results = []

    for row in cursor.fetchall():
        res = {}
        for i in range(ncols):
            res[colnames[i]] = row[i]
        results.append(res)
    
    return results


def db_result_to_excel(cursor):
    ncols = len(cursor.description)
    colnames = [cursor.description[i][0] for i in range(ncols)]
    result = []

    # Add the header row
    hdr_row = []
    for col_name in colnames:
        hdr_row.append(col_name)
    result.append(','.join(hdr_row))

    # Add the data rows
    for row in cursor.fetchall():
        row_data = []
        for i in range(ncols):
            row_data.append(row[i])
        result.append(','.join(map(str, row_data)))
    fp = BytesIO()
    fp.write('\n'.join(result).encode('utf-8'))
    fp.flush()
    fp.seek(0)
    return fp