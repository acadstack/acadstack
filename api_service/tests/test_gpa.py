"""SGPA, CGPA and credit figures: transcript.student_record, checked against
the spec (docs/gpa-engine-spec.md), each policy setting both ways, and the
Student Academics route that shows them."""

import pytest

import common as C
import models as M
import settings
import transcript as TR
from conftest import enrol, make_offering, make_user

# Sessions in date order
S1, S2, S3 = "2024-I", "2024-II", "2025-I"
SUMMER, RE_EX = "2024-S", "2024-RE"


def scheme(**policy):
    """The default 10-point UG scheme (A=10, A-=9, B=8, C=6, D=4 pass; E=2 and
    F=0 fail; S and NP credit without GPA; W, U excluded), with these policy
    settings changed."""
    return dict(settings.ten_point_scheme("UG"), **policy)


def row(code, grade, credits=4, enrol_type="C", enrol_status="ENRO", **kw):
    return {"id": f"{code}-{grade}-{credits}", "code": code, "grade": grade,
            "credits": credits, "ltp": None, "enrol_type": enrol_type,
            "enrol_status": enrol_status, **kw}


def record(courses_of, kinds=None, schemes=None, **policy):
    """The record of these {session: rows}, the sessions in the order given,
    every session under scheme(**policy) unless schemes ({session: scheme})
    says otherwise."""
    sessions = list(courses_of)
    scheme_of = {s: (schemes or {}).get(s) or scheme(**policy) for s in sessions}
    return TR.student_record(sessions, courses_of, kinds or {}, scheme_of)


def sem(rec, n):
    return next(s for s in rec["semesters"] if s["semester"] == n)


def figures(rec, n, *keys):
    return tuple(sem(rec, n)[k] for k in keys)


def printed(rec, n):
    """The rows printed under semester n: (code, grade, session, mark)."""
    return [(c["code"], c["grade"], c["passed_in"], c["mark"]) for c in sem(rec, n)["courses"]]


# ---- the spec's edge cases (section 5) ----

def test_unequal_credit_loads_weight_the_cgpa_by_credits():
    rec = record({S1: [row("CS101", "A", 18)], S2: [row("CS102", "C", 24)]})
    # (10 * 18 + 6 * 24) / 42, not the mean of 10 and 6
    assert figures(rec, 2, "cgpa", "cum_creg") == (7.71, 42)


def test_an_f_lowers_the_sgpa_and_cgpa_at_once():
    rec = record({S1: [row("CS101", "A", 4), row("CS102", "F", 3)]})
    assert figures(rec, 1, "sgpa", "cgpa", "creg", "ec", "cec", "backlogs") == \
        (5.71, 5.71, 7, 4, 4, ["CS102"])


def test_a_withdrawal_leaves_the_gpa_unchanged():
    rec = record({S1: [row("CS101", "A", 4), row("CS102", "W", 3)]})
    assert figures(rec, 1, "sgpa", "cgpa", "creg", "ec") == (10, 10, 4, 4)


def test_an_f_cleared_by_a_capped_supplementary_counts_once():
    rec = record({S1: [row("CS101", "A", 4), row("MA100", "F", 4)], RE_EX: [row("MA100", "A", 4)]},
                 kinds={RE_EX: "SUPPLEMENTARY"}, supplementary_cap=5)
    # The A is capped at 5 points and replaces the F: (40 + 5 * 4) / 8
    assert figures(rec, 1, "cgpa", "cum_creg", "cum_pts", "cec", "backlogs") == (7.5, 8, 60, 8, [])


# ---- scoring each attempt ----

def test_the_cap_applies_only_to_a_pass_in_a_supplementary_session():
    rows = {S1: [row("MA100", "F", 4), row("ME100", "F", 4)],
            SUMMER: [row("MA100", "A", 4), row("ME100", "E", 4)]}
    for kind, cgpa in (("SUPPLEMENTARY", (5 * 4 + 2 * 4) / 8), ("ADDITIONAL", (10 * 4 + 2 * 4) / 8)):
        rec = record(rows, kinds={SUMMER: kind}, supplementary_cap=5)
        assert sem(rec, 1)["cgpa"] == cgpa


def test_no_cap_by_default():
    rec = record({S1: [row("MA100", "F", 4)], RE_EX: [row("MA100", "A", 4)]},
                 kinds={RE_EX: "SUPPLEMENTARY"})
    assert sem(rec, 1)["cgpa"] == 10


