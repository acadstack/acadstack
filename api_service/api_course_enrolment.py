import csv
from io import BytesIO, StringIO
import logging
from quart import Blueprint, request
from quart import current_app as APP
from quart.helpers import send_file
from peewee import IntegrityError
from common import AcadStackException, sql_by_id
from playhouse.shortcuts import model_to_dict
import api_common as apiVC
import settings as ST
import validation_checks as VAL
import models as DB
import common as C
import policy as P
import transcript as TR
from api_feedback import pending_feedback
import workflows as WF


def __get_ce_ownership(eids, actor):
    """For each enrolment ID: (the actor is its course coordinator, the actor
    is its student's batch advisor)."""
    sql1 = sql_by_id("frag_pending_enrollments")
    sql2 = sql_by_id("frag_ba_and_instructor")
    sql = "{0} {1}".format(sql1, sql2)
    param = tuple(eids)
    cursor = DB.db.execute_sql(sql, [P.roles_with("roster.student")] + [param])

    ba_instr = apiVC.result_set_from_cursor(cursor)
    data = {}
    for obj in ba_instr:
        is_instr = obj["instructor_id"] == actor.id
        is_advisor = obj["batch_adv_id"] == actor.id
        data[obj["id"]] = (is_instr, is_advisor)
    return data


def record_grade_change(ce, old_grade, actor, reason=None):
    """Logs the change of the enrolment's grade to ``ce.grade`` and deletes
    the saved credits data it makes stale. Call it in the transaction that
    saves the grade. Once the session is closed, a change needs a reason."""
    if VAL.is_session_closed(ce.course_offering.acad_session) and not reason:
        raise AcadStackException("The session is closed. Please give a reason "
                                 "for changing the grade.")
    apiVC.save_entity(DB.GradeChange(enrolment=ce, old_grade=old_grade,
                                     new_grade=ce.grade, changed_by=actor.login_id,
                                     reason=reason))
    apiVC.clear_credits_data(ce)


def check_enrolment_grade(coe):
    """Raises AcadStackException unless the enrolment's grade is one that the
    grading scheme of its student allows for its enrolment type."""
    if coe.grade == C.NO_GRADE:
        return
    acs = coe.course_offering.acad_session
    level = apiVC.degree_level(coe.student.person.degree) or "PG"
    allowed = apiVC.allowed_grades(apiVC.grading_rules(level, [acs])[acs], coe.enrol_type)
    if coe.grade not in allowed:
        kind = "an audit" if coe.enrol_type == "A" else f"a {level} student's"
        raise AcadStackException(f"Grade {coe.grade} is not allowed for {kind} "
                                 f"enrolment. Allowed grades are: {allowed}")


def __get_existing_enrolment(co_id, student_id):
    qry = DB.CourseEnrollment.select().where(
        (DB.CourseEnrollment.course_offering == co_id) &
        (DB.CourseEnrollment.student == student_id) &
        (DB.CourseEnrollment.enrol_status != 'ENRO')
    )
    return qry[0] if qry.exists() else None


def __check_student_fees_status():
    # Applies to users who may enrol only themselves (students).
    if not P.current_actor().has("enrolments.enrol:any"):
        qry = DB.FeesTransaction.select() \
            .where(
            (DB.FeesTransaction.student == apiVC.logged_in_user().id) &
            # Trimester sessions count too, not just semesters.
            (DB.FeesTransaction.acad_session.in_(apiVC.current_acad_session_list(sem_only=False))) &
            (DB.FeesTransaction.is_deleted != True) &
            (DB.FeesTransaction.fees_txn_amt > 0)
        )
        if not qry.exists():
            raise AcadStackException(
                "Semester registration fees payment details/proof are "
                "required before submitting enrolment requests! Kindly "
                "submit the necessary details first.")


def slot_conflicts(new_timings, existing_timings):
    """The existing slot timings that overlap any of the new ones: same week
    day and time ranges that intersect (touching ranges don't)."""
    return [x for x in existing_timings
            if any(n.week_day == x.week_day and
                   n.start_time < x.end_time and x.start_time < n.end_time
                   for n in new_timings)]


def __get_slot_conflicts(co_id, student_id):
    stu = DB.User.get_or_none(int(student_id))
    if not stu:
        raise AcadStackException("User record not found for student.")
    co = DB.CourseOffering.get_or_none(int(co_id))
    if not co:
        return []

    # Only the student's other offerings in the same session can clash.
    slots = []
    for ce in stu.enrollments.join(DB.CourseOffering).where(
            DB.CourseEnrollment.enrol_status.in_(["IPEN", "APEN", "ENRO"]) &
            (DB.CourseOffering.acad_session == co.acad_session) &
            (DB.CourseOffering.id != co.id)):
        if ce.course_offering.slot:
            slots.append(ce.course_offering.slot)

    cst_list = list(DB.CourseSlotTiming.select().where(
        (DB.CourseSlotTiming.slot.in_(slots))
        & (DB.CourseSlotTiming.is_deleted != True)))

    course_slots = apiVC.static_data_item("CourseSlots")
    new_timings = list(DB.CourseSlotTiming.select().where(
        (DB.CourseSlotTiming.slot == co.slot)
        & (DB.CourseSlotTiming.is_deleted != True)))
    if not new_timings:
        slot_nm = apiVC.label_for_static_data_item(co.slot, course_slots)
        raise AcadStackException(
            f"Slot timing not setup for slot: '{slot_nm}'. "
            "Please contact the administrator.")
    conflicts = []
    for x in slot_conflicts(new_timings, cst_list):
        slot = apiVC.label_for_static_data_item(x.slot, course_slots)
        msg = (f"{slot} : {C.WEEK_DAY_NAMES[x.week_day]} "
                f"{x.start_time}-{x.end_time}")
        conflicts.append(msg)

    return conflicts


