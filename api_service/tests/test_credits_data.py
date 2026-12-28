"""Generate credits data: the copy of each student's core figures in
studentcredits (transcript.student_record), and the CGPA report that reads it."""

import threading
from io import BytesIO

import pytest
from quart.datastructures import FileStorage

import api_common as apiVC
import api_reports
import common as C
import models as M
import validation_checks as VAL
from conftest import enrol, json_of, make_offering, make_user, ten_point_scheme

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

    # The provisional supplementary pass is not counted yet, and dates the row
    assert saved(stu) == (0, 0, 4, 0, 4, 0)
    assert M.StudentCredits.get().outdated_from == "2099-01-01"


def test_an_undeclared_later_semester_that_changes_nothing_keeps_the_row_current(
        db, grading_schemes):
    session("2026-I", "2026-07-01")
    session("2026-II", "2027-01-01")
    M.AcademicCalendar.create(acad_session="2026-II", event_code="RESULT_DECLARATION",
                              event_value="2099-01-01")
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu, offer("CS101", "2026-I"), grade="F")
    # With the SGPA lock on, a pass in a later semester counts there only
    enrol(stu, offer("CS101", "2026-II"), grade="B")

    generate("2026-I")

    assert saved(stu) == (0, 0, 4, 0, 4, 0)
    assert M.StudentCredits.get().outdated_from is None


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


# ---- stale credits data ----

def session(code, start, kind="REG"):
    M.AcademicSession.create(code=code, kind=kind)
    M.AcademicCalendar.create(acad_session=code, event_code="SESSION_S", event_value=start)


def offer(code, acad_session):
    course = M.Course.get_or_none(M.Course.code == code)
    if not course:
        return make_offering(code, ltp="3-0-0-6-4", acad_session=acad_session, status="F")
    return M.CourseOffering.create(course=course, acad_session=acad_session, status="F")


def save_row(stu, acad_session):
    M.StudentCredits.create(student=stu, acad_session=acad_session, sgpa=8, cgpa=8,
                            cred_earned=4, cred_registered=4, cred_earned_total=4,
                            cred_registered_total=4)


def clear(ce, **kw):
    # As the endpoints do: in the transaction that saves the change
    with M.db.atomic():
        apiVC.clear_credits_data(ce, **kw)


def rows_of(stu):
    return {r.acad_session for r in M.StudentCredits.select()
            .where(M.StudentCredits.student == stu)}


@pytest.fixture
def three_semesters(db):
    """A student with saved credits data for semesters 2025-I, 2025-II and
    2026-I, and a summer term 2025-SU between the last two."""
    session("2025-I", "2025-07-01")
    session("2025-II", "2026-01-01")
    session("2025-SU", "2026-05-15", kind="ADDITIONAL")
    session("2026-I", "2026-07-01")
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    ces = {"CS101": enrol(stu, offer("CS101", "2025-I"), grade="A"),
           "CS102": enrol(stu, offer("CS102", "2025-II"), grade="F"),
           "CS103": enrol(stu, offer("CS103", "2026-I"), grade="B")}
    for s in ("2025-I", "2025-II", "2026-I"):
        save_row(stu, s)
    return stu, ces


def test_a_grade_change_clears_its_semester_and_the_later_ones(three_semesters):
    stu, ces = three_semesters
    clear(ces["CS102"])
    assert rows_of(stu) == {"2025-I"}


def test_a_grade_in_an_extra_session_clears_the_semester_before_it(three_semesters):
    stu, _ = three_semesters
    ce = enrol(stu, offer("CS104", "2025-SU"), grade="B")
    clear(ce)
    assert rows_of(stu) == {"2025-I"}


def test_a_repeat_clears_from_the_semester_of_the_first_attempt(three_semesters):
    # With the SGPA lock off, a later pass can replace an earlier F
    stu, _ = three_semesters
    ce = enrol(stu, offer("CS102", "2026-I"), grade="B")
    clear(ce)
    assert rows_of(stu) == {"2025-I"}


def test_an_ungraded_enrolment_keeps_the_earlier_semesters(three_semesters):
    stu, ces = three_semesters
    ce = enrol(stu, offer("CS102", "2026-I"))
    clear(ce, enrolment_changed=True)
    assert rows_of(stu) == {"2025-I", "2025-II"}


