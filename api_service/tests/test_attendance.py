"""Tests for attendance: uploading classroom shots, processing an upload,
and the attendance read routes.

Tests whose name starts with a bug code (C22, ...) pin behaviour that
looks wrong; flip them when fixing it.
"""

import json
import os
from datetime import date, datetime, timedelta
from io import BytesIO

import numpy as np
import peewee
import pytest
import requests
from quart.datastructures import FileStorage
from werkzeug.datastructures import MultiDict
from werkzeug.test import encode_multipart

import api_attendance as apiAT
import api_common as apiVC
import models as M
from conftest import enrol, make_offering, make_user, set_event_window

SESSION = "2026-I"


@pytest.fixture
def setup(db):
    ins = make_user("ins", role="FAC")
    s1 = make_user("s1", role="STU", org_id="2024CSB1001")
    s2 = make_user("s2", role="STU", org_id="2024CSB1002")
    co = make_offering(acad_session=SESSION, status="R", instructor=ins)
    return {"ins": ins, "s1": s1, "s2": s2, "co": co,
            "ce1": enrol(s1, co), "ce2": enrol(s2, co)}


@pytest.fixture
def queued(monkeypatch):
    """Records the uploads queued for processing instead of running them."""
    ids = []
    monkeypatch.setattr(apiAT, "_queue_upload", ids.append)
    return ids


def jpeg(name="p.jpg"):
    return FileStorage(BytesIO(b"\xff\xd8jpeg"), filename=name, content_type="image/jpeg")


async def post_photos(client, co_id, names=("p.jpg",), class_type="L", attend_dt=None,
                      extra=()):
    # The test client sends one file per field, so the multipart body that
    # repeats group_photos is built here.
    boundary, body = encode_multipart(MultiDict(
        [("course_offering", str(co_id)), ("class_type", class_type)]
        + ([("attend_dt", attend_dt)] if attend_dt is not None else [])
        + list(extra)
        + [("group_photos", jpeg(n)) for n in names]))
    res = await client.post("/acadstack/mark_attendance", data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}"})
    return await res.get_json()


# ---- /mark_attendance ----

async def test_coordinator_uploads_shots_and_one_job_is_queued(client, auth, app, setup, queued):
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, names=("left.jpg", "right.jpg"),
                             class_type="P")
    up = M.AttendanceUpload.get()
    assert body == {"status": "OK", "body": {"upload_id": up.id,
                                             "message": "Saved 2 photos for processing."}}
    assert (up.offering_id, up.status, up.attend_dt, up.class_type, up.txn_login_id) == (
        setup["co"].id, "PENDING", date.today(), "P", "ins")
    assert [p.original_name for p in up.photos.order_by(M.AttendancePhoto.id)] == [
        "left.jpg", "right.jpg"]
    assert queued == [up.id]


async def test_photo_files_are_written(client, auth, app, setup, queued):
    await auth.login("ins")
    await post_photos(client, setup["co"].id, names=("a.jpg", "b.jpg"))
    for ap in M.AttendancePhoto.select():
        assert os.path.exists(os.path.join(app.config["upload_folder"], "photos", ap.file_name))


async def test_no_photo(client, auth, setup, queued):
    await auth.login("ins")
    res = await client.post("/acadstack/mark_attendance",
                            form={"course_offering": str(setup["co"].id), "class_type": "L"})
    assert (await res.get_json())["body"] == "Please select at least one photo."


async def test_unknown_class_type_rejected(client, auth, setup, queued):
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, class_type="X")
    assert body == {"status": "ERROR", "body": "Please select the type of class."}
    assert M.AttendanceUpload.select().count() == 0


async def test_non_coordinator_cannot_upload(client, auth, setup, queued):
    make_user("fac", role="FAC")
    await auth.login("fac")
    body = await post_photos(client, setup["co"].id)
    assert body["status"] == "ERROR"
    assert M.AttendanceUpload.select().count() == 0
    assert queued == []