def __calculate_attendance(obj, se):
    present_count = 0
    total = 0
    att = se.attendance
    for row in att:
        if row.attend == 'P':
            present_count = present_count + 1
        total = total + 1
    if total == 0:
        obj["attendance"] = 0
    else:
        percent = float(present_count) / float(total)
        percent = '%.2f' % round(percent * 100, 2)
        obj["attendance"] = percent


def __fetch_student_enrollments_data(enrols, include_attendance, hide_undeclared):
    """hide_undeclared: show NA for the grades of sessions whose results are not
    declared yet."""

    # Dict's key is acad_session and value will be an object containing 
    # information about courses, CGPA, SGPA, earned credits etc.
    enrol_data = {}
    
    for se in enrols:
        # Ignore canceled and declined course offerings
        if se.course_offering.status in ["C", "D"]:
            continue

        my_course = {"id": se.id, "co_id": se.course_offering.id,
               "code": se.course_offering.course.code,
               "title": se.course_offering.course.title,
               "ltp": se.course_offering.course.ltp,
               "acad_session": se.course_offering.acad_session,
               "status": se.course_offering.status.strip().upper(),
               "enrol_type": se.enrol_type.strip().upper(),
               "enrol_status": se.enrol_status.strip().upper(),
               "grade": se.grade.strip().upper(),
               "credits": se.credits,
               "remarks": se.remarks}
        
        # Fetch the student's user/profile info
        stud = DB.User.select(DB.User, DB.Person).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER)\
            .where(DB.User.id == se.student_id)
        if not stud:
            raise AcadStackException("User not found for student. UserId="
                                f"{se.student_id}")

        # The course type the offering counts as for the student
        cat = apiVC.course_category_for(se.course_offering.id, stud[0].person)
        if cat:
            my_course["cc_category"] = cat
        else:
            logging.warning("Course categorization not found. CO id="
                            f"{se.course_offering.id}")

        if include_attendance:
            __calculate_attendance(my_course, se)

        acad_sess_key = my_course["acad_session"]
        if acad_sess_key not in enrol_data:
            enrol_data[acad_sess_key] = {"courses": [],
                                         "declared": VAL.is_result_declared(acad_sess_key)}
        sess = enrol_data[acad_sess_key]

        # Release the grade only after result declaration date
        if hide_undeclared and not sess["declared"]:
            my_course["grade"] = "NA"

        sess["courses"].append(my_course)
    
    # Sort by academic session. Needed for cgpa calculations
    acad_sess_list = TR.sort_sessions(enrol_data.keys(), apiVC.session_start_dates(enrol_data.keys()))
    
    # We return the enrolment data per academic session, sorted in reverse
    # chronological order of academic sessions (2025-II, 2025-I, 2024-II ...).
    enrol_data_sorted = dict()
    for key in acad_sess_list:
        enrol_data_sorted[key] = enrol_data[key]

    logging.debug(f"Sorted acad sessions: {acad_sess_list}")
    return acad_sess_list, enrol_data_sorted


def __get_student_courses_perf(stu, include_attendance, hide_undeclared=True):
    level = apiVC.degree_level(stu.person.degree)
    held = result_holds(stu)
    fb_pending = feedback_pending_sessions(stu)
    # 'CC' -> Credit for concentration
    perf_conc = get_student_courses_perf_filtered(stu, include_attendance, "CC", level,
                                                  hide_undeclared, held, fb_pending)

    # 'CM' -> Credit for minor
    perf_minor = get_student_courses_perf_filtered(stu, include_attendance, "CM", level,
                                                   hide_undeclared, held, fb_pending)

    # 'C' -> Credit
    perf_regu = get_student_courses_perf_filtered(stu, include_attendance, "C", level,
                                                  hide_undeclared, held, fb_pending)

    user = model_to_dict(stu, exclude=[DB.User.password_hashed])
    # The screen shows each session's figures; the grade card and transcript
    # use the record behind them.
    for perf in (perf_conc, perf_minor, perf_regu):
        del perf["record"]
    user["enrollments"] = {"CC": perf_conc, "CM": perf_minor, "C": perf_regu}

    return user


def pending_for_instructor(user_id):
    """The requests that wait for the approval of the instructor as course
    coordinator, as a query."""
    return DB.CourseEnrollment.select(). \
        join(DB.CourseOffering).join(DB.CourseInstructor). \
        where(
        (DB.CourseInstructor.instructor_id == user_id) &
        (DB.CourseInstructor.is_coordinator == True) &
        (DB.CourseOffering.status << ["E", "R"]) &
        (DB.CourseEnrollment.enrol_status == 'IPEN')
    )