def test_a_new_semester_before_an_extra_session_clears_the_one_it_took_it_from(db):
    session("2025-II", "2026-01-01")
    session("2026-I", "2026-07-01")
    session("2026-SU", "2026-08-01", kind="ADDITIONAL")
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu, offer("CS102", "2025-II"), grade="A")
    # Counts in 2025-II, while the student has no enrolment in 2026-I
    enrol(stu, offer("CS106", "2026-SU"), grade="B")
    save_row(stu, "2025-II")

    ce = enrol(stu, offer("CS107", "2026-I"))
    clear(ce, enrolment_changed=True)

    # 2026-SU now counts in 2026-I
    assert rows_of(stu) == set()


@pytest.fixture
async def with_row(client, auth, grading_schemes):
    """A student's graded enrolment in a finished 2026-I offering, the saved
    credits data of 2026-I, and the academic section logged in."""
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    ce = enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="A")
    generate("2026-I")
    assert rows_of(stu) == {"2026-I"}
    make_user("aca", role="ACA")
    await auth.login("aca")
    return stu, ce


async def post(client, url, payload):
    return await json_of(await client.post(f"/acadstack/{url}", json=payload))


@pytest.mark.parametrize("change", [{"grade": "B"}, {"enrol_type": "CM"},
                                    {"enrol_status": "DROP"}])
async def test_changing_an_enrolment_clears(client, with_row, change):
    stu, ce = with_row
    body = await post(client, "coe_save", {"id": ce.id, "enrol_status": "ENRO", **change})
    assert body["status"] == "OK", body
    assert rows_of(stu) == set()


async def test_saving_an_enrolment_unchanged_keeps(client, with_row):
    stu, ce = with_row
    body = await post(client, "coe_save", {"id": ce.id, "enrol_status": "ENRO",
                                           "remarks": "checked"})
    assert body["status"] == "OK", body
    assert rows_of(stu) == {"2026-I"}


async def test_adding_a_graded_enrolment_clears(client, with_row):
    stu, _ = with_row
    co = make_offering("CS102", ltp="3-0-0-6-4", status="F")
    body = await post(client, "coe_save", {"course_offering": co.id, "student": stu.id,
                                           "enrol_type": "C", "enrol_status": "ENRO",
                                           "grade": "F"})
    assert body["status"] == "OK", body
    assert rows_of(stu) == set()


async def test_removing_an_enrolment_clears(client, with_row):
    stu, ce = with_row
    body = await json_of(await client.post(f"/acadstack/drop_withdraw_course/{ce.id}/DROP"))
    assert body["status"] == "OK", body
    assert rows_of(stu) == set()


async def test_changing_the_course_credits_clears(client, with_row):
    stu, ce = with_row
    crs = ce.course_offering.course
    body = await post(client, "cour_save", {"id": crs.id, "ltp": "3-0-0-6-3",
                                            "txn_no": crs.txn_no})
    assert body["status"] == "OK", body
    assert rows_of(stu) == set()


async def test_frozen_credits_keep(client, with_row):
    stu, ce = with_row
    ce.credits = 4
    ce.save()
    crs = ce.course_offering.course
    body = await post(client, "cour_save", {"id": crs.id, "ltp": "3-0-0-6-3",
                                            "txn_no": crs.txn_no})
    assert body["status"] == "OK", body
    assert rows_of(stu) == {"2026-I"}


@pytest.mark.parametrize("change,cleared", [({"status": "C"}, True), ({"section": "B"}, False)])
async def test_cancelling_an_offering_clears(client, with_row, change, cleared):
    stu, ce = with_row
    co = ce.course_offering
    body = await post(client, "co_save", {
        "id": co.id, "acad_session": co.acad_session, "course": {"id": co.course.id},
        "txn_no": co.txn_no, "instructors": [], "course_categories": [
            {"degree": "BTE", "dept": "CSE", "category": "PC", "for_entry_years": "2025"}],
        **change})
    assert body["status"] == "OK", body
    assert rows_of(stu) == (set() if cleared else {"2026-I"})


@pytest.mark.parametrize("change,cleared", [
    ({"kind": "ADDITIONAL"}, True),
    ({"eventDates": {"SESSION_S": "2026-07-02"}}, True),
    ({"eventDates": {"SESSION_S": "2026-07-01"}}, False),
    ({"eventDates": {"RESULT_DECLARATION": "2026-12-10"}}, True),
])
async def test_changing_a_session_kind_start_or_declaration_clears(client, with_row, change,
                                                                    cleared):
    stu, _ = with_row
    M.AcademicCalendar.create(acad_session="2026-I", event_code="SESSION_S",
                              event_value="2026-07-01")
    M.AcademicCalendar.create(acad_session="2026-I", event_code="SESSION_E",
                              event_value="2026-12-01")
    body = await post(client, "dates_save", {"session": "2026-I", "eventDates": {}, **change})
    assert body["status"] == "OK", body
    assert rows_of(stu) == (set() if cleared else {"2026-I"})