async def test_faculty_cannot_upload_for_finished_offering(client, auth, setup, queued):
    M.CourseOffering.update(status="F").execute()
    await auth.login("ins")
    assert (await post_photos(client, setup["co"].id))["status"] == "ERROR"
    assert M.AttendanceUpload.select().count() == 0


async def test_student_cannot_upload(client, auth, setup, queued):
    await auth.login("s1")
    assert (await post_photos(client, setup["co"].id))["status"] == "ERROR"


def days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


async def test_shots_can_be_uploaded_later_for_an_earlier_class(client, auth, setup, queued):
    set_event_window(SESSION, "SESSION")  # from 5 days ago to 5 days ahead
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, attend_dt=days_ago(2))
    assert body["status"] == "OK", body
    assert M.AttendanceUpload.get().attend_dt == date.today() - timedelta(days=2)


async def test_today_needs_no_session_dates(client, auth, setup, queued):
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, attend_dt=date.today().isoformat())
    assert body["status"] == "OK", body
    assert M.AttendanceUpload.get().attend_dt == date.today()


@pytest.mark.parametrize("attend_dt, error", [
    (days_ago(-1), "The class date cannot be in the future."),
    (days_ago(6), "The class date must be within session 2026-I, from "),
    ("yesterday", "Please give the class date as YYYY-MM-DD."),
])
async def test_class_date_outside_the_session_or_ahead_is_refused(
        client, auth, setup, queued, attend_dt, error):
    set_event_window(SESSION, "SESSION")
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, attend_dt=attend_dt)
    assert body["status"] == "ERROR"
    assert body["body"].startswith(error)
    assert M.AttendanceUpload.select().count() == 0
    assert queued == []


async def test_class_date_after_the_session_end_is_refused(client, auth, setup, queued):
    for code, days in (("SESSION_S", 10), ("SESSION_E", 3)):
        M.AcademicCalendar.create(acad_session=SESSION, event_code=code,
                                  event_value=days_ago(days))
    await auth.login("ins")
    assert (await post_photos(client, setup["co"].id, attend_dt=days_ago(3)))["status"] == "OK"
    body = await post_photos(client, setup["co"].id, attend_dt=days_ago(2))
    assert body["body"] == (f"The class date must be within session 2026-I, "
                            f"from {days_ago(10)} to {days_ago(3)}.")


async def test_the_browsers_day_does_not_move_today(client, auth, setup, queued):
    # A browser at UTC+14 is a day ahead of the institute for part of the
    # day; tomorrow is still the future, whatever the form says.
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, attend_dt=days_ago(-1),
                             extra=[("tz_offset", str(-14 * 60))])
    assert body == {"status": "ERROR", "body": "The class date cannot be in the future."}
    assert M.AttendanceUpload.select().count() == 0


@pytest.mark.parametrize("attend_dt", [None, date.today().isoformat()])
async def test_today_outside_the_session_is_refused(client, auth, setup, queued, attend_dt):
    for code, days in (("SESSION_S", 10), ("SESSION_E", 3)):
        M.AcademicCalendar.create(acad_session=SESSION, event_code=code,
                                  event_value=days_ago(days))
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, attend_dt=attend_dt)
    assert body == {"status": "ERROR", "body": f"The class date must be within session "
                    f"2026-I, from {days_ago(10)} to {days_ago(3)}."}
    assert M.AttendanceUpload.select().count() == 0


async def test_earlier_class_date_needs_the_session_dates(client, auth, setup, queued):
    await auth.login("ins")
    body = await post_photos(client, setup["co"].id, attend_dt=days_ago(1))
    assert body == {"status": "ERROR", "body": "The start and end dates of session 2026-I "
                    "are not set, so attendance can be marked only for today."}
    assert M.AttendanceUpload.select().count() == 0


# ---- processing an upload ----

def make_upload(co, shots=("a.jpg",), status="PENDING", class_type="L"):
    up = M.AttendanceUpload.create(offering=co, class_type=class_type, status=status,
                                   txn_login_id="ins")
    for name in shots:
        M.AttendancePhoto.create(upload=up, file_name=f"saved_{up.id}_{name}",
                                 original_name=name)
    return up


