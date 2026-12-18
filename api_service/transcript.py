"""SGPA, CGPA and earned-credit computation for transcripts.

Pure functions: they work only on the course rows passed in and never touch
the database or the session.
"""

import logging
import math

import common as C
from common import AcadStackException

# Enrolment types that earn credit
CREDIT_ENROL_TYPES = ("C", "CM", "CC")

# What a grade of a grading scheme does (its category):
# PASS: has points, counts in the GPAs and earns credit;
# FAIL: has points (usually 0), counts in the SGPA and earns no credit;
# CREDIT_NO_GPA: no points, earns credit but stays out of the GPAs (S, NP);
# EXCLUDED: no points, earns nothing and stays out of the GPAs (U, NF, I, W).
GRADE_CATEGORIES = ("PASS", "FAIL", "CREDIT_NO_GPA", "EXCLUDED")
# The categories whose grades have points
GRADED_CATEGORIES = ("PASS", "FAIL")


def earns_credit(rule):
    """Whether a grade rule (an entry of a grading scheme, or {} for a grade
    the scheme doesn't have) earns the course credits."""
    return rule.get("category") in ("PASS", "CREDIT_NO_GPA")


def sort_sessions(acad_sessions, start_dates):
    """The sessions in order of their start dates ({session: ISO date}); sessions
    without a start date go last, by name."""
    return sorted(acad_sessions,
                  key=lambda s: (s not in start_dates, start_dates.get(s, ""), s))


def scheme_range(scheme, order):
    """The positions (in order, {session: position}) of a grading scheme's first
    and last session; a range without a start or end is open at that end. A
    session missing from order gives None."""
    lo, hi = scheme["from_session"], scheme["until_session"]
    return (-math.inf if lo is None else order.get(lo),
            math.inf if hi is None else order.get(hi))


def resolve_scheme(schemes, level, acad_session, order):
    """The grade rules ({grade: entry}) of the scheme of this level whose
    session range contains the session, the narrowest one if several do; None
    if none does. order gives each session's position."""
    pos = order.get(acad_session)
    best, best_range = None, None
    for s in schemes:
        lo, hi = scheme_range(s, order)
        if s["level"] != level or lo is None or hi is None:
            continue
        covers = lo <= pos <= hi if pos is not None else (lo, hi) == (-math.inf, math.inf)
        if covers and (best is None or (lo, -hi) > (best_range[0], -best_range[1])):
            best, best_range = s, (lo, hi)
    return {g["grade"]: g for g in best["grades"]} if best else None


def course_credits(course):
    """The frozen credits of the enrolment, or else the last part of the
    course's credits (the C of L-T-P-S-C). Saving a course checks its parts
    against the credit_structure setting."""
    if course.get("credits") is not None:
        return round(float(course["credits"]), 2)
    credits = C.parse_number((course["ltp"] or "").split("-")[-1])
    if credits is None:
        raise AcadStackException(f"Credits missing for course {course["code"]}")
    return round(credits, 2)


def _credit_totals(courses, rules):
    """The credit and point sums behind the SGPA and CGPA of course rows, under
    the grade rules ({grade: entry} of a grading scheme) of their session."""
    ec, s_ec, pts_sgpa, pts_cgpa = 0, 0, 0, 0
    creg, creg_wo_audit, out_of_gpa = 0, 0, 0
    for c in courses:
        # Take only confirmed enrolments in finished courses
        if c["enrol_status"] != "ENRO":
            continue

        cc = course_credits(c)
        # Total registered credits
        creg += cc
        # Only credit courses count towards the GPAs and earned credits
        if c["enrol_type"] not in CREDIT_ENROL_TYPES:
            continue
        creg_wo_audit += cc

        # Rule of the grade secured in this course; a grade the scheme doesn't
        # have (such as NA, not graded yet) has no points and earns nothing.
        rule = rules.get(c["grade"], {})
        category = rule.get("category")

        # A grade without points leaves the SGPA; earned credit without a GPA
        # also leaves the CGPA.
        if category in ("CREDIT_NO_GPA", "EXCLUDED"):
            out_of_gpa += cc
        if earns_credit(rule):
            ec += cc
            if category == "CREDIT_NO_GPA":
                s_ec += cc

        if category in GRADED_CATEGORIES:
            pts_sgpa += rule["points"] * cc
            if category == "PASS":
                pts_cgpa += rule["points"] * cc
        else:
            logging.debug(f"Points not mapped for grade {c['grade']}!")

    return {"ec": ec, "s_ec": s_ec, "pts_sgpa": pts_sgpa, "pts_cgpa": pts_cgpa,
            "creg": creg, "creg_sgpa": creg_wo_audit - out_of_gpa}


