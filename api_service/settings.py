"""The known settings, their defaults, and the checks their values must pass.

A setting with no row in the Setting table has its default. Values are cached
in this process (the app runs as a single process); saving a value clears the
cache, so a value changed directly with SQL is seen after a restart.
"""

import logging
import math
import re

import common as C
import models as M


def _int_between(lo, hi):
    return lambda v: type(v) is int and lo <= v <= hi


def _codes(list_name):
    return {e["id"] for e in C.static_data_json().get(list_name, []) if e["id"]}


def _label_overrides_valid(v):
    # {list: {code: label}} for the workflow lists of static_data.json
    return type(v) is dict and all(
        type(labels) is dict and labels.keys() <= _codes(lst) and
        all(type(l) is str and l.strip() for l in labels.values())
        for lst, labels in v.items())


def _text(v):
    return type(v) is str and v == v.strip()


def _email_valid(v):
    return type(v) is str and re.fullmatch(r"[^@\s,]+@[^@\s,]+", v) is not None


_SCHEME_KEYS = {"name", "level", "from_session", "until_session", "grades"}
_GRADE_FLAGS = {"earns_credit", "in_cgpa", "credit_without_gpa", "excluded_from_gpa",
                "allowed_for_audit"}


def _grade_valid(g):
    # Grades are stored in a 2-character column, upper case as uploaded.
    return (type(g) is dict and g.keys() == {"grade", "points"} | _GRADE_FLAGS and
            type(g["grade"]) is str and 1 <= len(g["grade"]) <= 2 and
            g["grade"] == g["grade"].strip().upper() and g["grade"] != C.NO_GRADE and
            (g["points"] is None or (type(g["points"]) in (int, float) and
                                     math.isfinite(g["points"]) and g["points"] >= 0)) and
            all(type(g[f]) is bool for f in _GRADE_FLAGS) and
            # A grade counted in the CGPA has points and earns credit. A grade
            # has points exactly when it counts in the GPAs: one without is
            # kept out of them (credit without GPA, or excluded from GPA).
            (not g["in_cgpa"] or (g["points"] is not None and g["earns_credit"])) and
            (g["points"] is None) == (g["credit_without_gpa"] or g["excluded_from_gpa"]))


def _grading_schemes_valid(v):
    # The shape only; the session ranges are checked when the setting is saved
    # (api_common.check_grading_schemes).
    from api_common import VOCAB_ATTRS
    return type(v) is list and all(
        type(s) is dict and s.keys() == _SCHEME_KEYS and
        type(s["name"]) is str and s["name"].strip() and
        s["level"] in VOCAB_ATTRS["Degrees"]["level"] and
        all(c is None or (type(c) is str and c) for c in (s["from_session"], s["until_session"])) and
        type(s["grades"]) is list and s["grades"] and all(_grade_valid(g) for g in s["grades"]) and
        len({g["grade"] for g in s["grades"]}) == len(s["grades"])
        for s in v)


_REQUIREMENT_KEYS = {"name", "degree", "dept", "from_year", "until_year",
                     "min_total_credits", "min_audit_credits", "categories"}


def _credits_valid(v):
    # At most 2 decimals, as earned credits are rounded (transcript.course_credits)
    return type(v) in (int, float) and math.isfinite(v) and v >= 0 and round(v, 2) == v


def _degree_requirements_valid(v):
    # The shape only; the codes and batch ranges are checked when the setting
    # is saved (api_common.check_degree_requirements).
    return type(v) is list and all(
        type(r) is dict and r.keys() == _REQUIREMENT_KEYS and
        type(r["name"]) is str and r["name"].strip() and
        all(type(r[k]) is str and r[k] for k in ("degree", "dept")) and
        all(y is None or (type(y) is str and re.fullmatch(r"\d{4}", y))
            for y in (r["from_year"], r["until_year"])) and
        _credits_valid(r["min_total_credits"]) and _credits_valid(r["min_audit_credits"]) and
        type(r["categories"]) is list and all(
            type(c) is dict and c.keys() == {"category", "min_credits"} and
            type(c["category"]) is str and c["category"] and _credits_valid(c["min_credits"])
            for c in r["categories"]) and
        len({c["category"] for c in r["categories"]}) == len(r["categories"])
        for r in v)


def ten_point_scheme(level):
    """The 10-point grading scheme of a program level (UG, PG or PHD), for every
    session; the default of the grading_schemes setting."""
    def g(grade, points=None, earns=False, cgpa=False, wo_gpa=False, excl=False,
          audit=False):
        return {"grade": grade, "points": points, "earns_credit": earns,
                "in_cgpa": cgpa, "credit_without_gpa": wo_gpa,
                "excluded_from_gpa": excl, "allowed_for_audit": audit}
    phd = level == "PHD"
    grades = [g(x, p, earns=True, cgpa=True) for x, p in
              (("A", 10), ("A-", 9), ("B", 8), ("B-", 7), ("C", 6), ("C-", 5))]
    # PhD students earn no credit for D, and none for S (which still has no GPA);
    # only UG students earn credit for NP. NP and NF, like S and U, stay out of
    # the GPAs, also on a credit enrolment.
    grades += [g("D", 4, earns=not phd, cgpa=not phd), g("E", 2), g("F", 0),
               g("NP", earns=level == "UG", wo_gpa=True, audit=True),
               g("NF", excl=True, audit=True),
               g("I", excl=True, audit=True), g("W", excl=True, audit=True),
               g("S", earns=not phd, wo_gpa=True), g("U", excl=True)]
    return {"name": f"10-point {level}", "level": level, "from_session": None,
            "until_session": None, "grades": grades}