def register_faces(*students):
    for s in students:
        M.KnownFace.create(user=s, face_enc=apiVC.np_to_json(np.zeros(2)), photo="f.jpg")


def stub_shots(monkeypatch, by_shot):
    """Makes face matching find, in each shot (by original name), the given
    enrollments, or raise the given exception."""
    def find(path, known, tolerance):
        shot = M.AttendancePhoto.get(M.AttendancePhoto.file_name == os.path.basename(path))
        outcome = by_shot[shot.original_name]
        if isinstance(outcome, Exception):
            raise outcome
        _, infos = known
        found = [i for i in infos if i["enrollment_id"] in outcome]
        return found, [i for i in infos if i not in found], len(outcome) + 1, ""
    monkeypatch.setattr(apiAT.fapi, "find_persons_in_photo", find)


async def process(app, upload_id):
    # Background tasks run with the app context but without a request.
    async with app.app_context():
        apiAT._run_upload(upload_id)


def marks():
    return {(a.enrollment_id, a.attend_dt, a.class_type): a.attend
            for a in M.StudentAttendance.select()}


async def test_present_if_found_in_any_shot(app, setup, monkeypatch):
    register_faces(setup["s1"], setup["s2"])
    s3 = make_user("s3", role="STU", org_id="2024CSB1003")
    ce3 = enrol(s3, setup["co"])
    register_faces(s3)
    up = make_upload(setup["co"], shots=("left.jpg", "right.jpg"))
    stub_shots(monkeypatch, {"left.jpg": {setup["ce1"].id},
                             "right.jpg": {setup["ce2"].id, setup["ce1"].id}})
    await process(app, up.id)
    today = date.today()
    assert marks() == {(setup["ce1"].id, today, "L"): "P", (setup["ce2"].id, today, "L"): "P",
                       (ce3.id, today, "L"): "A"}
    up = M.AttendanceUpload.get_by_id(up.id)
    assert up.status == "DONE"
    result = json.loads(up.result)
    assert result["photos"] == [{"name": "left.jpg", "faces_detected": 2, "matched": 1},
                                {"name": "right.jpg", "faces_detected": 3, "matched": 2}]
    assert [s["roll_no"] for s in result["present"]] == ["2024CSB1001", "2024CSB1002"]
    assert result["absent"] == [{"roll_no": "2024CSB1003", "name": "S3 User"}]
    assert result["other_mark"] == []
    assert result["no_registered_photo"] == []
    # The uploader made the records
    assert {a.txn_login_id for a in M.StudentAttendance.select()} == {"ins"}


async def test_student_enrolled_after_the_class_is_not_marked_absent(app, setup, monkeypatch):
    register_faces(setup["s1"], setup["s2"])
    s3 = make_user("s3", role="STU", org_id="2024CSB1003")
    ce3 = enrol(s3, setup["co"])
    register_faces(s3)
    # The shots of a class held before s2 and s3 enrolled, uploaded later.
    # s2 asked to enrol well before the class, but was approved after it:
    # the day it was enrolled counts, not the day of the request.
    class_day = date.today() - timedelta(days=3)
    M.CourseEnrollment.update(enrolled_on=date.today() - timedelta(days=5)).where(
        M.CourseEnrollment.id == setup["ce1"].id).execute()
    M.CourseEnrollment.update(ins_ts=datetime.now() - timedelta(days=5)).where(
        M.CourseEnrollment.id == setup["ce2"].id).execute()
    up = make_upload(setup["co"])
    M.AttendanceUpload.update(attend_dt=class_day).where(M.AttendanceUpload.id == up.id).execute()
    # s3 was there all the same (e.g. on the waiting list): found means present
    stub_shots(monkeypatch, {"a.jpg": {ce3.id}})
    await process(app, up.id)
    assert marks() == {(setup["ce1"].id, class_day, "L"): "A", (ce3.id, class_day, "L"): "P"}
    result = json.loads(M.AttendanceUpload.get_by_id(up.id).result)
    assert [s["roll_no"] for s in result["present"]] == ["2024CSB1003"]
    assert [s["roll_no"] for s in result["absent"]] == ["2024CSB1001"]
    assert result["enrolled_after_class"] == [{"roll_no": "2024CSB1002", "name": "S2 User"}]
    assert result["other_mark"] == []