def pending_for_batch_advisor(user_id):
    """The requests that wait for the approval of an instructor who is a
    batch advisor."""
    qry1 = sql_by_id("frag_pending_enrollments")
    qry2 = sql_by_id("frag_ba_pending_enrollments")
    qry = f"{qry1} {qry2}"
    cursor = DB.db.execute_sql(qry, [P.roles_with("roster.student")] + [user_id])
    # Add the data rows
    results = apiVC.result_set_from_cursor(cursor)
    return results


def pending_for_hod(actor):
    """The requests that wait for the advisor's approval by the actor, a head
    of department."""
    qry = sql_by_id("pending_enrolments_advisor")
    if actor.has("enrolments.pending_advisor:dept"):
        qry = sql_by_id("pending_enrolments_hod")

    cursor = DB.db.execute_sql(qry, [actor.id])
    return apiVC.result_set_from_cursor(cursor)

# =================== Public methods ==================

def init_routes(bp:Blueprint):
    bp.add_url_rule('/coe_view/<int:my_id>', view_func=course_enrollment_view, methods=['GET'])
    bp.add_url_rule('/coe_save', view_func=course_enrollment_save, methods=['POST'])
    bp.add_url_rule('/enroll_in_courses', view_func=enroll_in_courses, methods=['POST'])
    bp.add_url_rule('/change_enroll_status', view_func=change_enroll_status, methods=['POST'])
    bp.add_url_rule('/co_bulkenrol/<path:entry_no_pattern>/<int:co_id>', 
                        view_func=bulk_enrol_in_course, methods=['GET'])
    bp.add_url_rule('/get_course_enrollments/<int:my_id>', view_func=get_course_enrollments, methods=['GET'])
    bp.add_url_rule('/get_student_academics/<int:my_id>', view_func=get_student_academics, methods=['GET'])
    bp.add_url_rule('/get_passed_courses/<int:user_id>', view_func=get_passed_courses, methods=['GET'])
    bp.add_url_rule('/result_hold', view_func=result_hold, methods=['POST'])
    bp.add_url_rule('/drop_withdraw_course/<int:my_id>/<string:status>',
                       view_func=drop_withdraw_course, methods=['POST'])
    bp.add_url_rule('/download_course_enrollments/<int:co_id>', 
                        view_func=download_course_enrollments,
                       methods=['GET'])
    bp.add_url_rule('/download_enrollments_for_grades/<int:co_id>', 
                        view_func=download_enrollments_for_grades, methods=['GET'])
    bp.add_url_rule('/get_instructor_courses_enrol', view_func=get_instructor_courses_enrol, methods=['GET'])
    bp.add_url_rule('/get_advisor_courses_enrol', view_func=get_advisor_courses_enrol, methods=['GET'])
    bp.add_url_rule('/download_course_enrolments/<string:dept_name>/<string:entry_year>/<string:acad_session>',
                       view_func=download_course_enrolments, methods=['GET'])


def result_holds(stu):
    """The sessions whose results are withheld for the student: {session: reason}."""
    return {h.acad_session: h.reason for h in DB.ResultHold.select()
            .where(DB.ResultHold.student == stu.id)}


def feedback_pending_sessions(stu):
    """The sessions whose results stay hidden from the student until they
    submit their end-semester feedback: with the results_need_feedback setting
    on, the sessions with end-semester feedback dates in which the student
    owes such feedback. A session without those dates never collected
    feedback, so it needs none."""
    if not ST.get("results_need_feedback"):
        return set()
    with_feedback = [r.acad_session for r in DB.AcademicCalendar
                     .select(DB.AcademicCalendar.acad_session)
                     .where(DB.AcademicCalendar.event_code == "FEEDBACK_S")]
    if not with_feedback:
        return set()
    return {r["acad_session"] for r in
            pending_feedback(with_feedback, "END_SEM_FB", student_id=stu.id)}