def _ratio(points, credits):
    return round(points / credits, 2) if credits > 0 else 0


def session_gpa(courses, rules):
    """SGPA, earned credits and CGPA points of one session's course rows, under
    the grade rules ({grade: entry} of a grading scheme) of that session."""
    t = _credit_totals(courses, rules)
    return {"sgpa": _ratio(t["pts_sgpa"], t["creg_sgpa"]), "ec": t["ec"], "s_ec": t["s_ec"],
            "creg": t["creg"], "cgpa": _ratio(t["pts_cgpa"], t["ec"] - t["s_ec"]),
            "pts_cgpa": t["pts_cgpa"]}


def cumulative_gpa(sessions, rules):
    """For each session's course rows, in chronological order: its SGPA,
    earned and registered credits, and the cumulative earned credits (cec)
    and CGPA up to and including it. rules holds each session's grade rules,
    in the same order."""
    ec, pts_cgpa, s_ec = 0, 0, 0
    results = []
    for courses, session_rules in zip(sessions, rules):
        cg = session_gpa(courses, session_rules)
        pts_cgpa += cg["pts_cgpa"]
        s_ec += cg["s_ec"]
        ec += cg["ec"]
        results.append({"sgpa": cg["sgpa"], "ec": cg["ec"], "creg": cg["creg"],
                        "cec": ec,
                        "cgpa": round(pts_cgpa / (ec - s_ec), 2) if (ec - s_ec) > 0 else 0})
    return results


def batch_range(req):
    """The first and last entry year of a degree requirement set, as numbers; a
    range without a start or end is open at that end."""
    lo, hi = req["from_year"], req["until_year"]
    return (-math.inf if lo is None else int(lo), math.inf if hi is None else int(hi))


def resolve_requirement(reqs, degree, dept, year_of_entry):
    """The degree requirement set for a student of this program, department and
    entry year: one for the department beats one for ALL departments. None if
    no set's batch range holds the year, or the student has no entry year (a
    4-digit year)."""
    if not (year_of_entry or "").isdigit():
        return None
    year = int(year_of_entry)
    matches = [r for r in reqs if r["degree"] == degree and r["dept"] in (dept, "ALL") and
               batch_range(r)[0] <= year <= batch_range(r)[1]]
    return next((r for r in matches if r["dept"] == dept), None) or \
        next((r for r in matches if r["dept"] == "ALL"), None)


def _line(required, earned):
    earned = round(earned, 2)
    return {"required": required, "earned": earned, "met": earned >= required}


def _audit_credits(course):
    """The credits of an audited course, or 0 if they are not known: an audit
    course without credits must not stop the transcript."""
    try:
        return course_credits(course)
    except AcadStackException:
        logging.warning(f"Credits missing for audited course {course['code']}; counted as 0.")
        return 0


def requirement_status(req, rows, courses_of, rules):
    """How far a student's record meets a degree requirement set.

    rows: the transcript's course rows (semester_view), each course once with
    its best attempt; a row's credits count in the total, and under its course
    type when it earned credit. The type is the attempt's own (cc_category);
    an attempt in an offering not categorised for the student, such as a
    repeat in a summer term, takes that of the latest other attempt that has
    one. courses_of: {session: course rows}, sessions in date order, of which
    the confirmed audit enrolments count toward the audit credits, each course
    once, when their grade earns credit under the session's grade rules
    (rules: {session: grade rules}); an audited course without credits counts 0.

    Returns the total, audit and per-course-type lines ({required, earned,
    met}) and whether all are met."""
    category_of = {c["code"]: c["cc_category"] for courses in courses_of.values()
                   for c in courses
                   if c["enrol_type"] in CREDIT_ENROL_TYPES and c["enrol_status"] == "ENRO"
                   and c.get("cc_category")}
    earned = [r for r in rows if r["cleared"]]
    by_type = {}
    for r in earned:
        category = r.get("cc_category") or category_of.get(r["code"])
        if category:
            by_type[category] = by_type.get(category, 0) + r["credit"]
    audited = {c["code"]: _audit_credits(c) for s, courses in courses_of.items()
               for c in courses
               if c["enrol_type"] == "A" and c["enrol_status"] == "ENRO" and
               earns_credit(rules[s].get(c["grade"], {}))}
    status = {
        "total": _line(req["min_total_credits"], sum(r["credit"] for r in earned)),
        "audit": _line(req["min_audit_credits"], sum(audited.values())),
        "categories": [dict(_line(c["min_credits"], by_type.get(c["category"], 0)),
                            category=c["category"]) for c in req["categories"]]}
    status["met"] = all(line["met"] for line in
                        (status["total"], status["audit"], *status["categories"]))
    return status


