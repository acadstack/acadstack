"""View functions related to student attendance.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "MIT"
__version__ = "0.1"
__status__ = "Development"
"""


import json
import os
import time
import uuid
from quart import Blueprint, request, current_app as APP
from datetime import datetime as DT, timedelta, timezone
import logging
import requests
import validation_checks as VAL
import api_common as apiVC
import settings as ST
import models as DB
import common as C
import face_api_proxy as fapi
import policy as P


# How many of an offering's latest uploads the upload screen lists
RECENT_UPLOADS = 20
# Seconds to wait before each attempt to record that an upload failed when
# the DB itself failed, so that a short DB outage leaves the upload retryable
# rather than stuck in PROCESSING
FAILURE_RECORD_DELAYS = (0, 10, 60)
# Seconds to receive an upload's body in: up to 16 MiB of shots from a phone
# on a slow mobile uplink. Quart's default is 60 s.
UPLOAD_BODY_TIMEOUT = 600


def init_routes(bp: Blueprint):
    bp.add_url_rule('/att_find', view_func=attendance_find, methods=['POST'])
    bp.add_url_rule('/mark_attendance', view_func=mark_attendance, methods=['POST'])
    bp.add_url_rule('/attendance_uploads/<int:co_id>', view_func=get_attendance_uploads,
                    methods=['GET'])
    bp.add_url_rule('/attendance_upload_retry/<int:upload_id>',
                    view_func=retry_attendance_upload, methods=['POST'])
    bp.add_url_rule('/get_student_att_details/<int:my_id>', view_func=get_student_attendance_details,
                       methods=['GET'])
    bp.add_url_rule('/daywise_att/<int:co_id>', view_func=get_daywise_attendance, methods=['GET'])
    bp.add_url_rule('/course_attd_on_date/<int:co_id>/<string:att_dt>/<string:class_type>',
                    view_func=get_course_attd_on_date, methods=['GET'])


def _class_types():
    return {e["id"] for e in C.static_data_json()["ClassTypes"]}


def _uploader_today(tz_offset):
    """Today where the uploader is, from their browser's UTC offset in minutes
    (JavaScript's getTimezoneOffset: UTC minus local time); the server's today
    when not given. The server's clock is on its own time zone (TZ in the
    env file), which may not be the uploader's, so it cannot tell the
    uploader's day by itself."""
    if not tz_offset:
        return DT.now().date()
    try:
        minutes = int(tz_offset)
    except ValueError:
        raise C.AcadStackException("Invalid time zone offset.")
    # Time zones run from UTC-12:00 to UTC+14:00
    if not -14 * 60 <= minutes <= 12 * 60:
        raise C.AcadStackException("Invalid time zone offset.")
    return (DT.now(timezone.utc) - timedelta(minutes=minutes)).date()


def _class_date(text, co_id, today):
    """The date of the class an upload marks, from the YYYY-MM-DD text: today
    when blank, else a day of the offering's session that is not after today.
    Raises AcadStackException."""
    if not text:
        return today
    try:
        day = DT.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise C.AcadStackException("Please give the class date as YYYY-MM-DD.")
    if day > today:
        raise C.AcadStackException("The class date cannot be in the future.")
    if day == today:
        return day
    acad_session = DB.CourseOffering.get_by_id(co_id).acad_session
    AC = DB.AcademicCalendar
    dates = {r.event_code: r.event_value for r in AC.select().where(
        (AC.acad_session == acad_session) & (AC.event_code << ["SESSION_S", "SESSION_E"]))}
    start, end = dates.get("SESSION_S"), dates.get("SESSION_E")
    if not (start and end):
        raise C.AcadStackException(f"The start and end dates of session {acad_session} "
                                   "are not set, so attendance can be marked only for today.")
    if not start <= day.isoformat() <= end:
        raise C.AcadStackException(f"The class date must be within session {acad_session}, "
                                   f"from {start} to {end}.")
    return day


# ---- Processing an upload ----
#
# An upload is all the shots of one class. A student is present when found in
# any shot. The upload's DB row holds its state, so that nothing accepted is
# lost: processing resumes after a restart (resume_attendance_uploads) and a
# failed upload can be retried without taking the shots again.

