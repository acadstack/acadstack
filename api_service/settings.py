"""The known settings, their defaults, and the checks their values must pass.

A setting with no row in the Setting table has its default. Values are cached
in this process (the app runs as a single process); saving a value clears the
cache, so a value changed directly with SQL is seen after a restart. Code that
saves in a transaction clears it again after the commit: until then another
thread reads, and caches, the old value.
"""

import logging
import math
import re

import common as C
import models as M
import transcript as TR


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


_SCHEME_KEYS = {"name", "level", "from_session", "until_session", "grades", "repeat_policy",
                "fails_in_cgpa", "sgpa_lock", "full_repeat_sgpa", "show_all_attempts",
                "supplementary_cap", "rounding"}
_GRADE_KEYS = {"grade", "points", "category", "allowed_for_audit"}


def _points(v):
    return type(v) in (int, float) and math.isfinite(v) and v >= 0


def _grade_valid(g):
    # Grades are stored in a 2-character column, upper case as uploaded.
    return (type(g) is dict and g.keys() == _GRADE_KEYS and
            type(g["grade"]) is str and 1 <= len(g["grade"]) <= 2 and
            g["grade"] == g["grade"].strip().upper() and g["grade"] != C.NO_GRADE and
            g["category"] in TR.GRADE_CATEGORIES and type(g["allowed_for_audit"]) is bool and
            # A grade has points exactly when it counts in the GPAs (PASS, FAIL).
            ((g["points"] is None) if g["category"] not in TR.GRADED_CATEGORIES else
             _points(g["points"])))


def _policy_valid(s):
    # The settings of transcript.student_record
    r = s["rounding"]
    return (s["repeat_policy"] in TR.REPEAT_POLICIES and
            s["full_repeat_sgpa"] in TR.FULL_REPEAT_SGPA and
            all(type(s[k]) is bool for k in ("fails_in_cgpa", "sgpa_lock", "show_all_attempts")) and
            (s["supplementary_cap"] is None or _points(s["supplementary_cap"])) and
            type(r) is dict and r.keys() == {"decimals", "method"} and
            _int_between(0, 4)(r["decimals"]) and r["method"] in tuple(TR.ROUNDING_METHODS))


def _grading_schemes_valid(v):
    # The shape only; the session ranges are checked when the setting is saved
    # (api_common.check_grading_schemes).
    from api_common import VOCAB_ATTRS
    return type(v) is list and all(
        type(s) is dict and s.keys() == _SCHEME_KEYS and
        type(s["name"]) is str and s["name"].strip() and
        s["level"] in VOCAB_ATTRS["Degrees"]["level"] and
        all(c is None or (type(c) is str and c) for c in (s["from_session"], s["until_session"])) and
        _policy_valid(s) and
        type(s["grades"]) is list and s["grades"] and all(_grade_valid(g) for g in s["grades"]) and
        len({g["grade"] for g in s["grades"]}) == len(s["grades"])
        for s in v)


_REQUIREMENT_KEYS = {"code", "name", "degree", "dept", "from_year", "until_year",
                     "min_total_credits", "min_audit_credits", "categories"}


def _credits_valid(v):
    # At most 2 decimals, as earned credits are rounded (transcript.course_credits)
    return type(v) in (int, float) and math.isfinite(v) and v >= 0 and round(v, 2) == v


def _degree_requirements_valid(v):
    # The shape only; the list codes, batch ranges and the sets students are
    # held to are checked when the setting is saved
    # (api_common.check_degree_requirements). A set's code is what
    # Person.curriculum names, so it is unique and fits that column.
    return type(v) is list and all(
        type(r) is dict and r.keys() == _REQUIREMENT_KEYS and
        _text(r["code"]) and 1 <= len(r["code"]) <= 30 and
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
        for r in v) and len({r["code"] for r in v}) == len(v)


# The policy of a grading scheme unless set otherwise (see
# transcript.student_record): repeats replaced by the latest attempt, fails in
# the CGPA, SGPAs locked (a full repeat counting in the original semester once
# unlocked), every attempt printed, no supplementary cap, 2 decimals half up.
DEFAULT_POLICY = {"repeat_policy": "LATEST", "fails_in_cgpa": True, "sgpa_lock": True,
                  "full_repeat_sgpa": "ORIGINAL", "show_all_attempts": True,
                  "supplementary_cap": None, "rounding": {"decimals": 2, "method": "HALF_UP"}}


def ten_point_scheme(level):
    """The 10-point grading scheme of a program level (UG, PG or PHD), for every
    session; the default of the grading_schemes setting."""
    def g(grade, category, points=None, audit=False):
        return {"grade": grade, "points": points, "category": category,
                "allowed_for_audit": audit}
    phd = level == "PHD"
    grades = [g(x, "PASS", p) for x, p in
              (("A", 10), ("A-", 9), ("B", 8), ("B-", 7), ("C", 6), ("C-", 5))]
    # PhD students fail with D and earn no credit for S; only UG students earn
    # credit for NP. NP and NF, like S and U, stay out of the GPAs, also on a
    # credit enrolment.
    grades += [g("D", "FAIL" if phd else "PASS", 4), g("E", "FAIL", 2), g("F", "FAIL", 0),
               g("NP", "CREDIT_NO_GPA" if level == "UG" else "EXCLUDED", audit=True),
               g("NF", "EXCLUDED", audit=True),
               g("I", "EXCLUDED", audit=True), g("W", "EXCLUDED", audit=True),
               g("S", "EXCLUDED" if phd else "CREDIT_NO_GPA"), g("U", "EXCLUDED")]
    return {"name": f"10-point {level}", "level": level, "from_session": None,
            "until_session": None, "grades": grades, **DEFAULT_POLICY,
            "rounding": dict(DEFAULT_POLICY["rounding"])}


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
    "signin_email_hourly_limit": (250, _int_between(1, 100000),
                                  "Sign-in codes and password-reset keys emailed per hour, in "
                                  "total, to browsers their user has not signed in from before. "
                                  "Repeat emails to the same login id use at most half of it. "
                                  "About 5% of the number of users is a good value."),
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
    "daily_summary_enabled": (True, lambda v: type(v) is bool,
                              "Email users a daily summary of the decisions on their "
                              "requests and of the tasks waiting for them."),
    "summary_hours": ([6], lambda v: type(v) is list and v and
                      all(_int_between(0, 23)(h) for h in v) and len(set(v)) == len(v),
                      "Hours of the day (0 to 23, server time) at which the summaries are "
                      "sent, separated by commas."),
    "grading_schemes": ([ten_point_scheme(l) for l in ("UG", "PG", "PHD")],
                        _grading_schemes_valid,
                        "Grades and their rules, per program level and range of sessions."),
    "degree_requirements": ([], _degree_requirements_valid,
                            "Credits a degree requires, in total, by course type and in "
                            "audit courses, per program, department and range of batches; "
                            "each set is a curriculum."),
}

_cache = {}


def clear_cache():
    # A new dict: a get() that has read the old value puts it into the old one
    global _cache
    _cache = {}


def get(key):
    cache = _cache
    if key not in cache:
        default, check, _ = SETTINGS[key]
        row = M.Setting.get_or_none(M.Setting.key == key)
        value = default
        if row is not None:
            if check(row.value):
                value = row.value
            else:
                logging.error(f"Invalid stored value {row.value!r} for setting {key}; "
                              f"using the default {default!r}.")
        cache[key] = value
    return cache[key]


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
    clear_cache()


def all_settings():
    return [{"key": k, "value": get(k), "default": d, "description": desc}
            for k, (d, _, desc) in SETTINGS.items()]