def test_a_supplementary_attempt_without_credits_takes_the_earlier_ones():
    rec = record({S1: [row("CS101", "A", 4), row("MA100", "F", 4)], RE_EX: [row("MA100", "B", 0)]},
                 kinds={RE_EX: "SUPPLEMENTARY"})
    assert figures(rec, 1, "cgpa", "cum_creg", "cec") == ((40 + 32) / 8, 8, 8)


def test_credit_without_gpa_earns_credit_and_stays_out_of_the_gpa():
    rec = record({S1: [row("CS101", "A", 4), row("HS100", "S", 2), row("HS101", "NP", 1)]})
    assert figures(rec, 1, "sgpa", "cgpa", "creg", "ec", "cec") == (10, 10, 4, 7, 7)


@pytest.mark.parametrize("grade", ["U", "W", "I", "NF", "XX"])
def test_an_excluded_or_unknown_grade_earns_nothing_and_stays_out(grade):
    rec = record({S1: [row("CS101", "A", 4), row("HS100", grade, 2)]})
    assert figures(rec, 1, "sgpa", "creg", "ec", "cec") == (10, 4, 4, 4)


def test_an_ungraded_attempt_is_left_out():
    rec = record({S1: [row("CS101", "A", 4), row("CS102", C.NO_GRADE, 3)]})
    assert figures(rec, 1, "sgpa", "creg") == (10, 4)
    assert [c["code"] for c in sem(rec, 1)["courses"]] == ["CS101"]


def test_only_confirmed_credit_enrolments_count():
    rows = [row("CS101", "A", 4)] + [row(f"X{s}", "F", 3, enrol_status=s)
                                     for s in ("IPEN", "APEN", "DROP", "WDRAW", "IREJ")]
    rows += [row("HS100", "F", 2, enrol_type="A"), row("HS101", "F", 2, enrol_type="")]
    rec = record({S1: rows})
    assert figures(rec, 1, "sgpa", "creg", "ec") == (10, 4, 4)


@pytest.mark.parametrize("enrol_type", ["C", "CM", "CC"])
def test_credit_enrol_types(enrol_type):
    assert sem(record({S1: [row("CS101", "B", 4, enrol_type=enrol_type)]}), 1)["ec"] == 4


def test_a_semester_without_gpa_credits_has_no_sgpa_or_cgpa():
    rec = record({S1: [row("HS100", "S", 2), row("HS101", "W", 3)]})
    assert figures(rec, 1, "sgpa", "cgpa", "creg", "cum_creg", "ec") == (None, None, 0, 0, 2)


def test_fail_points_above_zero_count():
    rec = record({S1: [row("CS101", "A", 4), row("CS102", "E", 4)]})
    assert figures(rec, 1, "sgpa", "pts", "ec") == (6, 48, 4)


# ---- semesters ----

def test_an_extra_session_belongs_to_the_semester_before_it():
    rec = record({SUMMER: [row("HS100", "A", 2)], S1: [row("CS101", "B", 4)],
                  RE_EX: [row("HS200", "C", 2)], S2: [row("CS102", "B", 4)]},
                 kinds={SUMMER: "ADDITIONAL", RE_EX: "ADDITIONAL"})
    assert rec["semester_of"] == {S1: 1, S2: 2}
    assert [[c["code"] for c in s["courses"]] for s in rec["semesters"]] == \
        [["CS101", "HS100", "HS200"], ["CS102"]]


def test_cumulative_earned_credits_count_each_course_once():
    rec = record({S1: [row("CS101", "D", 4)], S2: [row("CS101", "B", 4)]})
    assert figures(rec, 2, "ec", "cec") == (4, 4)


def test_backlogs_are_courses_whose_last_result_is_a_fail():
    rec = record({S1: [row("MA100", "F", 4), row("ME100", "F", 3), row("CS100", "F", 3)],
                  S2: [row("MA100", "B", 4), row("ME100", "F", 3), row("CS100", "W", 3)]})
    assert sem(rec, 1)["backlogs"] == ["CS100", "MA100", "ME100"]
    # A withdrawal from a repeat leaves the backlog
    assert sem(rec, 2)["backlogs"] == ["CS100", "ME100"]


# ---- repeat_policy ----