def _queue_upload(upload_id):
    APP.add_background_task(_run_upload, upload_id)


def _run_upload(upload_id):
    # Runs as a background task on a worker thread, which needs its own
    # DB connection.
    try:
        with DB.db.connection_context():
            _process_upload(upload_id)
    except Exception:
        # Only a DB failure gets here: _process_upload could not even record
        # that the upload failed.
        logging.exception(f"Error when processing attendance upload {upload_id}.")
        _record_failure(upload_id)


def _record_failure(upload_id):
    """Moves an upload that could not be processed to ERROR, so that it can be
    retried. Each attempt takes a fresh DB connection, as the one in use
    may be broken."""
    U = DB.AttendanceUpload
    for delay in FAILURE_RECORD_DELAYS:
        time.sleep(delay)
        try:
            with DB.db.connection_context():
                U.update(status="ERROR", upd_ts=DT.now(), txn_no=U.txn_no + 1,
                         error="Error when processing the photos. No attendance "
                               "was recorded; use Retry.").where(
                    (U.id == upload_id) & U.status.in_(("PENDING", "PROCESSING"))).execute()
            return
        except Exception:
            logging.exception(f"Could not record that attendance upload {upload_id} failed.")
    logging.error(f"Attendance upload {upload_id} is left unfinished; it is resumed "
                  "when the server restarts.")


def _set_upload_status(upload_id, from_status, to_status, **fields):
    """Moves the upload from one status to another; returns False if it was
    not in from_status. The update keeps txn_login_id, the uploader."""
    U = DB.AttendanceUpload
    return U.update(status=to_status, upd_ts=DT.now(), txn_no=U.txn_no + 1, **fields).where(
        (U.id == upload_id) & (U.status == from_status)).execute() == 1


def _process_upload(upload_id):
    # Claiming the upload makes a second run of the same upload (e.g. resumed
    # at startup and retried) do nothing.
    if not _set_upload_status(upload_id, "PENDING", "PROCESSING"):
        logging.info(f"Attendance upload {upload_id} is not pending. Ignoring.")
        return
    logging.info(f"Processing attendance upload ID={upload_id}")
    try:
        upload = DB.AttendanceUpload.get_by_id(upload_id)
        face_encs, students, no_photo = get_face_enc_and_user_info(upload.offering)
        found, shots = set(), []
        for photo in upload.photos.order_by(DB.AttendancePhoto.id):
            try:
                file_path = os.path.join(apiVC.get_upload_folder("photos"), photo.file_name)
                names_found, _, faces, _ = fapi.find_persons_in_photo(
                    file_path, (face_encs, students), ST.get("face_match_tolerance"))
            except Exception as ex:
                # All or nothing: a student found only in this shot would be
                # marked absent.
                logging.exception(f"Error when matching faces in {photo.file_name}.")
                raise C.AcadStackException(
                    f"Could not process photo '{photo.original_name}': "
                    f"{_shot_failure_reason(ex)}. No attendance was recorded; use Retry.")
            found.update(s["enrollment_id"] for s in names_found)
            shots.append({"name": photo.original_name, "faces_detected": faces,
                          "matched": len(names_found)})

        with DB.db.atomic():
            marks = _record_attendance(upload, [s["enrollment_id"] for s in students], found)

            def listed(people):
                return [{"roll_no": s["roll_no"], "name": s["name"]} for s in people]

            # As recorded, which is not what this upload found when an
            # existing mark was kept
            result = {"photos": shots,
                      "present": listed(s for s in students
                                        if marks.get(s["enrollment_id"]) == "P"),
                      "absent": listed(s for s in students
                                       if marks.get(s["enrollment_id"]) == "A"),
                      "other_mark": [{"roll_no": s["roll_no"], "name": s["name"],
                                      "attend": marks[s["enrollment_id"]]}
                                     for s in students
                                     if marks.get(s["enrollment_id"], "P") not in ("P", "A")],
                      "enrolled_after_class": listed(s for s in students
                                                     if s["enrollment_id"] not in marks),
                      "no_registered_photo": listed(no_photo)}
            if not _set_upload_status(upload_id, "PROCESSING", "DONE",
                                      error=None, result=json.dumps(result)):
                raise C.AcadStackException("The upload changed while it was processed.")
        logging.info(f"Updated the attendance records for upload ID: {upload_id}")
    except C.AcadStackException as ae:
        _set_upload_status(upload_id, "PROCESSING", "ERROR", error=str(ae))
    except Exception:
        logging.exception(f"Error when processing attendance upload {upload_id}.")
        _set_upload_status(upload_id, "PROCESSING", "ERROR",
                           error="Error when processing the photos. No attendance "
                                 "was recorded; use Retry.")