async def test_changing_the_grading_schemes_clears_all(client, auth, with_row):
    stu, _ = with_row
    make_user("sup", role="SUP")
    await auth.login("sup")
    schemes = [ten_point_scheme(l) for l in ("UG", "PG", "PHD")]

    body = await post(client, "setting_save", {"key": "grading_schemes", "value": schemes})
    assert body["status"] == "OK", body
    assert rows_of(stu) == {"2026-I"}

    schemes[0]["repeat_policy"] = "BEST"
    body = await post(client, "setting_save", {"key": "grading_schemes", "value": schemes})
    assert body["status"] == "OK", body
    assert rows_of(stu) == set()


async def test_the_cgpa_report_counts_students_without_saved_figures(client, with_row):
    stu, _ = with_row
    other = make_user("other", role="STU", org_id="O", degree="BTE", year_of_entry="2025")
    enrol(other, make_offering("CS102", ltp="3-0-0-6-4", status="F"), grade="B")
    # Ungraded students have no figures to save
    enrol(make_user("new", role="STU", org_id="N", degree="BTE", year_of_entry="2025"),
          make_offering("CS103", ltp="3-0-0-6-4", status="F"))

    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I"})
    assert body["body"]["missing"] == 1
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I", "entry_year": 2024})
    assert body["body"]["missing"] == 0

    generate("2026-I")
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I"})
    assert body["body"]["missing"] == 0 and len(body["body"]["data"]) == 2


async def test_the_cgpa_report_counts_none_before_the_result_declaration(client, with_row):
    stu, ce = with_row
    M.StudentCredits.delete().execute()
    M.AcademicCalendar.create(acad_session="2026-I", event_code="RESULT_DECLARATION",
                              event_value="2099-01-01")
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I"})
    assert body["body"]["missing"] == 0


@pytest.mark.parametrize("how", ["approve", "bulk_enrol"])
async def test_a_confirmed_enrolment_clears_by_its_endpoint(client, auth, grading_schemes, how):
    session("2025-II", "2026-01-01")
    session("2026-I", "2026-07-01")
    session("2026-SU", "2026-08-01", kind="ADDITIONAL")
    stu = make_user("stu", role="STU", org_id="25CS1", degree="BTE", year_of_entry="2025",
                    current_status="REG")
    enrol(stu, offer("CS102", "2025-II"), grade="A")
    enrol(stu, offer("CS106", "2026-SU"), grade="B")
    save_row(stu, "2025-II")
    co = offer("CS107", "2026-I")
    make_user("aca", role="ACA")
    await auth.login("aca")

    if how == "approve":
        ce = enrol(stu, co, enrol_status="IPEN")
        body = await post(client, "change_enroll_status", {"ids": [ce.id], "status": "approve"})
    else:
        body = await json_of(await client.get(f"/acadstack/co_bulkenrol/25CS/{co.id}"))
    assert body["status"] == "OK", body
    # 2026-SU now counts in 2026-I, no longer in 2025-II
    assert rows_of(stu) == set()


async def test_the_cgpa_report_counts_a_semester_of_summer_grades_only(client, auth,
                                                                       grading_schemes):
    session("2025-II", "2026-01-01")
    session("2025-SU", "2026-05-15", kind="ADDITIONAL")
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu, offer("CS102", "2025-II"))
    summer = enrol(stu, offer("CS106", "2025-SU"), grade="B")
    # The summer term counts in 2025-II, whose own course is ungraded
    generate("2025-II")
    assert rows_of(stu) == {"2025-II"}
    summer.grade = "A"
    summer.save()
    clear(summer)
    make_user("aca", role="ACA")
    await auth.login("aca")

    body = await post(client, "cgpa_sgpa", {"acad_session": "2025-II"})
    assert body["body"]["missing"] == 1

    generate("2025-II")
    body = await post(client, "cgpa_sgpa", {"acad_session": "2025-II"})
    assert body["body"]["missing"] == 0