@pytest.mark.parametrize("policy, cgpa, cum_creg", [
    ("LATEST", (16 + 40) / 8, 8), ("BEST", (32 + 40) / 8, 8),
    ("CUMULATIVE", round((32 + 16 + 40) / 12, 2), 12)])
def test_repeat_policy(policy, cgpa, cum_creg):
    rec = record({S1: [row("MA100", "B", 4)], S2: [row("MA100", "D", 4), row("CS101", "A", 4)]},
                 repeat_policy=policy)
    assert figures(rec, 2, "cgpa", "cum_creg") == (cgpa, cum_creg)


def test_best_breaks_a_tie_by_the_later_attempt():
    rec = record({S1: [row("MA100", "B", 4)], S2: [row("MA100", "B", 3)]}, repeat_policy="BEST")
    assert sem(rec, 2)["cum_creg"] == 3


# ---- fails_in_cgpa ----

@pytest.mark.parametrize("fails_in_cgpa, cgpa, cum_creg", [(True, 5.71, 7), (False, 10, 4)])
def test_fails_in_cgpa(fails_in_cgpa, cgpa, cum_creg):
    rec = record({S1: [row("CS101", "A", 4), row("CS102", "F", 3)]}, fails_in_cgpa=fails_in_cgpa)
    assert figures(rec, 1, "sgpa", "cgpa", "cum_creg") == (5.71, cgpa, cum_creg)


def test_a_cgpa_of_fails_only_is_na_without_fails_in_cgpa():
    rec = record({S1: [row("CS101", "F", 4)]}, fails_in_cgpa=False)
    assert figures(rec, 1, "sgpa", "cgpa") == (0, None)


def test_the_cgpa_of_a_semester_follows_its_own_scheme():
    rec = record({S1: [row("CS101", "A", 4), row("CS102", "F", 4)], S2: [row("CS103", "A", 4)]},
                 schemes={S2: scheme(fails_in_cgpa=False)})
    assert (sem(rec, 1)["cgpa"], sem(rec, 2)["cgpa"]) == (5, 10)


# ---- sgpa_lock ----

EXTRA = {S1: [row("CS101", "A", 4), row("MA100", "F", 4)],
         SUMMER: [row("MA100", "B", 4), row("HS100", "A", 2)]}


def test_with_the_lock_extra_sessions_count_in_the_cgpa_only():
    rec = record(EXTRA, kinds={SUMMER: "ADDITIONAL"}, sgpa_lock=True)
    assert figures(rec, 1, "sgpa", "creg", "cgpa", "cum_creg", "ec") == (5, 8, 9.2, 10, 10)
    assert printed(rec, 1) == [("CS101", "A", S1, None), ("HS100", "A", SUMMER, "NOT_IN_SGPA"),
                               ("MA100", "F", S1, None), ("MA100", "B", SUMMER, "NOT_IN_SGPA")]


def test_without_the_lock_a_pass_replaces_the_f_and_extra_courses_count():
    rec = record(EXTRA, kinds={SUMMER: "ADDITIONAL"}, sgpa_lock=False)
    assert figures(rec, 1, "sgpa", "creg", "cgpa", "cum_creg", "ec") == (9.2, 10, 9.2, 10, 10)
    assert printed(rec, 1) == [("CS101", "A", S1, None), ("HS100", "A", SUMMER, None),
                               ("MA100", "F", S1, "REPLACED"), ("MA100", "B", SUMMER, None)]


def test_without_the_lock_a_failed_supplementary_changes_nothing():
    rec = record({S1: [row("CS101", "A", 4), row("MA100", "E", 4)], RE_EX: [row("MA100", "F", 4)]},
                 kinds={RE_EX: "SUPPLEMENTARY"}, sgpa_lock=False)
    assert figures(rec, 1, "sgpa", "creg") == (6, 8)
    # The CGPA keeps the latest attempt, the F
    assert sem(rec, 1)["cgpa"] == 5


# ---- full_repeat_sgpa (with the lock off) ----

REPEAT = {S1: [row("CS101", "A", 4), row("MA100", "F", 4)], S2: [row("CS102", "B", 4)],
          S3: [row("MA100", "C", 4), row("EE101", "A", 4)]}