async def test_student_without_registered_face_is_listed_not_marked(app, setup, monkeypatch):
    register_faces(setup["s1"])
    up = make_upload(setup["co"])
    stub_shots(monkeypatch, {"a.jpg": {setup["ce1"].id}})
    await process(app, up.id)
    assert marks() == {(setup["ce1"].id, date.today(), "L"): "P"}
    assert json.loads(M.AttendanceUpload.get_by_id(up.id).result)["no_registered_photo"] == [
        {"roll_no": "2024CSB1002", "name": "S2 User"}]


async def test_only_enrolled_students_are_marked(app, setup, monkeypatch):
    dropped = make_user("s3", role="STU", org_id="2024CSB1003")
    enrol(dropped, setup["co"], enrol_status="DROP")
    register_faces(setup["s1"], setup["s2"], dropped)
    up = make_upload(setup["co"])
    stub_shots(monkeypatch, {"a.jpg": {setup["ce1"].id}})
    await process(app, up.id)
    today = date.today()
    assert marks() == {(setup["ce1"].id, today, "L"): "P", (setup["ce2"].id, today, "L"): "A"}
    result = json.loads(M.AttendanceUpload.get_by_id(up.id).result)
    assert "2024CSB1003" not in {s["roll_no"] for k in ("present", "absent",
                                 "no_registered_photo") for s in result[k]}


async def test_photos_never_lower_an_existing_mark(app, setup, monkeypatch):
    register_faces(setup["s1"], setup["s2"])
    today = date.today()
    M.StudentAttendance.create(enrollment=setup["ce1"], attend_dt=today, attend="A")
    M.StudentAttendance.create(enrollment=setup["ce2"], attend_dt=today, attend="L")
    up = make_upload(setup["co"])
    stub_shots(monkeypatch, {"a.jpg": {setup["ce1"].id}})
    await process(app, up.id)
    assert marks() == {(setup["ce1"].id, today, "L"): "P", (setup["ce2"].id, today, "L"): "L"}
    # The details show the marks as recorded
    result = json.loads(M.AttendanceUpload.get_by_id(up.id).result)
    assert (result["present"], result["absent"], result["other_mark"]) == (
        [{"roll_no": "2024CSB1001", "name": "S1 User"}], [],
        [{"roll_no": "2024CSB1002", "name": "S2 User", "attend": "L"}])


async def test_student_found_by_an_earlier_upload_is_listed_present(app, setup, monkeypatch):
    register_faces(setup["s1"], setup["s2"])
    first = make_upload(setup["co"], shots=("first.jpg",))
    second = make_upload(setup["co"], shots=("second.jpg",))
    stub_shots(monkeypatch, {"first.jpg": {setup["ce1"].id}, "second.jpg": {setup["ce2"].id}})
    await process(app, first.id)
    await process(app, second.id)
    result = json.loads(M.AttendanceUpload.get_by_id(second.id).result)
    assert [s["roll_no"] for s in result["present"]] == ["2024CSB1001", "2024CSB1002"]
    assert result["absent"] == []


async def test_each_class_type_has_its_own_record(app, setup, monkeypatch):
    register_faces(setup["s1"], setup["s2"])
    lecture = make_upload(setup["co"], shots=("lec.jpg",), class_type="L")
    lab = make_upload(setup["co"], shots=("lab.jpg",), class_type="P")
    stub_shots(monkeypatch, {"lec.jpg": {setup["ce1"].id}, "lab.jpg": {setup["ce2"].id}})
    await process(app, lecture.id)
    await process(app, lab.id)
    today = date.today()
    assert marks() == {(setup["ce1"].id, today, "L"): "P", (setup["ce2"].id, today, "L"): "A",
                       (setup["ce1"].id, today, "P"): "A", (setup["ce2"].id, today, "P"): "P"}


