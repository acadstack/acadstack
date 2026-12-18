"""Generate credits data: the copy of each student's core figures in
studentcredits (transcript.student_record), and the CGPA report that reads it."""

import api_reports
import models as M
from conftest import enrol, json_of, make_offering, make_user

generate = getattr(api_reports, "__process_credits_gen_request")


def saved(stu, acad_session="2026-I"):
    sc = M.StudentCredits.get_or_none((M.StudentCredits.student == stu) &
                                      (M.StudentCredits.acad_session == acad_session))
    return sc and (sc.sgpa, sc.cgpa, sc.cred_registered, sc.cred_earned,
                   sc.cred_registered_total, sc.cred_earned_total)


def test_the_core_figures_of_the_semester_are_saved(db, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="A")
    enrol(stu, make_offering("CS102", ltp="3-0-0-6-3", status="F"), grade="F")
    # A minor course counts in the minor's figures, not in the core ones
    enrol(stu, make_offering("MI101", ltp="3-0-0-6-4", status="F"), enrol_type="CM", grade="C")

    generate("2026-I")

    # 40 points over 7 credits; the F counts in the CGPA and earns nothing
    assert saved(stu) == (5.71, 5.71, 7, 4, 7, 4)


def test_generating_again_updates_the_row(db, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    ce = enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="F")
    generate("2026-I")
    ce.grade = "B"
    ce.save()

    generate("2026-I")

    assert saved(stu) == (8, 8, 4, 4, 4, 4)
    assert M.StudentCredits.select().count() == 1


async def test_na_is_saved_and_left_out_of_the_cgpa_report(client, auth, grading_schemes):
    only_s = make_user("s", role="STU", org_id="S", degree="BTE", year_of_entry="2025")
    only_f = make_user("f", role="STU", org_id="F", degree="BTE", year_of_entry="2025")
    enrol(only_s, make_offering("HS101", ltp="0-0-2-0-1", status="F"), grade="S")
    enrol(only_f, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="F")

    generate("2026-I")

    assert saved(only_s) == (None, None, 0, 1, 0, 1)
    assert saved(only_f) == (0, 0, 4, 0, 4, 0)
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await json_of(await client.post("/acadstack/cgpa_sgpa", json={"acad_session": "2026-I"}))
    # An SGPA of 0 is a figure; N/A is not
    assert [(r["roll_no"], r["sgpa"], r["cred_registered_total"]) for r in body["body"]["data"]] \
        == [("F", 0, 4)]


def test_an_extra_session_has_no_figures_of_its_own(db, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="F")
    M.AcademicSession.create(code="2026-RE", kind="SUPPLEMENTARY")
    co = M.CourseOffering.create(course=M.Course.get(M.Course.code == "CS101"),
                                 acad_session="2026-RE", status="F")
    enrol(stu, co, grade="B")

    generate("2026-RE")
    generate("2026-I")

    assert saved(stu, "2026-RE") is None
    # Semester I counts the supplementary pass in its CGPA and earned credits
    assert saved(stu) == (0, 8, 4, 4, 4, 4)


def test_an_undeclared_later_session_does_not_count(db, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="F")
    M.AcademicSession.create(code="2026-RE", kind="SUPPLEMENTARY")
    M.AcademicCalendar.create(acad_session="2026-RE", event_code="RESULT_DECLARATION",
                              event_value="2099-01-01")
    co = M.CourseOffering.create(course=M.Course.get(M.Course.code == "CS101"),
                                 acad_session="2026-RE", status="F")
    enrol(stu, co, grade="B")

    generate("2026-I")

    # The provisional supplementary pass is not counted yet
    assert saved(stu) == (0, 0, 4, 0, 4, 0)


def test_generating_again_after_a_reset_to_na_removes_the_row(db, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    ce = enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="A")
    generate("2026-I")
    ce.grade = "NA"
    ce.save()

    generate("2026-I")

    assert saved(stu) is None


async def test_generating_for_an_extra_session_is_refused(client, auth, db):
    M.AcademicSession.create(code="2026-RE", kind="SUPPLEMENTARY")
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await json_of(await client.get("/acadstack/gen_students_credits/2026-RE"))
    assert body["status"] == "ERROR" and "not a semester" in body["body"]