def get_student_courses_perf_filtered(stu, include_attendance,
                                        filter_by_enrol_type=None, level=None,
                                        hide_undeclared=True, held=None,
                                        fb_pending=None, declared_only=False):
    """level: the student's degree_level, when the caller already has it.
    hide_undeclared: show NA for the grades of a session whose results are not
    declared yet, are withheld for the student, or wait for the student's
    feedback, and leave them out of every figure; else give the reason of a
    withheld result. declared_only: with hide_undeclared off, still show NA
    for the grades of sessions not declared yet; withheld results and those
    waiting for feedback count. held and fb_pending: the student's
    result_holds and feedback_pending_sessions, when the caller already has
    them."""
    if filter_by_enrol_type == "C": # 'C' -> Credit, 'A' -> Audit, etc.
        enrols = stu.enrollments.where(DB.CourseEnrollment.enrol_type 
                                       << (filter_by_enrol_type, 'A'))
    elif filter_by_enrol_type:
        enrols = stu.enrollments.where(DB.CourseEnrollment.enrol_type 
                                       == filter_by_enrol_type)
    else:
        enrols = stu.enrollments
    
    acad_sessions, enrol_data = __fetch_student_enrollments_data(
        enrols, include_attendance, hide_undeclared or declared_only)
    # acad_sessions is already in properly sorted chronology
    held = result_holds(stu) if held is None else held
    fb_pending = feedback_pending_sessions(stu) if fb_pending is None else fb_pending
    # The student sees no figure that counts a result withheld from them or
    # waiting for their feedback: its grades are left out of the record.
    hidden = {ad for ad in acad_sessions if ad in held or ad in fb_pending} \
        if hide_undeclared else set()
    for ad in hidden:
        for c in enrol_data[ad]["courses"]:
            c["grade"] = "NA"
    schemes = apiVC.grading_schemes_of(level or apiVC.degree_level(stu.person.degree),
                                       acad_sessions)
    kinds = {r.code: r.kind for r in DB.AcademicSession.select(
        DB.AcademicSession.code, DB.AcademicSession.kind).where(
        DB.AcademicSession.code << acad_sessions)}
    record = TR.student_record(acad_sessions,
                               {ad: enrol_data[ad]["courses"] for ad in acad_sessions},
                               kinds, schemes)
    figures = {sem["semester"]: sem for sem in record["semesters"]}
    attempts = {a["id"]: a for a in record["attempts"]}

    for ad in acad_sessions:
        sess = enrol_data[ad]
        # Additional sessions (summer terms, re-exams, ...) have no grade card
        # and no figures of their own: they count in the semester before them.
        sess["is_additional"] = kinds.get(ad, "REG") != "REG"
        semester = record["semester_of"].get(ad)
        sem = figures.get(semester)
        if semester and not sem:
            sem = _not_graded_yet(sess["courses"], semester, figures)
        sess.update({k: sem[k] if sem else None for k in SEMESTER_FIGURES})
        for c in sess["courses"]:
            if c["id"] in attempts:
                c["gpa_note"] = _gpa_note(attempts[c["id"]], semester)
        sess["withheld"] = ad in held
        sess["feedback_pending"] = ad in fb_pending
        if sess["withheld"] and not hide_undeclared:
            sess["hold_reason"] = held[ad]
        if ad in hidden:
            sess.update({k: "NA" for k in SEMESTER_FIGURES})
    # Nor a semester whose own result is hidden, which a later extra session's
    # results may still give figures.
    hidden_semesters = {record["semester_of"].get(ad) for ad in hidden}
    record = {**record, "semesters": [sem for sem in record["semesters"]
                                      if sem["semester"] not in hidden_semesters]}

    return {"enrollments": enrol_data, "acad_sessions": acad_sessions, "record": record}


# The figures of a semester (transcript.student_record) shown with its session
SEMESTER_FIGURES = ("sgpa", "cgpa", "creg", "ec", "cum_creg", "cec", "backlogs")


def _not_graded_yet(courses, semester, figures):
    """The figures of a semester with no graded attempt yet, such as the
    running one: the credits of its confirmed credit enrolments, nothing
    earned, and the cumulative figures of the semesters before it. figures:
    {semester: figures} of the semesters with graded attempts."""
    before = [figures[n] for n in sorted(figures) if n < semester]
    so_far = before[-1] if before else {"cum_creg": 0, "cec": 0, "cgpa": None, "backlogs": []}
    creg = sum(TR.course_credits(c) for c in courses
               if c["enrol_status"] == "ENRO" and c["enrol_type"] in TR.CREDIT_ENROL_TYPES)
    return {"sgpa": None, "creg": round(creg, 2), "ec": 0,
            **{k: so_far[k] for k in ("cum_creg", "cec", "cgpa", "backlogs")}}


def _gpa_note(attempt, semester):
    """Where a graded (PASS or FAIL) attempt of a session that is the semester
    (None for an extra session) counts, when that is not the semester's SGPA;
    else None."""
    if attempt["category"] not in TR.GRADED_CATEGORIES:
        return None
    if attempt["replaced"]:
        return "Replaced by a later pass"
    if attempt["sgpa_semester"] is None:
        return "Not in any SGPA; counts in the CGPA"
    if attempt["sgpa_semester"] != semester:
        return f"In the SGPA of semester {TR.roman(attempt['sgpa_semester'])}"
    return None


