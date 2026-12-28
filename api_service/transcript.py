"""SGPA, CGPA and earned-credit computation for transcripts.

Pure functions: they work only on the course rows passed in and never touch
the database or the session.
"""

import logging
import math
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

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

# The policy settings of a grading scheme (see student_record)
REPEAT_POLICIES = ("LATEST", "BEST", "CUMULATIVE")
FULL_REPEAT_SGPA = ("ORIGINAL", "OWN")
ROUNDING_METHODS = {"HALF_UP": ROUND_HALF_UP, "TRUNCATE": ROUND_DOWN}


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


def grade_rules(scheme):
    """The grades of a grading scheme, as {grade: entry}."""
    return {g["grade"]: g for g in scheme["grades"]}


def resolve_scheme(schemes, level, acad_session, order):
    """The grading scheme of this level whose session range contains the
    session, the narrowest one if several do; None if none does. order gives
    each session's position."""
    pos = order.get(acad_session)
    best, best_range = None, None
    for s in schemes:
        lo, hi = scheme_range(s, order)
        if s["level"] != level or lo is None or hi is None:
            continue
        covers = lo <= pos <= hi if pos is not None else (lo, hi) == (-math.inf, math.inf)
        if covers and (best is None or (lo, -hi) > (best_range[0], -best_range[1])):
            best, best_range = s, (lo, hi)
    return best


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


def batch_range(req):
    """The first and last entry year of a degree requirement set, as numbers; a
    range without a start or end is open at that end."""
    lo, hi = req["from_year"], req["until_year"]
    return (-math.inf if lo is None else int(lo), math.inf if hi is None else int(hi))


def resolve_requirement(reqs, degree, dept, year_of_entry, curriculum=None):
    """The degree requirement set for a student of this program, department and
    entry year: the set whose code is curriculum (the student's own,
    Person.curriculum) if given, else the one whose batch range holds the year,
    one for the department beating one for ALL departments. None if no set's
    batch range holds the year, or the student has no entry year (a 4-digit
    year)."""
    if curriculum:
        # Saving a student or the sets keeps it naming a set that fits them
        # (api_common.curriculum_error); a missing one is a broken invariant.
        req = next((r for r in reqs if r["code"] == curriculum), None)
        if req is None:
            raise AcadStackException(f"Degree requirement set {curriculum} not found.")
        return req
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

    rows: the courses of the student's record (student_record), each once; a
    course's credits count in the total, and under its course type, when it
    was cleared. The type is that of its passing attempt (cc_category);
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


def _round(value, scheme):
    """value (a Decimal) under the scheme's rounding rule, as a float."""
    r = scheme["rounding"]
    return float(value.quantize(Decimal(1).scaleb(-r["decimals"]),
                                rounding=ROUNDING_METHODS[r["method"]]))


def _gpa(attempts, scheme):
    """The grade points, credits and GPA of graded attempts; the GPA is None
    (N/A) when there are no credits. Full precision until the final rounding."""
    points = sum((a["points"] * a["credits"] for a in attempts), Decimal(0))
    credits = sum((a["credits"] for a in attempts), Decimal(0))
    return float(points), float(credits), _round(points / credits, scheme) if credits else None


def _kept(attempts, repeat_policy):
    """The graded attempts that count in the CGPA under the repeat policy, the
    attempts in date order: LATEST keeps each course's last attempt, BEST its
    highest-point one (the later one on a tie), CUMULATIVE every attempt."""
    if repeat_policy == "CUMULATIVE":
        return attempts
    kept = {}
    for a in attempts:
        if repeat_policy == "LATEST" or a["points"] >= kept.get(a["code"], a)["points"]:
            kept[a["code"]] = a
    return list(kept.values())