async def test_the_cgpa_report_counts_figures_that_a_declaration_made_out_of_date(
        client, with_row, monkeypatch):
    stu, _ = with_row
    M.AcademicCalendar.create(acad_session="2026-I", event_code="SESSION_S",
                              event_value="2026-07-01")
    session("2026-SU", "2026-12-15", kind="ADDITIONAL")
    M.AcademicCalendar.create(acad_session="2026-SU", event_code="RESULT_DECLARATION",
                              event_value="2099-01-01")
    # A summer course counts in the CGPA and credits of 2026-I
    enrol(stu, offer("CS109", "2026-SU"), grade="B")
    generate("2026-I")
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I"})
    assert (body["body"]["missing"], body["body"]["outdated"]) == (0, 0)

    # The declaration date comes
    for module in (C, VAL):
        monkeypatch.setattr(module, "current_dt_str", lambda: "2099-01-01")
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I"})
    assert (body["body"]["missing"], body["body"]["outdated"]) == (0, 1)
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I", "entry_year": 2024})
    assert body["body"]["outdated"] == 0

    generate("2026-I")
    body = await post(client, "cgpa_sgpa", {"acad_session": "2026-I"})
    assert body["body"]["outdated"] == 0


@pytest.fixture
def degrees(db):
    M.VocabItem.create(vocab="Degrees", code="BSC", label="B.Sc.", attrs={"level": "UG"})
    M.VocabItem.create(vocab="Degrees", code="MTE", label="M.Tech", attrs={"level": "PG"})


@pytest.mark.parametrize("degree,cleared", [("MTE", True), ("BSC", False)])
async def test_moving_a_student_to_a_program_of_another_level_clears(
        client, with_row, degrees, degree, cleared):
    stu, _ = with_row
    per = stu.person
    body = await post(client, "user_save", {
        "id": stu.id, "txn_no": stu.txn_no,
        "person": {"id": per.id, "degree": degree, "txn_no": per.txn_no}})
    assert body["status"] == "OK", body
    assert rows_of(stu) == (set() if cleared else {"2026-I"})


async def test_moving_a_student_by_upload_to_a_program_of_another_level_clears(
        client, with_row, degrees):
    stu, _ = with_row
    M.VocabItem.get_or_create(vocab="Departments", code="CSE", defaults={"label": "CSE"})
    csv_text = ("org_id,login_id,first_name,last_name,role,department,degree,year_of_entry,email\n"
                "STU,stu,Stu,User,STU,CSE,MTE,2025,stu@example.com\n")
    fs = FileStorage(BytesIO(csv_text.encode()), filename="users.csv", content_type="text/csv")
    body = await json_of(await client.post("/acadstack/add_users", files={"users_file": fs}))
    assert "Updated 1 users" in body["body"], body
    assert rows_of(stu) == set()


@pytest.mark.parametrize("level,cleared", [("PG", True), ("UG", False)])
async def test_changing_a_program_level_clears_all(client, auth, with_row, level, cleared):
    stu, _ = with_row
    make_user("sup", role="SUP")
    await auth.login("sup")
    bte = M.VocabItem.get((M.VocabItem.vocab == "Degrees") & (M.VocabItem.code == "BTE"))
    body = await post(client, "vocab_save", {"id": bte.id, "vocab": "Degrees", "code": "BTE", "label": "BTE",
                                             "attrs": {"level": level}})
    assert body["status"] == "OK", body
    assert rows_of(stu) == (set() if cleared else {"2026-I"})


async def test_a_conflicting_grade_save_keeps_the_credits_data(client, with_row):
    stu, ce = with_row
    body = await post(client, "coe_save", {"id": ce.id, "enrol_status": "ENRO", "grade": "B",
                                           "txn_no": ce.txn_no + 1})
    assert body["status"] == "ERROR" and "changed by someone else" in body["body"]
    assert rows_of(stu) == {"2026-I"}
    assert not M.GradeChange.select().exists()


def test_generation_waits_for_a_change_that_clears_the_student(db, grading_schemes):
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2025")
    ce = enrol(stu, make_offering("CS101", ltp="3-0-0-6-4", status="F"), grade="A")

    def run():
        try:
            generate("2026-I")
        finally:
            M.db.close()

    with M.db.atomic():
        ce.grade = "F"
        ce.save()
        apiVC.clear_credits_data(ce)
        job = threading.Thread(target=run)
        job.start()
        job.join(2)
        # Generating now would save the A, the committed grade
        assert job.is_alive()
    job.join(10)

    assert saved(stu) == (0, 0, 4, 0, 4, 0)