@P.require("enrolments.change")
async def drop_withdraw_course(my_id, status):
    try:
        if status not in ("DROP", "WDRAW"):
            return apiVC.error_json("A course can only be dropped or withdrawn here.")

        # Raises AcadStackException
        actor = P.current_actor()
        ce = DB.CourseEnrollment.get_by_id(my_id)
        VAL.validate_enrolment_change(ce, status, actor)
        if not VAL.is_enrollment_owner_valid(ce):
            return apiVC.error_json("You are not allowed to change this enrolment.")

        done = "dropped" if status == "DROP" else "withdrawn"
        if actor.has("enrolments.edit:any"):
            status = "ASREJ"
            done = "removed"

        old_status, ce.enrol_status = ce.enrol_status, status
        ce.note_change(old_status, ce.enrol_type, by_student=actor.id == ce.student_id)
        with DB.db.atomic():
            apiVC.save_entity(ce)
            apiVC.clear_credits_data(ce, enrolment_changed=True)
        return apiVC.ok_json(f"Course {ce.course_offering.course.code} {done}.")
    except AcadStackException as ex:
        msg = "Error when dropping/withdrawing the course"
        logging.exception(msg)
        return apiVC.error_json(str(ex))
    except Exception as ex:
        msg = "Error when dropping/withdrawing the course"
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("enrolments.pending_instructor")
async def get_instructor_courses_enrol():
    try:
        user_id = apiVC.logged_in_user().id
        res = pending_for_instructor(user_id)
        result_adv = pending_for_batch_advisor(user_id)
        result_ins = []
        if res:
            for coe in res:
                obj = {}
                obj["id"] = coe.id
                obj["user_id"] = coe.student.id
                obj["student"] = coe.student.get_full_name()
                obj["org_id"] = coe.student.person.org_id
                obj["enrol_type"] = coe.enrol_type
                obj["enrol_status"] = coe.enrol_status
                obj["acad_session"] = coe.course_offering.acad_session
                obj["year"] = coe.student.person.year_of_entry
                obj["dep"] = coe.student.person.dept_name
                obj["degree"] = coe.student.person.degree
                obj["course"] = coe.course_offering.course.code + ' ' + coe.course_offering.course.title
                obj["for_instructor"] = True
                __calculate_attendance(obj, coe)
                result_ins.append(obj)

        return apiVC.ok_json({"instructor_enrol": result_ins,
                        "advisor_enrol": result_adv})
    except Exception as ex:
        msg = "Error when fetching DB.CourseEnrollment details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("enrolments.pending_advisor")
async def get_advisor_courses_enrol():
    try:
        return apiVC.ok_json(pending_for_hod(P.current_actor()))

    except Exception as ex:
        msg = "Error when fetching DB.CourseEnrollment details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("students.academics")
async def get_passed_courses(user_id):
    try:
        VAL.check_own_or_any("students.academics", "user_id", user_id, 
            "Student attempted to access passed courses data for someone else.")

        stu = DB.User.get_by_id(user_id)
        if stu:
            res = []
            enrols = list(stu.enrollments)
            rules = apiVC.grading_rules(apiVC.degree_level(stu.person.degree),
                                        {se.course_offering.acad_session for se in enrols})
            for se in enrols:
                # Passed: a confirmed credit enrolment whose grade earns credit.
                # An audit pass (NP) or a grade that earns no credit, such as
                # NP for PG or S for PhD, leaves the course open to take again.
                if se.enrol_status != "ENRO" or se.enrol_type not in TR.CREDIT_ENROL_TYPES:
                    continue
                rule = rules[se.course_offering.acad_session].get(se.grade.strip().upper(), {})
                if TR.earns_credit(rule):
                    res.append(se.course_offering.course.code)

            records = {}
            records["codes"] = res
            return apiVC.ok_json(records)
        else:
            return apiVC.error_json(f"Student not found for ID {user_id}")
    except AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when fetching student academic details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("results.withhold")
async def result_hold():
    """Withholds (hold is true) or releases a student's result of a session."""
    try:
        fd = await request.get_json(force=True)
        user_id = fd.get("user_id")
        stu = DB.User.get_or_none(DB.User.id == user_id) if type(user_id) is int else None
        if not (stu and "roster.student" in P.perms_of(stu.role)):
            return apiVC.error_json("Please select a student.")
        acad_session = fd.get("acad_session")
        if not (acad_session and apiVC.academic_session_valid(acad_session)):
            return apiVC.error_json("Please supply a valid academic session!")

        hold = DB.ResultHold.get_or_none((DB.ResultHold.student == stu.id) &
                                         (DB.ResultHold.acad_session == acad_session))
        who = f"{stu.person.org_id} for {acad_session}"
        if fd.get("hold"):
            reason = (fd.get("reason") or "").strip() or None
            if not hold:
                apiVC.save_entity(DB.ResultHold(student=stu, acad_session=acad_session,
                                                reason=reason))
            elif hold.reason != reason:
                hold.reason = reason
                apiVC.update_entity(DB.ResultHold, hold)
            return apiVC.ok_json(f"Withheld the result of {who}.")
        if hold:
            hold.delete_instance()
        return apiVC.ok_json(f"Released the result of {who}.")
    except Exception:
        msg = "Error when withholding or releasing the result."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("enrolments.bulk_enrol")