async def test_failed_shot_records_nothing(app, setup, monkeypatch):
    register_faces(setup["s1"], setup["s2"])
    up = make_upload(setup["co"], shots=("left.jpg", "right.jpg"))
    stub_shots(monkeypatch, {"left.jpg": {setup["ce1"].id},
                             "right.jpg": requests.ConnectionError()})
    await process(app, up.id)
    assert marks() == {}
    up = M.AttendanceUpload.get_by_id(up.id)
    assert up.status == "ERROR"
    assert up.error == ("Could not process photo 'right.jpg': the face recognition service "
                        "could not be reached. No attendance was recorded; use Retry.")


@pytest.mark.parametrize("failing_step", ["recording the failure", "claiming the upload"])
async def test_upload_is_left_retryable_when_the_db_fails(app, setup, monkeypatch, failing_step):
    # The DB connection breaks: the upload cannot even be moved to ERROR on
    # it, and would be left PENDING or PROCESSING with no Retry.
    register_faces(setup["s1"])
    up = make_upload(setup["co"])
    stub_shots(monkeypatch, {"a.jpg": requests.ConnectionError()})
    set_status = apiAT._set_upload_status

    def broken_db(upload_id, from_status, to_status, **fields):
        if failing_step == "claiming the upload" or to_status == "ERROR":
            raise peewee.OperationalError("server closed the connection unexpectedly")
        return set_status(upload_id, from_status, to_status, **fields)
    monkeypatch.setattr(apiAT, "_set_upload_status", broken_db)
    monkeypatch.setattr(apiAT, "FAILURE_RECORD_DELAYS", (0,))
    await process(app, up.id)
    up = M.AttendanceUpload.get_by_id(up.id)
    assert (up.status, up.error) == ("ERROR", "Error when processing the photos. No "
                                     "attendance was recorded; use Retry.")
    assert marks() == {}


async def test_upload_not_pending_is_not_processed_again(app, setup, monkeypatch):
    register_faces(setup["s1"])
    stub_shots(monkeypatch, {"a.jpg": {setup["ce1"].id}})
    for status in ("PROCESSING", "DONE", "ERROR"):
        up = make_upload(setup["co"], status=status)
        await process(app, up.id)
        assert M.AttendanceUpload.get_by_id(up.id).status == status
    assert marks() == {}


async def test_resume_requeues_unfinished_uploads(app, setup, queued):
    pending = make_upload(setup["co"], status="PENDING")
    interrupted = make_upload(setup["co"], status="PROCESSING")
    make_upload(setup["co"], status="DONE")
    make_upload(setup["co"], status="ERROR")
    async with app.app_context():
        await apiAT.resume_attendance_uploads()
    assert sorted(queued) == sorted([pending.id, interrupted.id])
    assert M.AttendanceUpload.get_by_id(interrupted.id).status == "PENDING"


# ---- listing and retrying uploads ----

async def test_coordinator_retries_failed_upload(client, auth, setup, queued):
    up = make_upload(setup["co"], status="ERROR")
    M.AttendanceUpload.update(error="frec down").execute()
    await auth.login("ins")
    body = await (await client.post(f"/acadstack/attendance_upload_retry/{up.id}")).get_json()
    assert body["status"] == "OK"
    up = M.AttendanceUpload.get_by_id(up.id)
    assert (up.status, up.error, up.txn_login_id) == ("PENDING", None, "ins")
    assert queued == [up.id]


async def test_only_failed_upload_can_be_retried(client, auth, setup, queued):
    up = make_upload(setup["co"], status="DONE")
    await auth.login("ins")
    body = await (await client.post(f"/acadstack/attendance_upload_retry/{up.id}")).get_json()
    assert body == {"status": "ERROR", "body": "Only a failed upload can be retried."}
    assert queued == []


async def test_other_faculty_cannot_retry(client, auth, setup, queued):
    up = make_upload(setup["co"], status="ERROR")
    make_user("fac", role="FAC")
    await auth.login("fac")
    body = await (await client.post(f"/acadstack/attendance_upload_retry/{up.id}")).get_json()
    assert body["status"] == "ERROR"
    assert M.AttendanceUpload.get_by_id(up.id).status == "ERROR"