def _shot_failure_reason(ex):
    if isinstance(ex, FileNotFoundError):
        return "the saved photo file is missing"
    if isinstance(ex, (requests.ConnectionError, requests.Timeout)):
        return "the face recognition service could not be reached"
    return "the face recognition service failed on it"


def _record_attendance(upload, enrollment_ids, found):
    """Marks the students found present, and the others absent when they have
    no record yet for the class: photos never lower an existing mark (such as
    L, on leave), as a student may be missed by the camera. Inserting with ON
    CONFLICT makes this safe against concurrent uploads for the same class;
    inserting in enrollment order makes them lock the rows in the same order,
    so they cannot deadlock. A student not found who enrolled after the
    class (as an upload may be made later) gets no mark. Returns the
    students' marks as recorded."""
    SA, CE = DB.StudentAttendance, DB.CourseEnrollment
    now = DT.now()
    enrolled_later = {eid for (eid,) in CE.select(CE.id).where(
        CE.id.in_(enrollment_ids) & (DB.ORM.fn.DATE(CE.ins_ts) > upload.attend_dt)).tuples()}
    for eid in sorted(enrollment_ids):
        present = eid in found
        if not present and eid in enrolled_later:
            continue
        query = SA.insert(enrollment=eid, attend_dt=upload.attend_dt,
                          class_type=upload.class_type, attend="P" if present else "A",
                          txn_login_id=upload.txn_login_id, ins_ts=now, upd_ts=now)
        if present:
            query = query.on_conflict(
                conflict_target=[SA.enrollment, SA.attend_dt, SA.class_type],
                update={SA.attend: "P", SA.upd_ts: now, SA.txn_no: SA.txn_no + 1,
                        SA.txn_login_id: upload.txn_login_id},
                where=(SA.attend != "P"))
        else:
            query = query.on_conflict_ignore()
        query.execute()
    return dict(SA.select(SA.enrollment, SA.attend).where(
        SA.enrollment.in_(enrollment_ids) & (SA.attend_dt == upload.attend_dt) &
        (SA.class_type == upload.class_type)).tuples())


def get_face_enc_and_user_info(offering):
    """The registered face encodings of the offering's enrolled students, the
    info of each of those students, and the students who have no registered
    face. Students who dropped, withdrew or were not approved are left out."""
    face_encs = []
    user_info = []
    no_photo = []
    for ce in offering.enrollments.where(DB.CourseEnrollment.enrol_status == "ENRO"):
        info = {"enrollment_id": ce.id,
                "user_id": ce.student.id,
                "login_id": ce.student.login_id,
                "roll_no": ce.student.person.org_id,
                "name": ce.student.get_full_name()}
        kf = ce.student.known_faces
        if kf:
            face_encs.append(apiVC.json_to_np(kf[0].face_enc))
            user_info.append(info)
        else:
            logging.warning(f"No face encoding found for {ce.student.login_id}")
            no_photo.append(info)
    if not face_encs:
        raise C.AcadStackException("None of the enrolled students have their "
                            "photos in the database!")
    return face_encs, user_info, no_photo


async def resume_attendance_uploads():
    """Queues the uploads that were accepted but not finished when the server
    stopped. The server runs as one process, so an upload still PROCESSING at
    startup was interrupted. Async, as background tasks can be added only
    from the event loop."""
    U = DB.AttendanceUpload
    with DB.db.connection_context():
        U.update(status="PENDING").where(U.status == "PROCESSING").execute()
        pending = [u.id for u in U.select(U.id).where(U.status == "PENDING")]
    for upload_id in pending:
        _queue_upload(upload_id)
    if pending:
        logging.info(f"Resumed {len(pending)} attendance uploads.")