def test_original_a_full_repeat_counts_in_the_original_semester():
    rec = record(REPEAT, sgpa_lock=False, full_repeat_sgpa="ORIGINAL")
    assert figures(rec, 1, "sgpa", "ec", "cgpa", "cec", "backlogs") == (8, 8, 8, 8, [])
    assert figures(rec, 3, "sgpa", "creg", "cgpa") == (10, 4, 8.5)
    assert printed(rec, 1) == [("CS101", "A", S1, None), ("MA100", "F", S1, "REPLACED"),
                               ("MA100", "C", S3, None)]
    assert printed(rec, 3) == [("EE101", "A", S3, None)]


@pytest.mark.parametrize("policy", [dict(sgpa_lock=False, full_repeat_sgpa="OWN"),
                                    dict(sgpa_lock=True, full_repeat_sgpa="ORIGINAL")],
                         ids=["own", "locked"])
def test_own_or_locked_a_full_repeat_counts_in_its_own_semester(policy):
    rec = record(REPEAT, **policy)
    assert figures(rec, 1, "sgpa", "ec", "cgpa", "backlogs") == (5, 4, 5, ["MA100"])
    assert figures(rec, 3, "sgpa", "creg", "cgpa") == (8, 8, 8.5)
    assert printed(rec, 3) == [("EE101", "A", S3, None), ("MA100", "C", S3, None)]


def test_original_a_failed_full_repeat_counts_in_no_sgpa():
    rec = record(dict(REPEAT, **{S3: [row("MA100", "F", 4), row("EE101", "A", 4)]}),
                 sgpa_lock=False)
    assert (sem(rec, 1)["sgpa"], sem(rec, 3)["sgpa"], sem(rec, 3)["creg"]) == (5, 10, 4)
    assert ("MA100", "F", S3, "NOT_IN_SGPA") in printed(rec, 3)


def test_without_the_lock_a_grade_improvement_is_an_ordinary_attempt():
    rec = record({S1: [row("MA100", "D", 4)], S2: [row("MA100", "B", 4)]}, sgpa_lock=False)
    assert (sem(rec, 1)["sgpa"], sem(rec, 2)["sgpa"], sem(rec, 2)["cgpa"]) == (4, 8, 8)


# ---- show_all_attempts ----

def test_without_show_all_attempts_each_course_is_printed_once():
    rec = record(REPEAT, show_all_attempts=False)
    assert printed(rec, 1) == [("CS101", "A", S1, None), ("MA100", "C", S3, None)]
    assert printed(rec, 3) == [("EE101", "A", S3, None)]
    assert sem(rec, 1)["courses"][1]["starred"] and not sem(rec, 1)["courses"][0]["starred"]
    # The figures don't change: semester I's SGPA still counts the F
    assert sem(rec, 1)["sgpa"] == 5


def test_without_show_all_attempts_the_cgpa_attempt_is_printed():
    rec = record({S1: [row("MA100", "B", 4)], S2: [row("MA100", "D", 4)]},
                 show_all_attempts=False, repeat_policy="BEST")
    assert printed(rec, 1) == [("MA100", "B", S1, None)]


def test_without_show_all_attempts_the_printed_attempt_follows_its_semesters_policy():
    # A later semester's policy must not change what a (closed) earlier card prints
    rec = record({S1: [row("MA100", "B", 4)], S2: [row("MA100", "D", 4)]},
                 schemes={S1: scheme(show_all_attempts=False, repeat_policy="BEST"),
                          S2: scheme(show_all_attempts=False, repeat_policy="LATEST")})
    assert printed(rec, 1) == [("MA100", "B", S1, None)]


# ---- rounding ----

# 1 credit of A- (9), 2 of B (8), 4 of C (6) and 1 of F: 49 / 8 = 6.125, which
# Python's round() takes to 6.12 (half to even)
ROUNDING_ROWS = {S1: [row("A1", "A-", 1), row("B1", "B", 2), row("C1", "C", 4), row("F1", "F", 1)]}


@pytest.mark.parametrize("decimals, method, gpa", [
    (2, "HALF_UP", 6.13), (2, "TRUNCATE", 6.12), (1, "HALF_UP", 6.1), (0, "HALF_UP", 6),
    (3, "TRUNCATE", 6.125)])
def test_rounding(decimals, method, gpa):
    rec = record(ROUNDING_ROWS, rounding={"decimals": decimals, "method": method})
    assert figures(rec, 1, "sgpa", "cgpa", "decimals") == (gpa, gpa, decimals)