def roman(n):
    """n (1 or more) in Roman numerals, as grade cards number semesters."""
    out = ""
    for value, numeral in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
                           (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
                           (5, "V"), (4, "IV"), (1, "I")):
        count, n = divmod(n, value)
        out += numeral * count
    return out


def semester_view(sessions, courses_of, additional, rules):
    """The student's record by semester, each course once, as grade cards and
    transcripts print it.

    sessions: the student's sessions in date order; courses_of: {session:
    course rows}; additional: the codes of the additional sessions among them
    (summer terms, re-exams, ...); rules: {session: grade rules}.

    The regular sessions with a confirmed credit enrolment are semesters 1, 2,
    ... in date order. A course appears once, in the semester of its first
    attempt (one taken first in an additional session belongs to the semester
    before it), with the last attempt that earned credit, else the last
    attempt; passed_in is that attempt's session and starred marks a course
    attempted more than once. Attempts without a grade (NA: not graded, or
    hidden from the student) are left out. Each row counts under the grade
    rules of its own session.

    Returns {"semester_of": {regular session: semester}, "semesters": [...]},
    the semesters in order, those without courses left out, each with its
    courses (by code), registered credits (creg), earned credits (ec), grade
    points (pts), SGPA, and the cumulative earned credits (cec), grade points
    (cum_pts) and CGPA up to it."""
    rows = [(s, c) for s in sessions for c in courses_of.get(s, [])
            if c["enrol_status"] == "ENRO" and c["enrol_type"] in CREDIT_ENROL_TYPES]
    regular = [s for s in sessions if s not in additional and any(rs == s for rs, _ in rows)]
    semester_of = {s: n for n, s in enumerate(regular, start=1)}

    def semester_for(session):
        before = sessions[:sessions.index(session) + 1]
        return next((semester_of[s] for s in reversed(before) if s in semester_of), 1)

    def passed(session, course):
        return earns_credit(rules[session].get(course["grade"], {}))

    attempts = {}
    for s, c in rows:
        if c["grade"] != C.NO_GRADE:
            attempts.setdefault(c["code"], []).append((s, c))

    by_semester = {}
    for tries in attempts.values():
        cleared = [t for t in tries if passed(*t)]
        session, course = (cleared or tries)[-1]
        by_semester.setdefault(semester_for(tries[0][0]), []).append(
            {**course, "credit": course_credits(course), "passed_in": session,
             "starred": len(tries) > 1, "cleared": bool(cleared),
             "totals": _credit_totals([course], rules[session])})

    semesters, cum = [], {"ec": 0, "s_ec": 0, "pts_cgpa": 0}
    for n in sorted(by_semester):
        courses = sorted(by_semester[n], key=lambda c: c["code"])
        t = {k: sum(c["totals"][k] for c in courses) for k in courses[0]["totals"]}
        for k in cum:
            cum[k] += t[k]
        semesters.append({
            "semester": n, "roman": roman(n), "courses": [{k: v for k, v in c.items() if k != "totals"}
                                       for c in courses],
            "creg": t["creg"], "ec": t["ec"], "pts": t["pts_sgpa"],
            "sgpa": _ratio(t["pts_sgpa"], t["creg_sgpa"]),
            "cec": cum["ec"], "cum_pts": cum["pts_cgpa"],
            "cgpa": _ratio(cum["pts_cgpa"], cum["ec"] - cum["s_ec"])})
    return {"semester_of": semester_of, "semesters": semesters}