async def bulk_enrol_in_course(entry_no_pattern, co_id):
    try:
        if not entry_no_pattern.strip():
            return apiVC.error_json("Entry number pattern is required!")

        query = DB.User.select(DB.User.id, DB.Person.org_id, 
                               DB.User.role).join(DB.Person)
        query = query.where(DB.User.role.in_(P.roles_with("roster.student")) & (DB.User.is_deleted != True) &
                            (DB.Person.current_status == 'REG') &
                            DB.Person.org_id.startswith(entry_no_pattern))
        matched = query.count()
        # A student with any record in the offering (even a dropped one) is
        # left as is; enrolling them again would break the unique index.
        query = query.where(DB.User.id.not_in(
            DB.CourseEnrollment.select(DB.CourseEnrollment.student)
            .where(DB.CourseEnrollment.course_offering == co_id)))

        co = DB.CourseOffering.get_by_id(co_id)
        num = 0
        with DB.db.atomic() as txn:
            for stu in query:
                coe = DB.CourseEnrollment()
                coe.course_offering = co
                coe.student = stu.id
                coe.enrol_type = "C"
                coe.enrol_status = "ENRO"
                coe.note_change(None, None, by_student=False)
                apiVC.save_entity(coe)
                apiVC.clear_credits_data(coe, enrolment_changed=True)
                num += 1
            txn.commit()

        msg = f"Enrolled {num} students in {co.course.title} course."
        if matched > num:
            msg += (f" {matched - num} already had an enrolment in it "
                    "and were skipped.")
        return apiVC.ok_json(msg)

    except AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when bulk enrolling students."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("enrolments.download")
async def download_course_enrollments(co_id, is_grades=False):
    try:
        sql_id = "enrolled_students"
        co = DB.CourseOffering.get_by_id(co_id)
        if is_grades:
            if P.current_actor().allowed("grades.upload", own=lambda:
                    VAL.validate_course_instructor(co_id, coordinator_only=False)):
                sql_id = "get_course_grades"
            else:
                sql_id = "enrolled_students_for_grades"

        # Columns for the scores of the requested evaluation components, with
        # the stored scores in the downloaded grades
        comps = []
        scores = {}
        if is_grades:
            codes = [c.strip().upper() for c in request.args.get("components", "").split(",")
                     if c.strip()]
            comps = [ec for ec in co.eval_components.order_by(DB.EvalComponent.id)
                     if ec.code in codes]
            if comps and sql_id == "get_course_grades":
                rows = DB.EvalScore.select(DB.EvalScore, DB.CourseEnrollment, DB.User, DB.Person)\
                    .join(DB.CourseEnrollment).join(DB.User).join(DB.Person)\
                    .where(DB.EvalScore.component.in_(comps))
                scores = {(es.enrolment.student.person.org_id.upper(), es.component_id):
                          f"{float(es.score):g}" for es in rows}

        qry = sql_by_id(sql_id)
        cursor = DB.db.execute_sql(qry, [int(co_id)])
        colnames = [d[0].upper() if is_grades else d[0] for d in cursor.description]

        # Fields with commas are quoted and NULLs are written as empty cells
        out = StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(colnames + [ec.code for ec in comps])
        for row in cursor.fetchall():
            writer.writerow(list(row) + [scores.get((row[2], ec.id), "") for ec in comps])
        fp = BytesIO(out.getvalue().encode('utf-8'))
        return await send_file(fp, attachment_filename=f"{co.course.code}_students.csv",
                         as_attachment=True)

    except Exception as ex:
        msg = "Error when loading enrolment data as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("grades.upload")
async def download_enrollments_for_grades(co_id):
    return await download_course_enrollments(co_id, True)


@P.require("enrolments.download")
async def download_course_enrolments(dept_name, entry_year, acad_session):
    try:
        if dept_name == "-":
            dept_name = ""
        if entry_year == "-":
            entry_year = ""

        cursor = DB.db.execute_sql(sql_by_id("generate_course_enrolments"),
                                [str(entry_year), str(entry_year),
                                 str(dept_name), str(dept_name),
                                 str(acad_session)])
        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="generate_course_enrolments.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when loading enrolment data as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("students.academics")
async def get_student_academics(my_id):
    try:
        VAL.check_own_or_any("students.academics", "user_id", my_id, 
            "Student attempted to access other's academics details.")

        stu = DB.User.get_by_id(my_id)
        if stu:
            # Those who issue grade sheets see the grades before they are released
            user = __get_student_courses_perf(
                stu, True, not P.current_actor().can("grades.reports"))
            return apiVC.ok_json(user)
        else:
            return apiVC.error_json(f"Student not found for ID {my_id}")
    except AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when fetching student academic details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("students.academics")
async def get_course_enrollments(my_id):
    try:
        res = DB.CourseEnrollment.select().where(
            DB.CourseEnrollment.course_offering == my_id)
        actor = P.current_actor()
        if not actor.has("students.academics:any"):
            res = res.where(DB.CourseEnrollment.student == actor.id)
        # The grades are shown to the offering's instructors and to those who
        # may upload or report any course's grades. Not via
        # validate_course_instructor, which alerts on a mere view.
        show_grades = actor.can("grades.reports") or actor.allowed(
            "grades.upload", own=lambda: DB.CourseInstructor.select().where(
                (DB.CourseInstructor.offering == my_id) &
                (DB.CourseInstructor.instructor == actor.id)).exists())
        if res:
            result = []
            for coe in res:
                obj = {"id": coe.id, "user_id": coe.student.id,
                        "student": coe.student.get_full_name(),
                       "org_id": coe.student.person.org_id,
                       "enrol_type": coe.enrol_type,
                       "enrol_status": coe.enrol_status,
                       "acad_session": coe.course_offering.acad_session,
                       "year": coe.student.person.year_of_entry,
                       "dep": coe.student.person.dept_name,
                       "degree": coe.student.person.degree,
                       "course": (coe.course_offering.course.code + ' ' + 
                                  coe.course_offering.course.title)}
                if show_grades:
                    obj["grade"] = coe.grade
                __calculate_attendance(obj, coe)
                result.append(obj)

            return apiVC.ok_json(result)
        else:
            return apiVC.error_json("No enrolments found for course offering!")
    except Exception as ex:
        msg = "Error when fetching DB.CourseEnrollment details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("enrolments.enrol")