def _check_can_mark(co_id):
    if not P.current_actor().allowed("attendance.mark",
                                     own=lambda: VAL.validate_course_instructor(co_id)):
        raise C.AcadStackException("Insufficient privileges. Only the course "
                                   "coordinator can upload attendance.")


@P.require("attendance.mark")
async def mark_attendance():
    try:
        request.body_timeout = UPLOAD_BODY_TIMEOUT
        form = await request.form
        files = await request.files
        co = int(form.get('course_offering') or 0)
        class_type = form.get('class_type')
        photos = files.getlist("group_photos")
        if not co:
            return apiVC.error_json("Please select the course.")
        if not photos:
            return apiVC.error_json("Please select at least one photo.")
        if class_type not in _class_types():
            return apiVC.error_json("Please select the type of class.")
        _check_can_mark(co)

        # Raises exception when change not allowed
        VAL.validate_coff_status(co)
        attend_dt = _class_date(form.get('attend_dt'), co,
                                _uploader_today(form.get('tz_offset')))
        saved = []
        for ph in photos:
            f_nm = "ATTEND_{0}.jpg".format(uuid.uuid4())
            await ph.save(os.path.join(apiVC.get_upload_folder("photos"), f_nm))
            saved.append((f_nm, os.path.basename(ph.filename or f_nm)[:200]))

        with DB.db.atomic():
            upload = DB.AttendanceUpload(offering=co, attend_dt=attend_dt,
                                         class_type=class_type, status="PENDING")
            apiVC.save_entity(upload)
            for f_nm, original_name in saved:
                apiVC.save_entity(DB.AttendancePhoto(upload=upload, file_name=f_nm,
                                                     original_name=original_name))

        _queue_upload(upload.id)
        return apiVC.ok_json({"upload_id": upload.id,
                              "message": f"Saved {len(photos)} photos for processing."})
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when saving attendance photos."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("attendance.mark")
async def get_attendance_uploads(co_id):
    try:
        _check_can_mark(co_id)
        U = DB.AttendanceUpload
        uploads = U.select().where(U.offering == co_id).order_by(-U.id).limit(RECENT_UPLOADS)
        data = [{"id": u.id, "attend_dt": u.attend_dt.isoformat(), "class_type": u.class_type,
                 "uploaded_by": u.txn_login_id,
                 "uploaded_at": u.ins_ts.strftime("%Y-%m-%d %H:%M"),
                 "status": u.status, "error": u.error,
                 "result": json.loads(u.result) if u.result else None,
                 "photos": [p.original_name for p in
                            u.photos.order_by(DB.AttendancePhoto.id)]}
                for u in uploads]
        return apiVC.ok_json(data)
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when fetching the attendance uploads."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("attendance.mark")
async def retry_attendance_upload(upload_id):
    try:
        upload = DB.AttendanceUpload.get_or_none(DB.AttendanceUpload.id == upload_id)
        if not upload:
            return apiVC.error_json("Upload not found.")
        _check_can_mark(upload.offering_id)
        VAL.validate_coff_status(upload.offering_id)
        if not _set_upload_status(upload_id, "ERROR", "PENDING", error=None):
            return apiVC.error_json("Only a failed upload can be retried.")
        _queue_upload(upload_id)
        return apiVC.ok_json("Submitted the photos for processing again.")
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when retrying the attendance upload."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("offerings.view")
async def attendance_find():
    try:
        fd = await request.get_json(force=True)
        code, ltp, title = fd.get("code"), fd.get("ltp"), fd.get("title")
        pg_no = int(fd.get('pg_no', 1))
        query = DB.CourseOffering.select().join(DB.Course)
        if ltp:
            query = query.where(DB.CourseOffering.course.ltp == ltp)

        if code:
            query = query.where(DB.CourseOffering.course.code.contains(code))

        if title:
            query = query.where(DB.CourseOffering.course.title.contains(title))

        courses = query.order_by(-DB.Course.id).paginate(pg_no, ST.get("page_size"))
        serialized = [apiVC.model_to_dict(r, exclude=[DB.CourseOffering.course.author]) 
                      for r in courses]

        has_next = len(courses) >= ST.get("page_size")
        res = {"courses": serialized, "pg_no": pg_no, "pg_size": ST.get("page_size"),
               "has_next": has_next}
        return apiVC.ok_json(res)

    except Exception as ex:
        msg = "Error when finding courses."
        logging.exception(msg)
        return apiVC.error_json(msg)