def student_record(sessions, courses_of, kinds, scheme_of):
    """The student's record by semester: the one computation behind every
    SGPA, CGPA and credit figure (docs/gpa-engine-spec.md).

    sessions: the student's sessions in date order; courses_of: {session:
    course rows}; kinds: {session: ADDITIONAL or SUPPLEMENTARY} for the extra
    sessions, the others being REG; scheme_of: {session: grading scheme}.

    Only confirmed credit enrolments count. An attempt is scored under the
    grades of its own session's scheme; a PASS in a SUPPLEMENTARY session
    gets at most that scheme's supplementary_cap points, and takes the
    credits of the course's earlier attempt if it has none. Ungraded (NA)
    attempts are left out.

    The regular sessions with a credit enrolment are semesters 1, 2, ...;
    an extra session belongs to the semester before it (to the first if
    none). Semester k's scheme (that of its regular session) decides its
    SGPA, CGPA and rounding:
    - sgpa_lock on: semester k's SGPA counts the PASS and FAIL attempts of
      its regular session; those of its extra sessions count in the CGPA
      only.
    - sgpa_lock off: the extra sessions' attempts count in semester k's SGPA
      too. A later pass of a course failed in semester k replaces the F in
      semester k's SGPA, and from then on counts in semester k's figures:
      always when taken in an extra session, and when taken in a later
      regular semester under full_repeat_sgpa ORIGINAL (under OWN it counts
      in its own semester, beside the F). A failed attempt that would
      replace the F changes nothing and counts in no SGPA.
    The CGPA of semester k counts the attempts that count in semesters 1 to
    k, each course resolved under repeat_policy, leaving out FAIL attempts
    without fails_in_cgpa.

    Returns {"semester_of": {regular session: semester}, "semesters": [...],
    "attempts": [...], "courses": [...]}:
    - each semester with attempts, in order: its number and roman numeral;
      the SGPA and CGPA (None for N/A), and the decimals of their rounding
      rule; its registered credits (creg, the
      SGPA's credits), earned credits (ec), grade points (pts); the
      cumulative registered credits (cum_creg, the CGPA's credits), earned
      credits (cec, each course once, if passed) and grade points
      (cum_pts); the active backlogs (courses whose last attempt with a
      result is a FAIL); and the course rows to print (courses). With
      show_all_attempts (the scheme of the course's first semester), every
      attempt is printed, in the semester where it counts; without it, each
      course once, in its first semester, with the attempt kept under that
      semester's repeat_policy (the closed-session check then guards it).
      A row is the course row plus its credit, passed_in (its session),
      starred (the course was attempted more than once), cleared (some
      attempt earned credit) and mark: REPLACED for a failed attempt whose
      place in the SGPA a later pass took, NOT_IN_SGPA for another graded
      attempt that counts in no SGPA, else None;
    - each attempt: session, code, id (the course row's), category (that of
      its grade; None for a grade the scheme lacks), the semester whose SGPA
      it counts in (sgpa_semester, or None) and replaced;
    - each course once: code, credit, cleared, cleared_in (the session of
      its last pass) and cc_category (that of its last pass, else of its
      last attempt; None if not categorised)."""
    kinds = {s: kinds.get(s, "REG") for s in sessions}
    credit_rows = [(s, c) for s in sessions for c in courses_of.get(s, [])
                   if c["enrol_status"] == "ENRO" and c["enrol_type"] in CREDIT_ENROL_TYPES]
    regular = [s for s in sessions if kinds[s] == "REG" and any(rs == s for rs, _ in credit_rows)]
    semester_of = {s: n for n, s in enumerate(regular, start=1)}

    def semester_for(session):
        before = sessions[:sessions.index(session) + 1]
        return next((semester_of[s] for s in reversed(before) if s in semester_of), 1)

    # Semester k's scheme: that of its regular session, or of its first session
    sem_scheme = {}
    for s in sessions:
        sem_scheme.setdefault(semester_for(s), scheme_of[s])
    for s, n in semester_of.items():
        sem_scheme[n] = scheme_of[s]

    # Step 1: score each attempt
    attempts, credits_of = [], {}
    for s, c in credit_rows:
        if c["grade"] == C.NO_GRADE:
            continue
        rule = grade_rules(scheme_of[s]).get(c["grade"], {})
        category = rule.get("category")
        credits = Decimal(str(course_credits(c)))
        if credits == 0 and kinds[s] == "SUPPLEMENTARY":
            credits = credits_of.get(c["code"], credits)
        if credits:
            credits_of[c["code"]] = credits
        points = Decimal(str(rule["points"])) if category in GRADED_CATEGORIES else None
        cap = scheme_of[s]["supplementary_cap"]
        if category == "PASS" and kinds[s] == "SUPPLEMENTARY" and cap is not None:
            points = min(points, Decimal(str(cap)))
        attempts.append({"session": s, "row": c, "code": c["code"], "credits": credits,
                         "category": category, "points": points, "earns": earns_credit(rule),
                         "own": semester_for(s), "sgpa": None, "replaced": False})

    # Step 2: the SGPA each graded attempt counts in
    replaceable = {}  # code: its failed attempt in the SGPA of a lock-off semester
    for a in attempts:
        if a["category"] not in GRADED_CATEGORIES:
            continue
        own, regular_attempt = a["own"], kinds[a["session"]] == "REG"
        failed = replaceable.get(a["code"])
        if failed and (not regular_attempt or
                       sem_scheme[failed["sgpa"]]["full_repeat_sgpa"] == "ORIGINAL"):
            if a["category"] == "PASS":
                a["sgpa"], failed["sgpa"], failed["replaced"] = failed["sgpa"], None, True
                del replaceable[a["code"]]
            continue
        locked = sem_scheme[own]["sgpa_lock"]
        if regular_attempt or not locked:
            a["sgpa"] = own
        if a["category"] == "PASS":
            replaceable.pop(a["code"], None)
        elif a["sgpa"] is not None and not locked:
            replaceable[a["code"]] = a
    for a in attempts:
        # The semester whose figures the attempt counts in
        a["home"] = a["own"] if a["sgpa"] is None else a["sgpa"]

    # The rows to print, by semester
    tries_of = {}
    for a in attempts:
        tries_of.setdefault(a["code"], []).append(a)
    printed = {}
    for code, tries in tries_of.items():
        first = tries[0]["own"]
        cleared = any(t["earns"] for t in tries)
        if sem_scheme[first]["show_all_attempts"]:
            shown = [(t["home"], t) for t in tries]
        else:
            graded = [t for t in tries if t["category"] in GRADED_CATEGORIES]
            if graded:
                pick = _kept(graded, sem_scheme[first]["repeat_policy"])[-1]
            else:
                pick = ([t for t in tries if t["earns"]] or tries)[-1]
            shown = [(first, pick)]
        for n, t in shown:
            printed.setdefault(n, []).append(
                {**t["row"], "credit": float(t["credits"]), "passed_in": t["session"],
                 "starred": len(tries) > 1, "cleared": cleared,
                 "mark": "REPLACED" if t["replaced"] else
                 "NOT_IN_SGPA" if t["category"] in GRADED_CATEGORIES and t["sgpa"] is None
                 else None})

    # Steps 3 to 6: the figures of each semester
    order = {s: i for i, s in enumerate(sessions)}
    semesters = []
    for n in sorted({a["own"] for a in attempts} | {a["home"] for a in attempts}):
        scheme = sem_scheme[n]
        pts, creg, sgpa = _gpa([a for a in attempts if a["sgpa"] == n], scheme)
        upto = [a for a in attempts if a["home"] <= n]
        graded = [a for a in upto if a["category"] in GRADED_CATEGORIES]
        in_cgpa = [a for a in _kept(graded, scheme["repeat_policy"])
                   if scheme["fails_in_cgpa"] or a["category"] == "PASS"]
        cum_pts, cum_creg, cgpa = _gpa(in_cgpa, scheme)
        passed = {a["code"]: a["credits"] for a in upto if a["earns"]}
        last_result = {a["code"]: a["category"] for a in upto
                       if a["category"] in ("PASS", "FAIL", "CREDIT_NO_GPA")}
        semesters.append({
            "semester": n, "roman": roman(n), "decimals": scheme["rounding"]["decimals"],
            "courses": sorted(printed.get(n, []),
                              key=lambda r: (r["code"], order[r["passed_in"]])),
            "creg": creg, "ec": float(sum(a["credits"] for a in attempts
                                          if a["home"] == n and a["earns"])),
            "pts": pts, "sgpa": sgpa,
            "cum_creg": cum_creg, "cec": float(sum(passed.values())), "cum_pts": cum_pts,
            "cgpa": cgpa,
            "backlogs": sorted(code for code, cat in last_result.items() if cat == "FAIL")})

    courses = []
    for code, tries in tries_of.items():
        passes = [t for t in tries if t["earns"]]
        last = (passes or tries)[-1]
        courses.append({
            "code": code, "credit": float(last["credits"]), "cleared": bool(passes),
            "cleared_in": passes[-1]["session"] if passes else None,
            "cc_category": last["row"].get("cc_category")})
    return {"semester_of": semester_of, "semesters": semesters, "courses": courses,
            "attempts": [{"session": a["session"], "code": a["code"], "id": a["row"].get("id"),
                          "category": a["category"], "sgpa_semester": a["sgpa"],
                          "replaced": a["replaced"]}
                         for a in attempts]}