# key: (default, check, description)
SETTINGS = {
    "max_credits": (24, _int_between(1, 100),
                    "Most credits a student may enrol for in a session."),
    "credit_structure": ("L-T-P-S-C",
                         lambda v: type(v) is str and
                         all(re.fullmatch(r"[^\s-]+", p) for p in v.split("-")),
                         "Labels of the parts of a course's credits, separated by '-'; "
                         "the last part is the credits."),
    "face_match_tolerance": (0.45, lambda v: type(v) in (int, float) and 0 < v <= 1,
                             "Face-match tolerance for photo attendance; lower is stricter."),
    "lockout_limit": (5, _int_between(1, 100),
                      "Wrong password-reset keys (and keys issued) per login before lockout."),
    "page_size": (25, _int_between(1, 500),
                  "Rows per page in search results."),
    "fees_check_enabled": (True, lambda v: type(v) is bool,
                           "Students must submit fee payment details before enrolling."),
    "results_need_feedback": (False, lambda v: type(v) is bool,
                              "Students see a session's results only after submitting "
                              "end-semester feedback for every instructor of their credit "
                              "courses; applies to sessions with end-semester feedback dates."),
    "label_overrides": ({}, _label_overrides_valid,
                        "Labels shown for workflow codes, as {list: {code: label}}."),
    # Credit ("C") stays offered: bulk enrolment creates credit enrolments.
    "hidden_enrol_types": ([], lambda v: type(v) is list and all(
                               type(c) is str and c in _codes("EnrolTypes") - {"C"} for c in v),
                           "Enrolment types that are not offered."),
    "institute_name": ("", _text, "Name of the institute, printed on degree certificates."),
    "institute_place": ("", _text, "Place of the institute, printed on certificates."),
    "terms_per_year": (2, _int_between(1, 12),
                       "Regular sessions (semesters) in a year of study; grade cards print "
                       "the year of study from it."),
    "app_url": ("", lambda v: _text(v) and (v == "" or re.fullmatch(r"https?://\S+", v) is not None),
                "Web address of this application, given to users in emails."),
    "terms_url": ("", lambda v: _text(v) and (v == "" or re.fullmatch(r"https?://\S+", v) is not None),
                 "Terms-of-use page shown at login; blank hides the link."),
    "guide_url": ("", lambda v: _text(v) and (v == "" or re.fullmatch(r"https?://\S+", v) is not None),
                 "User-guide page linked at login and in the Help menu; blank hides the link."),
    "grades_instructions_url": ("", lambda v: _text(v) and (v == "" or re.fullmatch(r"https?://\S+", v) is not None),
                               "Page shown on the grade upload screen with the current session's "
                               "extra instructions; blank shows none."),
    "help_email": ("", lambda v: v == "" or _email_valid(v),
                   "Address for help requests; also receives access-violation alerts."),
    "broadcast_emails": ([], lambda v: type(v) is list and all(_email_valid(a) for a in v),
                         "Addresses that receive the academic calendar alerts."),
    "grading_schemes": ([ten_point_scheme(l) for l in ("UG", "PG", "PHD")],
                        _grading_schemes_valid,
                        "Grades and their rules, per program level and range of sessions."),
    "degree_requirements": ([], _degree_requirements_valid,
                            "Credits a degree requires, in total, by course type and in "
                            "audit courses, per program, department and range of batches."),
}

_cache = {}


def get(key):
    if key not in _cache:
        default, check, _ = SETTINGS[key]
        row = M.Setting.get_or_none(M.Setting.key == key)
        value = default
        if row is not None:
            if check(row.value):
                value = row.value
            else:
                logging.error(f"Invalid stored value {row.value!r} for setting {key}; "
                              f"using the default {default!r}.")
        _cache[key] = value
    return _cache[key]


def save(key, value):
    """Stores a value after checking it. Raises ValueError if it is invalid."""
    if key not in SETTINGS:
        raise ValueError(f"Unknown setting: {key}")
    if not SETTINGS[key][1](value):
        raise ValueError(f"Invalid value for {key}: {value!r}")
    (M.Setting.insert(key=key, value=value)
        .on_conflict(conflict_target=[M.Setting.key],
                     update={M.Setting.value: value, M.Setting.upd_ts: M.DT.now(),
                             M.Setting.txn_no: M.Setting.txn_no + 1})
        .execute())
    _cache.clear()


def all_settings():
    return [{"key": k, "value": get(k), "default": d, "description": desc}
            for k, (d, _, desc) in SETTINGS.items()]
