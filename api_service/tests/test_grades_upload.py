"""Characterization tests for the grades CSV upload (``/grades_upload``).

Most tests also put the same CSV in the uploader's folder first, which the
route overwrites with the uploaded file.
"""

import csv
import os
from io import BytesIO, StringIO

import pytest
from quart.datastructures import FileStorage

import api_common
import models as M
import settings
from conftest import enrol, make_offering, make_user, set_event_window, ten_point_scheme

SESSION = "2026-I"
HEADER = "first_name,last_name,roll_no,grade"

pytestmark = pytest.mark.usefixtures("grading_schemes")


@pytest.fixture
def setup(db):
    ins = make_user("ins", role="FAC")
    s1 = make_user("s1", role="STU", org_id="2024CSB1001")
    s2 = make_user("s2", role="STU", org_id="2024CSB1002")
    co = make_offering(acad_session=SESSION, status="R", instructor=ins)
    set_event_window(SESSION, "GRADE_SUB")
    return {"ins": ins, "co": co, "ce1": enrol(s1, co), "ce2": enrol(s2, co)}


async def upload(client, app, login_id, co_id, csv_text, seed_file=True, components=None):
    if seed_file:
        folder = os.path.join(app.config["upload_folder"], login_id)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "grades.csv"), "w") as f:
            f.write(csv_text)
    fs = FileStorage(BytesIO(csv_text.encode()), filename="grades.csv",
                     content_type="text/csv")
    res = await client.post("/acadstack/grades_upload",
                            form={"course_offering": str(co_id),
                                  **({"components": components} if components else {})},
                            files={"grades_file": fs})
    return await res.get_json()


def grades(*ces):
    return [M.CourseEnrollment.get_by_id(ce.id).grade for ce in ces]


GOOD_CSV = f"{HEADER}\nA,B,2024CSB1001,A\nC,D,2024csb1002,b-\n"


async def test_fresh_upload_is_saved_and_processed(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV, seed_file=False)
    assert body["status"] == "OK"
    assert grades(setup["ce1"], setup["ce2"]) == ["A", "B-"]


async def test_coordinator_uploads_grades(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert body["status"] == "OK"
    assert "updated 2 records" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["A", "B-"]
    assert M.CourseEnrollment.get_by_id(setup["ce1"].id).txn_no == 2


async def test_unchanged_grades_are_not_counted(client, auth, app, setup):
    M.CourseEnrollment.update(grade="A").where(M.CourseEnrollment.id == setup["ce1"].id).execute()
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert "updated 1 records" in body["body"]


async def test_upload_that_changes_nothing_says_so(client, auth, app, setup):
    await auth.login("ins")
    await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert body["status"] == "OK" and body["body"].startswith("No changes were made")


async def test_academic_section_can_upload(client, auth, app, setup):
    make_user("aca", role="ACA")
    await auth.login("aca")
    assert (await upload(client, app, "aca", setup["co"].id, GOOD_CSV))["status"] == "OK"
    assert grades(setup["ce1"], setup["ce2"]) == ["A", "B-"]


async def test_non_coordinator_cannot_upload(client, auth, app, setup):
    other = make_user("other", role="FAC")
    M.CourseInstructor.create(offering=setup["co"], instructor=other, is_coordinator=False)
    await auth.login("other")
    body = await upload(client, app, "other", setup["co"].id, GOOD_CSV)
    assert body["status"] == "ERROR"
    assert "coordinator" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]


async def test_upload_closed_outside_grade_submission_window(client, auth, app, setup):
    M.AcademicCalendar.delete().execute()
    set_event_window(SESSION, "GRADE_SUB", open_=False)
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert body == {"status": "ERROR", "body": "Grades upload is not open!"}


async def test_faculty_cannot_upload_for_finished_offering(client, auth, app, setup):
    M.CourseOffering.update(status="F").execute()
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert body["status"] == "ERROR"
    assert "ended/canceled" in body["body"]


async def test_missing_offering_id(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", "", GOOD_CSV)
    assert body["status"] == "ERROR"
    assert "not selected the course" in body["body"]


async def test_bad_header(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        "roll_no,grade\n2024CSB1001,A\n2024CSB1002,A\n")
    assert "Invalid header row" in body["body"]


async def test_header_only_file(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, HEADER + "\n")
    assert "No grades found" in body["body"]


async def test_invalid_grade(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER}\nA,B,2024CSB1001,A+\nC,D,2024CSB1002,B\n")
    assert "Found invalid grades" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]


async def test_grades_come_from_the_grading_schemes(client, auth, app, setup):
    # The students' programs have no level, so they are graded as PG.
    s = ten_point_scheme("PG", name="Pass/fail")
    s["grades"] = [dict(s["grades"][0], grade="P", points=4), s["grades"][8]]
    settings.save("grading_schemes", [s])
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER}\nA,B,2024CSB1001,A\nC,D,2024CSB1002,P\n")
    assert "Found invalid grades" in body["body"]
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER}\nA,B,2024CSB1001,P\nC,D,2024CSB1002,F\n")
    assert body["status"] == "OK"
    assert grades(setup["ce1"], setup["ce2"]) == ["P", "F"]