async def test_coordinator_lists_uploads_with_outcome(client, auth, setup):
    up = make_upload(setup["co"], shots=("a.jpg", "b.jpg"), status="DONE", class_type="T")
    M.AttendanceUpload.update(result=json.dumps({"present": []})).execute()
    await auth.login("ins")
    body = await (await client.get(f"/acadstack/attendance_uploads/{setup['co'].id}")).get_json()
    assert body["status"] == "OK"
    [row] = body["body"]
    assert (row["id"], row["attend_dt"], row["class_type"], row["status"], row["uploaded_by"],
            row["photos"], row["result"]) == (up.id, date.today().isoformat(), "T", "DONE", "ins",
                                              ["a.jpg", "b.jpg"], {"present": []})


@pytest.mark.parametrize("login, role, allowed", [
    ("aca", "ACA", True), ("fac", "FAC", False), ("s1", None, False)])
async def test_who_lists_uploads(client, auth, setup, login, role, allowed):
    make_upload(setup["co"])
    if role:
        make_user(login, role=role)
    await auth.login(login)
    body = await (await client.get(f"/acadstack/attendance_uploads/{setup['co'].id}")).get_json()
    assert (body["status"] == "OK") == allowed


# ---- read routes ----

async def test_student_reads_own_attendance(client, auth, setup):
    M.StudentAttendance.create(enrollment=setup["ce1"], attend_dt=date(2026, 8, 1), attend="P")
    M.StudentAttendance.create(enrollment=setup["ce1"], attend_dt=date(2026, 8, 2), attend="A")
    await auth.login("s1")
    body = await (await client.get(f"/acadstack/get_student_att_details/{setup['ce1'].id}")).get_json()
    assert body["status"] == "OK"
    assert body["body"]["rollNo"] == "2024CSB1001"
    assert sorted(r["attendance"] for r in body["body"]["records"]) == ["A", "P"]


async def test_student_sees_shots_of_processed_uploads_of_the_class(client, auth, setup):
    today = date.today()
    M.StudentAttendance.create(enrollment=setup["ce1"], attend_dt=today, attend="P")
    M.StudentAttendance.create(enrollment=setup["ce1"], attend_dt=today, attend="A",
                               class_type="P")
    lecture = make_upload(setup["co"], shots=("a.jpg", "b.jpg"), status="DONE")
    make_upload(setup["co"], shots=("failed.jpg",), status="ERROR")
    lab = make_upload(setup["co"], shots=("lab.jpg",), status="DONE", class_type="P")
    await auth.login("s1")
    body = await (await client.get(f"/acadstack/get_student_att_details/{setup['ce1'].id}")).get_json()
    photos = {r["classType"]: r["photos"] for r in body["body"]["records"]}
    assert photos == {"L": [f"saved_{lecture.id}_a.jpg", f"saved_{lecture.id}_b.jpg"],
                      "P": [f"saved_{lab.id}_lab.jpg"]}


async def test_student_cannot_read_others_attendance(client, auth, setup):
    await auth.login("s1")
    body = await (await client.get(f"/acadstack/get_student_att_details/{setup['ce2'].id}")).get_json()
    assert body["status"] == "ERROR"


async def test_student_cannot_read_class_attendance_on_date(client, auth, setup):
    M.StudentAttendance.create(enrollment=setup["ce2"], attend_dt=date(2026, 8, 1), attend="P")
    make_user("outsider", role="STU")
    await auth.login("outsider")
    body = await (await client.get(
        f"/acadstack/course_attd_on_date/{setup['co'].id}/2026-08-01/L")).get_json()
    assert body["status"] == "ERROR"


async def test_instructor_reads_class_attendance_on_date(client, auth, setup):
    M.StudentAttendance.create(enrollment=setup["ce2"], attend_dt=date(2026, 8, 1), attend="P")
    M.StudentAttendance.create(enrollment=setup["ce1"], attend_dt=date(2026, 8, 1), attend="P",
                               class_type="P")
    await auth.login("ins")
    body = await (await client.get(
        f"/acadstack/course_attd_on_date/{setup['co'].id}/2026-08-01/L")).get_json()
    assert body["status"] == "OK"
    assert [r["roll_no"] for r in body["body"]] == ["2024CSB1002"]