# ---- 25CSE1001, from acadstack_dev_seed_20261208_v2.sql ----

def _g(grade, category, points=None):
    return {"grade": grade, "points": points, "category": category, "allowed_for_audit": False}


def _row(code, ltp, grade):
    return {"id": code, "code": code, "ltp": ltp, "grade": grade, "credits": None,
            "enrol_type": "C", "enrol_status": "ENRO"}


SEED_2026_I = [_row("ME100", "3-0-0-0-3", "F"), _row("MA100", "3-1-0-0-4", "F"),
               _row("EE100", "2-0-0-0-2", "D"), _row("CS100", "3-0-0-0-3", "D"),
               _row("EE101", "0-0-3-0-1", "B"), _row("HU100", "0-0-2-0-1", "D"),
               _row("ME101", "1-0-3-0-3", "C"), _row("PH101", "0-0-3-0-2", "A"),
               _row("PH100", "3-0-0-0-3", "P"), _row("CS101", "0-0-2-0-1", "P")]
SEED_RE_EX = [_row("MA100", "3-1-0-0-4", "F"), _row("ME100", "3-0-0-0-3", "F")]


@pytest.mark.parametrize("fails_in_cgpa, cgpa", [(True, 4.48), (False, 6.44)])
def test_student_25cse1001(fails_in_cgpa, cgpa):
    ug = scheme(fails_in_cgpa=fails_in_cgpa, grades=[
        _g("A", "PASS", 9), _g("B", "PASS", 8), _g("C", "PASS", 7), _g("D", "PASS", 6),
        _g("P", "PASS", 5), _g("F", "FAIL", 0)])
    rec = TR.student_record(["2026-I", "2026-RE-EX"],
                            {"2026-I": SEED_2026_I, "2026-RE-EX": SEED_RE_EX},
                            {"2026-RE-EX": "SUPPLEMENTARY"}, {"2026-I": ug, "2026-RE-EX": ug})
    # 103 points over 23 credits; the F in MA100 (4) and ME100 (3) earn nothing
    assert rec["semester_of"] == {"2026-I": 1}
    assert figures(rec, 1, "sgpa", "creg", "pts", "ec", "cec", "cgpa", "backlogs") == \
        (4.48, 23, 103, 16, 16, cgpa, ["MA100", "ME100"])


# ---- credits ----

def test_fractional_credits():
    assert sem(record({S1: [row("CS101", "A", 1.5)]}), 1)["ec"] == 1.5


def test_credits_are_the_last_part_of_any_structure():
    for ltp, credits in (("3-0-2-4", 4), ("3-1", 1), ("1-0-1-2-1.5", 1.5)):
        assert TR.course_credits({"code": "X", "credits": None, "ltp": ltp}) == credits


def test_frozen_credits_are_used_instead_of_the_ltp():
    assert TR.course_credits({"code": "X", "credits": 3, "ltp": "3-0-2-7-4"}) == 3


@pytest.mark.parametrize("ltp", ["3-0-2-7-x", "3-0-2-7-"])
def test_ltp_without_numeric_credits_is_rejected(ltp):
    with pytest.raises(C.AcadStackException, match="Credits missing"):
        record({S1: [row("CS101", "A", None, ltp=ltp)]})


def test_sessions_sort_chronologically():
    starts = {"2024-II": "2025-01-05", "2023-S": "2024-05-20", "2024-I": "2024-07-25",
              "2024-T1": "2024-06-10"}
    assert TR.sort_sessions(["2024-II", "2023-S", "2024-I", "2024-T1"], starts) \
        == ["2023-S", "2024-T1", "2024-I", "2024-II"]


def test_no_courses():
    rec = record({S1: []})
    assert rec["semesters"] == [] and rec["courses"] == []


# ---- through the Student Academics route ----