async def test_grade_must_be_in_the_scheme_of_the_students_level(client, auth, app, setup):
    # The students' programs have no level, so they are graded as PG.
    pg = ten_point_scheme("PG", name="Pass/fail")
    pg["grades"] = [dict(pg["grades"][0], grade="P", points=4), pg["grades"][8]]
    settings.save("grading_schemes", [ten_point_scheme("UG"), pg])
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER}\nA,B,2024CSB1001,P\nC,D,2024CSB1002,A\n")
    assert body["status"] == "ERROR"
    assert "Invalid grade A assigned to 2024CSB1002 (PG student)" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]


async def test_missing_enrolled_roll_number(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, f"{HEADER}\nA,B,2024CSB1001,A\n")
    assert "missing" in body["body"] and "2024CSB1002" in body["body"]
    assert grades(setup["ce1"]) == ["NA"]


async def test_roll_number_not_enrolled(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        GOOD_CSV + "E,F,2024CSB9999,A\n")
    assert "not enrolled" in body["body"] and "2024CSB9999" in body["body"]


async def test_audit_enrolment_rejects_credit_grade_and_rolls_back(client, auth, app, setup):
    M.CourseEnrollment.update(enrol_type="A").where(
        M.CourseEnrollment.id == setup["ce2"].id).execute()
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert body["status"] == "ERROR"
    assert "audited course" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]


async def test_audit_enrolment_accepts_audit_grade(client, auth, app, setup):
    M.CourseEnrollment.update(enrol_type="A").where(
        M.CourseEnrollment.id == setup["ce2"].id).execute()
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER}\nA,B,2024CSB1001,A\nC,D,2024CSB1002,NP\n")
    assert body["status"] == "OK"
    assert grades(setup["ce1"], setup["ce2"]) == ["A", "NP"]


async def test_student_cannot_upload(client, auth, app, setup):
    await auth.login("s1")
    body = await upload(client, app, "s1", setup["co"].id, GOOD_CSV)
    assert body["status"] == "ERROR"
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]


async def test_roll_numbers_in_lower_case_are_matched(client, auth, app, db):
    ins = make_user("ins", role="FAC")
    ce = enrol(make_user("s1", role="STU", org_id="fa27-0001"),
               make_offering(acad_session=SESSION, status="R", instructor=ins))
    set_event_window(SESSION, "GRADE_SUB")
    await auth.login("ins")
    body = await upload(client, app, "ins", ce.course_offering.id,
                        f"{HEADER}\nA,B,fa27-0001,A\n")
    assert body["status"] == "OK", body
    assert grades(ce) == ["A"]


@pytest.fixture
def comps(setup):
    return {code: M.EvalComponent.create(offering=setup["co"], code=code, label=code)
            for code in ("MSE", "LAB1")}


def scores(ce):
    return {es.component.code: float(es.score)
            for es in M.EvalScore.select().where(M.EvalScore.enrolment == ce.id)}


SCORES_CSV = f"{HEADER},mse,lab1\nA,B,2024CSB1001,A,72.5,90\nC,D,2024CSB1002,B,40,\n"


async def test_component_scores_are_saved_with_grades(client, auth, app, setup, comps):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, SCORES_CSV, components="MSE,LAB1")
    assert body["status"] == "OK"
    assert grades(setup["ce1"], setup["ce2"]) == ["A", "B"]
    assert scores(setup["ce1"]) == {"MSE": 72.5, "LAB1": 90}
    assert scores(setup["ce2"]) == {"MSE": 40}


async def test_reupload_updates_scores_and_blank_keeps_them(client, auth, app, setup, comps):
    await auth.login("ins")
    await upload(client, app, "ins", setup["co"].id, SCORES_CSV, components="MSE,LAB1")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER},mse,lab1\nA,B,2024CSB1001,A,80,\nC,D,2024CSB1002,B,40,\n",
                        components="MSE,LAB1")
    assert "updated 1 records" in body["body"]
    assert scores(setup["ce1"]) == {"MSE": 80, "LAB1": 90}
    assert scores(setup["ce2"]) == {"MSE": 40}


async def test_only_selected_components_are_read(client, auth, app, setup, comps):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, SCORES_CSV, components="LAB1")
    assert body["status"] == "OK"
    assert scores(setup["ce1"]) == {"LAB1": 90}


@pytest.mark.parametrize("bad", ["101", "-1", "abc", "nan"])
async def test_invalid_score_rejects_the_upload(client, auth, app, setup, comps, bad):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER},mse\nA,B,2024CSB1001,A,50\nC,D,2024CSB1002,B,{bad}\n",
                        components="MSE")
    assert "Found invalid scores" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]
    assert scores(setup["ce1"]) == {}


async def test_unknown_component_rejected(client, auth, app, setup, comps):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, SCORES_CSV, components="MSE,ESE")
    assert "Not evaluation components" in body["body"]