async def test_student_sees_only_own_row_of_class_roster(client, auth, setup):
    await auth.login("s1")
    body = await (await client.get(
        f"/acadstack/get_course_enrollments/{setup['co'].id}")).get_json()
    assert [r["org_id"] for r in body["body"]] == ["2024CSB1001"]


async def test_instructor_sees_whole_class_roster(client, auth, setup):
    await auth.login("ins")
    body = await (await client.get(
        f"/acadstack/get_course_enrollments/{setup['co'].id}")).get_json()
    assert sorted(r["org_id"] for r in body["body"]) == ["2024CSB1001", "2024CSB1002"]
    assert {r["acad_session"] for r in body["body"]} == {SESSION}


async def test_daywise_attendance_has_a_row_per_class(client, auth, setup):
    for ce, mark in ((setup["ce1"], "P"), (setup["ce2"], "A")):
        M.StudentAttendance.create(enrollment=ce, attend_dt=date(2026, 8, 1), attend=mark)
    # A lab the same day that everyone missed still counts as a class
    for ce in (setup["ce1"], setup["ce2"]):
        M.StudentAttendance.create(enrollment=ce, attend_dt=date(2026, 8, 1), attend="A",
                                   class_type="P")
    await auth.login("ins")
    body = await (await client.get(f"/acadstack/daywise_att/{setup['co'].id}")).get_json()
    assert body["status"] == "OK"
    assert [(r["attend_dt"], r["class_type"], r["present"], r["total"]) for r in body["body"]] == [
        ("2026-08-01", "L", 1, 2), ("2026-08-01", "P", 0, 2)]


async def test_daywise_attendance_counts_only_enrolled_students(client, auth, setup):
    dropped = enrol(make_user("s3", role="STU", org_id="2024CSB1003"), setup["co"],
                    enrol_status="DROP")
    for ce in (setup["ce1"], setup["ce2"], dropped):
        M.StudentAttendance.create(enrollment=ce, attend_dt=date(2026, 8, 1), attend="P")
    await auth.login("ins")
    body = await (await client.get(f"/acadstack/daywise_att/{setup['co'].id}")).get_json()
    assert [(r["present"], r["total"]) for r in body["body"]] == [(2, 2)]


async def test_classes_held_count_each_class_type(client, auth, setup):
    for dt, ct in ((date(2026, 8, 1), "L"), (date(2026, 8, 1), "P"), (date(2026, 8, 2), "L")):
        for ce in (setup["ce1"], setup["ce2"]):
            M.StudentAttendance.create(enrollment=ce, attend_dt=dt, attend="P", class_type=ct)
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await (await client.get(f"/acadstack/course_lect_in_session/{SESSION}")).get_json()
    assert body["body"]["data"] == [{"lecture": 3, "acad_session": SESSION,
                                     "code": "CS101", "title": "CS101 title"}]


async def test_daywise_attendance_denied_to_student(client, auth, setup):
    await auth.login("s1")
    body = await (await client.get(f"/acadstack/daywise_att/{setup['co'].id}")).get_json()
    assert body["status"] == "ERROR"


# ---- face service proxy ----

import base64
import json

import face_api_proxy as fapi


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def fake_service(monkeypatch, body):
    """Replaces the HTTP call to the face service; returns the recorded calls."""
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(body)
    monkeypatch.setattr(fapi.requests, "post", post)
    return calls


@pytest.fixture
def reload_fapi(monkeypatch):
    """Reloads face_api_proxy under the test's env, and again on teardown
    under the restored env, so API_URL is back to the session's value."""
    import importlib
    yield lambda: importlib.reload(fapi)
    monkeypatch.undo()
    importlib.reload(fapi)