def __get_attendance_photos(co, attend_dt, class_type):
    """The shots of the class's processed uploads; failed ones are not
    evidence of attendance."""
    U = DB.AttendanceUpload
    res = DB.AttendancePhoto.select().join(U).where(
            (U.offering == co) & (U.attend_dt == attend_dt) &
            (U.class_type == class_type) & (U.status == "DONE") &
            (DB.AttendancePhoto.is_deleted != True)).order_by(DB.AttendancePhoto.id)
    return [p.file_name for p in res]


@P.require("students.academics")
async def get_student_attendance_details(my_id):
    try:
        ce = DB.CourseEnrollment.select().where(DB.CourseEnrollment.id == my_id)
        if ce:
            roll_no = ce[0].student.person.org_id
            VAL.check_own_or_any("students.academics", "org_id", roll_no, 
                                      "Student attempted to view other's attendance records.")
            attendance = list(ce[0].attendance)  # A list of DB.StudentAttendance objects
            course_title = ce[0].course_offering.course.title
            acad_session = ce[0].course_offering.acad_session
            
            data = [{"lectureDate": attd.attend_dt,
                     "classType": attd.class_type,
                     "attendance": attd.attend,
                     "photos": __get_attendance_photos(
                                ce[0].course_offering, attd.attend_dt, attd.class_type),
                     "remarks": attd.remarks}
                    for attd in attendance]

            final_res = {"user_id": ce[0].student.id, 
                        "rollNo": roll_no, "course": course_title,
                        "session": acad_session, "records": data}

            return apiVC.ok_json(final_res)
        else:
            return apiVC.error_json(f"Attendance record not found for ID {my_id}")
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when fetching attendance details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("attendance.view")
async def get_daywise_attendance(co_id):
    try:
        if not P.current_actor().allowed("attendance.view", own=lambda:
                VAL.validate_course_instructor(co_id, coordinator_only=False)):
            return apiVC.error_json("You cannot access this attendance data!")
        sql = C.sql_by_id("daywise_attendance")
        cursor = DB.db.execute_sql(sql, [co_id])
        rs = apiVC.result_set_from_cursor(cursor)
        if not rs:
            return apiVC.error_json("No attendance records found for the course.")
        else:
            return apiVC.ok_json(rs)
    except Exception as ex:
        msg = "Error occurred when fetching daywise attendance for course."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("attendance.view")
async def get_course_attd_on_date(co_id, att_dt, class_type):
    try:
        if not P.current_actor().allowed("attendance.view", own=lambda:
                VAL.validate_course_instructor(co_id, coordinator_only=False)):
            return apiVC.error_json("You cannot access this attendance data!")
        aq = DB.StudentAttendance.select().join(DB.CourseEnrollment)
        aq = aq.join(DB.User).join(DB.Person)
        aq = aq.where(DB.StudentAttendance.attend_dt == att_dt)
        aq = aq.where(DB.StudentAttendance.class_type == class_type)
        aq = aq.where(DB.CourseEnrollment.course_offering == co_id)
        if aq.exists():
            data = [{"attend": x.attend, \
                    "ce_id": x.enrollment.id,
                    "name": x.enrollment.student.get_full_name(), \
                    "roll_no": x.enrollment.student.person.org_id \
                    } for x in aq]
            return apiVC.ok_json(data)
        else:
            return apiVC.error_json("No attendance record found!")
    except Exception as ex:
        msg = "Error occurred when fetching attendance for given date."
        logging.exception(msg)
        return apiVC.error_json(msg)