async def test_selected_component_missing_from_header(client, auth, app, setup, comps):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV, components="MSE")
    assert "no columns for the selected evaluation components" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]


async def test_scores_of_audit_rejection_are_rolled_back(client, auth, app, setup, comps):
    M.CourseEnrollment.update(enrol_type="A").where(
        M.CourseEnrollment.id == setup["ce2"].id).execute()
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, SCORES_CSV, components="MSE,LAB1")
    assert body["status"] == "ERROR"
    assert scores(setup["ce1"]) == {}



async def test_downloaded_file_with_filled_grades_can_be_uploaded(client, auth, app, setup):
    # A student without a last name (NULL) and one whose name has a comma
    M.User.update(last_name=None).where(M.User.id == setup["ce1"].student_id).execute()
    M.User.update(first_name="Rao, K").where(M.User.id == setup["ce2"].student_id).execute()
    await auth.login("ins")
    res = await client.get(f"/acadstack/download_enrollments_for_grades/{setup['co'].id}")
    assert res.status_code == 200
    rows = list(csv.reader((await res.get_data(as_text=True)).splitlines()))
    assert rows[0] == ["FIRST_NAME", "LAST_NAME", "ROLL_NO", "GRADE"]
    assert rows[1][:2] == ["S1", ""] and rows[2][:2] == ["RAO, K", "USER"]

    out = StringIO()
    csv.writer(out).writerows(rows[:1] + [r[:3] + [g] for r, g in zip(rows[1:], ["A", "B"])])
    body = await upload(client, app, "ins", setup["co"].id, out.getvalue())
    assert body["status"] == "OK", body
    assert grades(setup["ce1"], setup["ce2"]) == ["A", "B"]


async def test_row_with_too_few_columns_is_reported(client, auth, app, setup):
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, f"{HEADER}\nA,B,2024CSB1001\n")
    assert body["status"] == "ERROR" and "fewer than 4 columns" in body["body"]


async def _enrolment_grades(client, co_id):
    body = await (await client.get(f"/acadstack/get_course_enrollments/{co_id}")).get_json()
    assert body["status"] == "OK", body
    return [r.get("grade", "hidden") for r in body["body"]]


@pytest.mark.parametrize("login, role, teaches, shown", [
    ("coord", "FAC", "coordinator", True),
    ("inst", "FAC", "instructor", True),
    ("fac", "FAC", None, False),
    ("aca", "ACA", None, True),
    ("stu", "STU", None, False),
])
async def test_enrolment_list_shows_grades_to_who_may_see_them(client, auth, db,
                                                              login, role, teaches, shown):
    user = make_user(login, role=role)
    co = make_offering(acad_session=SESSION,
                       instructor=user if teaches else make_user("other", role="FAC"),
                       is_coordinator=teaches == "coordinator")
    stu = user if role == "STU" else make_user("stu1", role="STU")
    enrol(stu, co, grade="A")
    await auth.login(login)
    assert await _enrolment_grades(client, co.id) == ["A" if shown else "hidden"]


async def test_upload_clears_the_saved_credits_data_of_changed_grades(client, auth, app, setup):
    for ce in (setup["ce1"], setup["ce2"]):
        M.StudentCredits.create(student=ce.student, acad_session=SESSION, sgpa=8, cgpa=8,
                                cred_earned=4, cred_registered=4, cred_earned_total=4)
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id,
                        f"{HEADER}\nA,B,2024CSB1001,A\nC,D,2024CSB1002,NA\n")
    assert body["status"] == "OK", body
    assert [sc.student_id for sc in M.StudentCredits.select()] == [setup["ce2"].student_id]


async def test_row_changed_during_the_upload_rolls_back_the_whole_upload(
        client, auth, app, setup, monkeypatch):
    for ce in (setup["ce1"], setup["ce2"]):
        M.StudentCredits.create(student=ce.student, acad_session=SESSION, sgpa=8, cgpa=8,
                                cred_earned=4, cred_registered=4, cred_earned_total=4)
    real_update = api_common.update_entity

    def update_after_someone_else(entity, obj, *args, **kwargs):
        # Another user saves the second enrolment after the upload read it
        if entity is M.CourseEnrollment and obj.id == setup["ce2"].id:
            M.CourseEnrollment.update(txn_no=M.CourseEnrollment.txn_no + 1).where(
                M.CourseEnrollment.id == obj.id).execute()
        return real_update(entity, obj, *args, **kwargs)

    monkeypatch.setattr(api_common, "update_entity", update_after_someone_else)
    await auth.login("ins")
    body = await upload(client, app, "ins", setup["co"].id, GOOD_CSV)
    assert body["status"] != "OK"
    assert "2024CSB1002 was changed by someone else" in body["body"]
    assert grades(setup["ce1"], setup["ce2"]) == ["NA", "NA"]
    assert M.GradeChange.select().count() == 0
    assert M.StudentCredits.select().count() == 2