async def test_cumulative_cgpa_across_sessions(client, auth, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2023")
    co1 = make_offering("CS101", ltp="3-0-2-7-4", acad_session="2023-I", status="F")
    co2 = make_offering("CS102", ltp="3-0-0-6-3", acad_session="2023-II", status="F")
    co3 = make_offering("CS103", ltp="3-0-0-6-3", acad_session="2023-II", status="F")
    enrol(stu, co1, grade="A")    # 40 pts / 4 cr
    enrol(stu, co2, grade="B")    # 24 pts / 3 cr
    enrol(stu, co3, grade="F")    #  0 pts / 3 cr, not earned

    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{stu.id}")).get_json()
    assert body["status"] == "OK"
    perf = body["body"]["enrollments"]["C"]
    assert perf["acad_sessions"] == ["2023-I", "2023-II"]
    assert "record" not in perf
    s1, s2 = perf["enrollments"]["2023-I"], perf["enrollments"]["2023-II"]
    assert (s1["sgpa"], s1["cgpa"], s1["ec"], s1["cec"]) == (10, 10, 4, 4)
    assert (s2["sgpa"], s2["ec"], s2["creg"], s2["cec"], s2["cum_creg"]) == (4, 3, 6, 7, 10)
    # The F counts in the CGPA by default: 64 / 10
    assert (s2["cgpa"], s2["backlogs"]) == (6.4, ["CS103"])


async def test_grade_hidden_until_result_declaration(client, auth, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2023")
    enrol(stu, make_offering(acad_session="2026-I", status="R"), grade="A")
    M.AcademicCalendar.create(acad_session="2026-I", event_code="RESULT_DECLARATION",
                              event_value="2099-01-01")

    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{stu.id}")).get_json()
    sess = body["body"]["enrollments"]["C"]["enrollments"]["2026-I"]
    assert sess["courses"][0]["grade"] == "NA"
    assert (sess["sgpa"], sess["cgpa"]) == (None, None)


async def test_student_academics_note_where_an_attempt_counts(client, auth, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2023")
    M.AcademicSession.create(code="2023-S", kind="SUPPLEMENTARY")
    for code, start in (("2023-I", "2023-07-01"), ("2023-S", "2023-12-01")):
        M.AcademicCalendar.create(acad_session=code, event_code="SESSION_S", event_value=start)
    enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", acad_session="2023-I", status="F"),
          grade="F")
    co = M.CourseOffering.create(course=M.Course.get(M.Course.code == "CS101"),
                                 acad_session="2023-S", status="F")
    enrol(stu, co, grade="B")

    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{stu.id}")).get_json()
    sessions = body["body"]["enrollments"]["C"]["enrollments"]
    assert sessions["2023-S"]["is_additional"] and sessions["2023-S"]["sgpa"] is None
    assert sessions["2023-S"]["courses"][0]["gpa_note"] == "Not in any SGPA; counts in the CGPA"
    s1 = sessions["2023-I"]
    assert (s1["sgpa"], s1["cgpa"], s1["ec"], s1["backlogs"]) == (0, 8, 4, [])
    assert s1["courses"][0]["gpa_note"] is None


async def test_student_academics_note_nothing_for_a_grade_outside_the_gpa(
        client, auth, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2023")
    enrol(stu, make_offering("HS101", ltp="0-0-2-0-1", status="F"), grade="S")
    enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="W")

    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{stu.id}")).get_json()
    courses = body["body"]["enrollments"]["C"]["enrollments"]["2026-I"]["courses"]
    assert [c["gpa_note"] for c in courses] == [None, None]


async def test_student_academics_show_the_registered_credits_before_grading(
        client, auth, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2023")
    for code, start in (("2023-I", "2023-07-01"), ("2023-II", "2024-01-01")):
        M.AcademicCalendar.create(acad_session=code, event_code="SESSION_S", event_value=start)
    enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", acad_session="2023-I", status="F"),
          grade="A")
    # The running session: enrolled, not graded yet
    enrol(stu, make_offering("CS102", ltp="3-0-0-6-3", acad_session="2023-II"))
    enrol(stu, make_offering("CS103", ltp="3-0-0-6-2", acad_session="2023-II"))
    enrol(stu, make_offering("HS101", ltp="0-0-2-0-1", acad_session="2023-II"), enrol_type="A")

    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{stu.id}")).get_json()
    s2 = body["body"]["enrollments"]["C"]["enrollments"]["2023-II"]
    # No SGPA yet; the cumulative figures so far are semester I's
    assert tuple(s2[k] for k in ("sgpa", "creg", "ec", "cum_creg", "cec", "cgpa", "backlogs")) \
        == (None, 5, 0, 4, 4, 10, [])


async def test_student_academics_with_no_student(client, auth):
    make_user("stu", role="STU")
    other = make_user("other", role="STU")
    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{other.id}")).get_json()
    assert body["status"] == "ERROR"