async def enroll_in_courses():
    try:
        fd = await request.get_json(force=True)
        std_id = int(fd["user_id"])
        VAL.check_own_or_any("enrolments.enrol", "user_id", std_id, 
            "Student attempted to enrol someone else in a course.")
        apiVC.check_enrol_type_offered(fd.get("enrol_type"))
        if ST.get("fees_check_enabled"):
            __check_student_fees_status()
        NOT_REQUESTED = []
        ALLOWED_COURSES = []
        logging.debug("Enrolling student in courses: {}".format(fd))
        if fd["co_ids"]:
            with DB.db.atomic() as txn:
                for co_id in fd["co_ids"]:
                    co = DB.CourseOffering.get_by_id(co_id)
                    if fd["enrol_type"] == 'A':
                        if not VAL.is_course_withdraw_open(co.acad_session):
                            raise AcadStackException("Course enrolment/Audit not open for "
                                + str(co.acad_session))
                    else:
                        if not VAL.is_course_add_drop_open(co.acad_session):
                            raise AcadStackException("Course enrolment/add not open for "
                                + str(co.acad_session))
                    VAL.check_enrollment_allowed(co)
                    ccode, msg = VAL.validate_course_categorization(co, std_id)
                    if msg:
                        NOT_REQUESTED.append(msg)
                    if ccode:
                        ALLOWED_COURSES.append(co.course.code)
                    conflicts = __get_slot_conflicts(co_id, std_id)
                    if len(conflicts) > 0:
                        # Leaving atomic() by return commits, so undo the
                        # courses already saved in this request.
                        txn.rollback()
                        return apiVC.error_json(
                            f"Course {co.course.code} clashes with a course you have already "
                            f"requested or are enrolled in ({'; '.join(conflicts)}). "
                            "None of the selected courses were requested. "
                            "Deselect one of the clashing courses and try again.")

                    coe = DB.CourseEnrollment()
                    existing_ce = __get_existing_enrolment(co_id, std_id)
                    old_status = old_type = None
                    if existing_ce:
                        coe = existing_ce
                        old_status, old_type = coe.enrol_status, coe.enrol_type
                    if ccode:
                        coe.enrol_status = "IPEN"
                        coe.enrol_type = fd["enrol_type"]
                        coe.course_offering = co_id
                        coe.student = std_id
                        coe.note_change(old_status, old_type,
                                        by_student=P.current_actor().id == std_id)
                        if existing_ce:
                            apiVC.update_entity(DB.CourseEnrollment, coe)
                        else:
                            apiVC.save_entity(coe)
                        logging.debug("Saved: {}".format(coe))
                        VAL.check_enrolled_credits(std_id,co.acad_session)

                # VAL.check_enrolled_credits(std_id)
                txn.commit()
            skipped = " ".join(NOT_REQUESTED)
            if not ALLOWED_COURSES:
                return apiVC.error_json(f"{skipped} No enrolment request was made.")
            res = ("Requested enrolment in " + ", ".join(ALLOWED_COURSES) + ". The request "
                   "now awaits approval of the course instructor and then of your advisor. "
                   "Check its status in Student Record.")
            if skipped:
                res += f" Not requested: {skipped}"
            return apiVC.ok_json(res)
        else:
            return apiVC.error_json("Please tick at least one course to enrol in.")
    except IntegrityError as iex:
        msg = ("You already have an enrolment or a pending request for one of the "
               "selected courses. Check its status in Student Record.")
        logging.exception(msg)
        return apiVC.error_json(msg)
    except AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.exception("Error when saving course enrollment details.")
        return apiVC.error_json("Your enrolment request could not be saved because of an "
                                "unexpected error. Please try again; if it keeps failing, "
                                "contact the academic section.")