def test_face_service_url_comes_from_env(monkeypatch, reload_fapi):
    monkeypatch.setenv("FREC_HOST", "localhost")
    monkeypatch.setenv("FREC_PORT", "6070")
    reload_fapi()
    assert fapi.API_URL == "http://localhost:6070"

    monkeypatch.delenv("FREC_HOST")
    monkeypatch.delenv("FREC_PORT")
    reload_fapi()
    assert fapi.API_URL == "http://frec_service:5060"


def test_c24_known_faces_are_sent_and_results_mapped_back(monkeypatch, tmp_path):
    photo = tmp_path / "group.jpg"
    photo.write_bytes(b"jpeg")
    calls = fake_service(monkeypatch, {"found": [1], "missing": [0], "total_faces": 3,
                                       "marked_image": "data:image/jpeg;base64,"})
    infos = [{"enrollment_id": 10}, {"enrollment_id": 11}]
    found, missing, faces, _ = fapi.find_persons_in_photo(
        str(photo), ([[0.1, 0.2], [0.3, 0.4]], infos))
    assert (found, missing, faces) == ([infos[1]], [infos[0]], 3)
    url, kwargs = calls[0]
    assert url.endswith("/find_persons_in_photo")
    assert json.loads(kwargs["data"]["known_encodings"]) == [[0.1, 0.2], [0.3, 0.4]]
    assert json.loads(kwargs["data"]["known_names"]) == [0, 1]
    assert kwargs["timeout"] == fapi.TIMEOUT


def test_c24_marked_photo_is_decoded(monkeypatch, tmp_path):
    (tmp_path / "group.jpg").write_bytes(b"jpeg")
    args = (str(tmp_path / "group.jpg"), [[0.1, 0.2], [0.3, 0.4]], 1)
    calls = fake_service(monkeypatch, {"marked_image": "data:image/jpeg;base64,"
                                       + base64.b64encode(b"marked").decode()})
    assert fapi.mark_person_in_photo(*args).getvalue() == b"marked"
    url, kwargs = calls[0]
    assert url.endswith("/mark_person_in_photo")
    assert list(kwargs["files"]) == ["group_photo"]
    assert json.loads(kwargs["data"]["known_encodings"]) == [[0.1, 0.2], [0.3, 0.4]]
    assert kwargs["data"]["person_index"] == 1
    fake_service(monkeypatch, {"marked_image": None, "message": "Person not found"})
    assert fapi.mark_person_in_photo(*args) is None


def test_c24_text_is_written_on_the_image_field(monkeypatch, tmp_path):
    (tmp_path / "p.jpg").write_bytes(b"jpeg")
    calls = fake_service(monkeypatch, {"marked_image": "data:image/jpeg;base64,"
                                       + base64.b64encode(b"texted").decode()})
    assert fapi.write_text_on_image(str(tmp_path / "p.jpg"), "hi", (1, 2)).getvalue() == b"texted"
    assert list(calls[0][1]["files"]) == ["image"]


async def test_student_is_marked_in_class_photo_as_the_class_was_matched(
        client, auth, setup, monkeypatch):
    # Each student has their own face; the person is picked out of the whole
    # class, as when the attendance was marked.
    for k, s in enumerate((setup["s1"], setup["s2"])):
        M.KnownFace.create(user=s, face_enc=apiVC.np_to_json(np.full(2, float(k))),
                           photo="f.jpg")
    up = make_upload(setup["co"], status="DONE")
    calls = []

    def mark(group_path, known_faces, person_index, tolerance):
        calls.append((os.path.basename(group_path), [list(f) for f in known_faces],
                      person_index))
        return BytesIO(b"marked")
    monkeypatch.setattr(fapi, "mark_person_in_photo", mark)
    await auth.login("s2")
    res = await client.get(f"/acadstack/get_class_photo/saved_{up.id}_a.jpg/{setup['s2'].id}")
    assert await res.get_data() == b"marked"
    [(photo, known_faces, index)] = calls
    assert photo == f"saved_{up.id}_a.jpg"
    assert sorted(known_faces) == [[0.0, 0.0], [1.0, 1.0]]
    assert known_faces[index] == [1.0, 1.0]