@P.require("enrolments.approve")
async def change_enroll_status():
    try:
        fd = await request.get_json(force=True)
        eids = fd.get("ids")
        status = fd.get("status")
        if len(eids) == 0:
            return apiVC.error_json("Select at least one enrolment request first.")
        actor = P.current_actor()
        ce_ownership = __get_ce_ownership(eids, actor)
        changed = 0
        with DB.db.atomic() as txn:
            for eid in eids:
                ce = DB.CourseEnrollment.get_by_id(eid)
                is_instr, is_advisor = ce_ownership.get(eid, (False, False))
                new_status = WF.enrolment_next_status(actor, ce.enrol_status, status,
                                                      is_instr, is_advisor)
                VAL.validate_enrolment_change(ce, new_status, actor)

                old_status, ce.enrol_status = ce.enrol_status, new_status
                ce.note_change(old_status, ce.enrol_type, by_student=actor.id == ce.student_id)
                if apiVC.update_entity(DB.CourseEnrollment, ce) == 1:
                    changed += 1
                    apiVC.clear_credits_data(ce, enrolment_changed=True)
            txn.commit()

        logging.info("Enrolled students in courses: {}".format(fd))
        return apiVC.ok_json(
            f"{'Approved' if status == 'approve' else 'Rejected'} "
            f"{changed} enrolment request(s).")

    except AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))

    except Exception as ex:
        logging.exception("Error when changing course enrollment status.")
        return apiVC.error_json("The enrolment requests could not be updated because of an "
                                "unexpected error. Please reload the page to see their "
                                "current status and try again.")


@P.require("enrolments.change")
async def course_enrollment_view(my_id):
    try:
        res = DB.CourseEnrollment.get_by_id(my_id)
        if res:
            if not VAL.is_enrollment_owner_valid(res):
                return apiVC.error_json("You are not allowed to view this enrolment!")
            obj = model_to_dict(res,
                                exclude=[DB.CourseEnrollment.course_offering.course.author,
                                         DB.CourseEnrollment.student.password_hashed])
            return apiVC.ok_json(obj)
        else:
            return apiVC.error_json(f"Enrollment record not found for ID {my_id}")
    except Exception as ex:
        msg = "Error when fetching DB.CourseEnrollment details."
        logging.exception(msg)
        return apiVC.error_json(msg)


# Request fields that coe_save copies onto an enrolment. Users allowed only
# through enrolments.change:own (students) may only drop or withdraw their own
# enrolment; only holders of enrolments.edit:any may create one here.
COE_EDIT_FIELDS = ["enrol_type", "enrol_status", "grade", "current_score",
                   "remarks", "txn_no"]
COE_STUDENT_FIELDS = ["enrol_status", "txn_no"]
COE_STUDENT_STATUSES = ["DROP", "WDRAW"]


@P.require("enrolments.change")
async def course_enrollment_save():
    try:
        fd = await request.get_json(force=True)
        logging.debug(f"Saving course enrollment details: {fd}")
        cid = int(fd.get("id") or 0)
        coe = DB.CourseEnrollment()
        with DB.db.atomic() as txn:
            if cid:
                coe = DB.CourseEnrollment.get_by_id(cid)
                old_grade, old_type, old_status = coe.grade, coe.enrol_type, coe.enrol_status
                # Raises AcadStackException
                VAL.validate_enrolment_change(coe, fd.get("enrol_status"), P.current_actor())

                access = VAL.is_enrollment_owner_valid(coe)
                if not access:
                    return apiVC.error_json("You are not allowed to change this enrolment.")

                if access == "own":
                    if fd.get("enrol_status") not in COE_STUDENT_STATUSES + [coe.enrol_status]:
                        return apiVC.error_json("Students can only drop or withdraw a course!")
                    allowed = COE_STUDENT_FIELDS
                else:
                    allowed = COE_EDIT_FIELDS
                    # A type hidden after the enrolment was made may stay; a change must be offered.
                    if "enrol_type" in fd and fd["enrol_type"] != coe.enrol_type:
                        apiVC.check_enrol_type_offered(fd["enrol_type"])
                C.update_model_skip_unknown(coe, {k: v for k, v in fd.items() if k in allowed})
                if coe.grade != old_grade or coe.enrol_type != old_type:
                    check_enrolment_grade(coe)
                coe.note_change(old_status, old_type,
                                by_student=P.current_actor().id == coe.student_id)
                if apiVC.update_entity(DB.CourseEnrollment, coe) != 1:  # if rc != 1:
                    return apiVC.error_json("This enrolment was changed by someone else after you opened it. Reload the page to see their changes, then make your changes again.")
                logging.debug(f"Updated DB.CourseEnrollment details: {coe}")
                # Only a saved grade is logged, and clears the credits data
                if coe.grade != old_grade:
                    record_grade_change(coe, old_grade, P.current_actor(),
                                        fd.get("grade_change_reason"))
                if (coe.enrol_type, coe.enrol_status) != (old_type, old_status):
                    apiVC.clear_credits_data(coe, enrolment_changed=True)
            else:
                if not P.current_actor().has("enrolments.edit:any"):
                    return apiVC.error_json("User not allowed to create enrollment!")
                allowed = COE_EDIT_FIELDS + ["course_offering", "student"]
                apiVC.check_enrol_type_offered(fd.get("enrol_type"))
                C.update_model_skip_unknown(coe, {k: v for k, v in fd.items() if k in allowed})
                check_enrolment_grade(coe)
                coe.note_change(None, None, by_student=False)
                apiVC.save_entity(coe)
                apiVC.clear_credits_data(coe, enrolment_changed=True)
                logging.debug(f"Inserted DB.CourseEnrollment: {coe}")

            txn.commit()

        return await course_enrollment_view(coe.id)
    except AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when saving course enrollment details."
        logging.exception(msg)
        return apiVC.error_json(msg)
