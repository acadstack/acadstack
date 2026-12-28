"""View functions related to managing the courses.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "PolyForm-Noncommercial-1.0.0"
__version__ = "0.1"
__status__ = "Development"
"""


from quart import Blueprint, request
from quart.helpers import send_file
from create_email import send_events_alert_email, send_access_violation_alert
import logging
import validation_checks as VAL
import api_common as apiVC
import settings as ST
import models as DB
import common as C
import policy as P
import workflows as WF

def init_routes(bp: Blueprint):
    bp.add_url_rule('/download_degree_wise_students/<string:course_code>/<string:acad_session>',
                       view_func=download_degree_wise_students, methods=['GET'])    
    bp.add_url_rule('/get_advisor_detail/<int:my_id>', view_func=get_advisor_detail, methods=['GET'])
    bp.add_url_rule('/dc_create', view_func=dc_create, methods=['POST'])
    bp.add_url_rule('/dc_update/<int:dc_id>', view_func=dc_update, methods=['POST'])
    bp.add_url_rule('/dc_view/<int:dc_id>', view_func=dc_details, methods=['GET'])
    bp.add_url_rule('/dc_find', view_func=dc_search, methods=['POST'])
    bp.add_url_rule('/my_dc_students', view_func=get_dc_students, methods=['GET'])
    bp.add_url_rule('/ppr_create', view_func=ppr_create, methods=['POST'])
    bp.add_url_rule('/ppr_update/<int:ppr_id>', view_func=ppr_update, methods=['POST'])
    bp.add_url_rule('/ppr_delete/<int:ppr_id>', view_func=ppr_delete, methods=['POST'])
    bp.add_url_rule('/ppr_get/<int:myid>', view_func=get_ppr, methods=['GET'])
    bp.add_url_rule('/student_pprs/<int:myid>', view_func=get_pprs_for_student, methods=['GET'])
    bp.add_url_rule('/get_instructor_academics/<int:my_id>', 
                        view_func=get_instructor_academics, methods=['POST'])
    bp.add_url_rule('/open_events', view_func=get_open_events, methods=['GET'])
    bp.add_url_rule('/download_dept_wise_avg/<string:form_type>/<string:acad_session>',
                       view_func=download_dept_wise_avg, methods=['GET'])
    bp.add_url_rule('/load_slots', view_func=load_course_slot_timings, methods=['GET'])


@P.require("instructors.view")
async def get_instructor_academics(my_id):
    try:
        VAL.check_own_or_any("instructors.view", "user_id", my_id, 
                                      ("Instructor attempted to access other's"
                                      " academic information."))

        fd = await request.get_json(force=True)
        pg_no = int(fd.get('pg_no', 1))
        subquery = DB.CourseEnrollment.select(DB.CourseEnrollment.course_offering_id,
                    DB.ORM.fn.COUNT(DB.CourseEnrollment.student_id)\
                        .alias('classSize')).group_by(
                            DB.CourseEnrollment.course_offering_id)
        
        query = DB.CourseOffering.select(DB.CourseOffering.course_id, 
                                         DB.CourseOffering.acad_session,
                                      subquery.c.course_offering_id, 
                                      subquery.c.classSize, DB.Course.code, 
                                      DB.Course.ltp, DB.Course.title, 
                                      DB.CourseInstructor.instructor_id)\
                                        .join(DB.Course).switch(
                                        DB.CourseOffering).join(
                                            DB.CourseInstructor).join(
                                                subquery, on=(subquery.c.course_offering_id \
                                                              == DB.CourseOffering.id))\
                                    .where(DB.CourseInstructor.instructor_id == my_id)

        courses = query.order_by(DB.CourseOffering.course_id).paginate(pg_no, ST.get("page_size"))

        serialized = [{"id": r['course_offering_id'], "code": r['course'], 
                       "session": r['acad_session'], "classSize": r['classSize'], 
                       "name": r['code'] + ' ' + r['title'] + '(' + r['ltp'] + ')',
                       "insId": r['instructor'], "feedback": 'NA'}
                      for r in courses.dicts()]

        has_next = len(courses) >= ST.get("page_size")
        res = {"courses": serialized, "pg_no": pg_no, "pg_size": ST.get("page_size"),
               "has_next": has_next}

        return apiVC.ok_json(res)
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error in Instructor Academics."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("instructors.view")
async def get_advisor_detail(my_id):
    """The students whose advisor is the user my_id."""
    try:
        VAL.check_own_or_any("instructors.view", "user_id", my_id,
                             "Advisor attempted to access another advisor's students.")
        res = DB.StudentAdvisor.select().where(
            DB.StudentAdvisor.advisor == my_id)
        serialized = [{"user_id": r.student.id,
                       "org_id": r.student.person.org_id,
                       "name": r.student.get_full_name(),
                       "dept": r.student.person.dept_name,
                       "year": r.student.person.year_of_entry,
                       "for_degree": r.student.person.degree} for r in res]
        return apiVC.ok_json(sorted(serialized, key=lambda s: s["org_id"] or ""))
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when fetching advisor year details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("slots.manage")
async def load_course_slot_timings():
    try:
        cst = DB.CourseSlotTiming.select().where(
            DB.CourseSlotTiming.is_deleted != True)
        data = [apiVC.model_to_dict(x) for x in cst]
        return apiVC.ok_json(data)
    except Exception as ex:
        logging.error(ex)
        return apiVC.error_json("Error occurred when loading course slot timings.")


@P.require("calendar.view")
async def get_open_events():
    try:
        qry = C.sql_by_id("get_open_events")
        cursor = DB.db.execute_sql(qry)
        # Add the data rows
        result = []
        for row in cursor.fetchall():
            # Each item is a string "acad_session:event_code_prefix"
            # Example: 2020-W:COURSE_REG
            result.append(f"{row[0]}:{row[1]}")
        return apiVC.ok_json(result)
    except Exception as ex:
        logging.error(ex)
        return apiVC.error_json("Failed to fetch open events.")


@P.require("reports.students_list")
async def download_students_list(degree, year_of_entry, dept_name,acad_session):
    try:
        if degree == "-":
            degree = ""
        if year_of_entry == "-":
            year_of_entry = ""
        if dept_name == "-":
            dept_name = "" 
        if acad_session == "-":
            acad_session = ""   
        
        cursor = DB.db.execute_sql(C.sql_by_id("generate_student_list"),
                                [str(degree), 
                                 str(year_of_entry),
                                 str(dept_name),
                                 str(acad_session),
                                 P.roles_with("roster.student")])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_student_list.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when loading enrolment data as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


def schedule_event_alerts(config=None):
    try:
        # Runs on a scheduler thread, with its own connection to the DB
        # that the app initialised.
        with DB.db.connection_context():
            cur = DB.db.execute_sql(C.sql_by_id("events_today"))
            events_today = apiVC.result_set_from_cursor(cur)
            cur = DB.db.execute_sql(C.sql_by_id("events_tomorrow"))
            events_tomorrow = apiVC.result_set_from_cursor(cur)
            labels = apiVC.calendar_event_labels()
        for e in events_today + events_tomorrow:
            e["label"] = apiVC.calendar_entry_label(e["event_code"], labels)
        if events_today or events_tomorrow:
            send_events_alert_email(events_today, events_tomorrow)
            logging.info("Sent the academic events alert email.")
        else:
            logging.info("No events alert information to send.")
    except Exception as ex:
        msg = "Error when fetching event alerts."
        logging.exception(msg)

@P.require("feedback.reports")
async def download_dept_wise_avg(form_type, acad_session):
    try:
        if form_type == "-":
            form_type = ""
        if acad_session == "-":
            acad_session = ""

        cursor = DB.db.execute_sql(C.sql_by_id("dept_wise_average"),
                                [str(form_type), str(acad_session)])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_dept_wise_avg.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when Downloading department wise feedback as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)

@P.require("reports.student_strength_download")
async def download_degree_wise_students(course_code, acad_session):
    try:
        if course_code == "-":
            course_code = ""
        if acad_session == "":
            acad_session = ""

        cursor = DB.db.execute_sql(C.sql_by_id("degree_wise_students"),
                                [str(course_code), str(course_code),str(acad_session)])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_degree_wise_students.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when Downloading Degree Wise Students CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _save_dcm(dcm, dc_id):
    for mem in dcm:
        is_del = mem.get("is_deleted") or False
        m_id = int(mem.get("id") or 0)
        if is_del and m_id < 1:
            continue
        mod = DB.DcMember()
        mod.is_deleted = is_del
        mod.role = mem["role"]
        mod.is_external = mem.get("is_external") or False
        mod.expertise = mem.get("expertise")
        if mod.is_external:
            mod.ext_name = mem["ext_name"]
            mod.ext_contact = mem["ext_contact"]
        else:
            mod.member = int(mem["user_id"])
        mod.dc = dc_id
        mem_id_name = mem.get("org_id") or mem.get("ext_name")
        if m_id > 0:
            # A member id from the client must be one of this DC's members
            if not DB.DcMember.select().where((DB.DcMember.id == m_id) &
                                              (DB.DcMember.dc == dc_id)).exists():
                raise C.AcadStackException(f"{mem_id_name} is not a member of this DC!")
            mod.id = m_id
            mod.txn_no = int(mem["txn_no"])
            rc = apiVC.update_entity(DB.DcMember, mod)
            if rc != 1:
                raise C.AcadStackException(f"Could not update the DC member {mem_id_name}")
        else:
            apiVC.save_entity(mod)
            if mod.id < 1:
                raise C.AcadStackException(f"Could not add the DC member {mem_id_name}")


def _may_edit_dc(actor, sup_id, stu_dept):
    """dc.edit's scopes: own is the DC's supervisor, dept the head of the
    student's department."""
    return actor.allowed("dc.edit", own=lambda: sup_id == actor.id,
                         dept=lambda: actor.dept == stu_dept)


def _raise_on_invalid_dc_change(actor, owner_id, sup_id, stu_id, old_status, new_status):
    """``owner_id`` is the supervisor whose DC this is (the stored one for an
    existing DC); ``sup_id`` the supervisor the change names."""
    WF.dc_next_status(actor, old_status, new_status)

    if not (sup_id and stu_id):
        raise C.AcadStackException("Please select student AND supervisor!")

    sup = DB.User.get_by_id(sup_id)
    stu = DB.User.get_by_id(stu_id)

    if "roster.instructor" not in P.perms_of(sup.role):
        raise C.AcadStackException("The supervisor must be an instructor!")
    stu_per = stu.person
    if sup.person.dept_name != stu_per.dept_name:
        raise C.AcadStackException("Supervisor and student must be from same department!")

    if not _may_edit_dc(actor, owner_id, stu_per.dept_name):
        if actor.has("dc.edit:dept"):
            raise C.AcadStackException("Only the head of the student's department can make changes!")
        raise C.AcadStackException("You must be the supervisor/HoD/Dean to make changes to this DC!")


def _raise_on_invalid_dc_dates(dc_id, stu_id, from_dt, to_dt):
    """A DC's dates may not overlap another DC of the student that is not
    deleted. A DC with no end date runs indefinitely."""
    qry = DB.DcForStudent.select().where((DB.DcForStudent.id != dc_id) &
        (DB.DcForStudent.student == stu_id) & (DB.DcForStudent.status != "DEL"))
    if to_dt and to_dt != '0000-00-00':
        qry = qry.where(DB.DcForStudent.effective_from <= to_dt)
    qry = qry.where(DB.DcForStudent.effective_to.is_null() |
                    (DB.DcForStudent.effective_to >= from_dt))

    if qry.exists():
        raise C.AcadStackException("DC dates overlap with an existing DC of the same student!")


def _stored_supervisor_id(dc):
    sup = DB.DcMember.select().where((DB.DcMember.dc == dc.id) &
                                     (DB.DcMember.role == "SU") &
                                     (DB.DcMember.is_deleted != True)).first()
    return sup.member_id if sup else None


def _write_dc(actor, dc, fd):
    """Validates the DC details ``fd`` and saves them, with the members, into
    ``dc``: a new DC when it has no id yet, else an existing one whose
    student does not change."""
    is_new = dc.id is None
    dcm = fd.get("members") or []
    active = [m for m in dcm if not m.get("is_deleted")]
    sups = [m for m in active if m.get("role") == "SU"]
    has_cp = len([m for m in active if m.get("role") == "CP"]) == 1
    has_mem = len([m for m in active if m.get("role") == "ME"]) > 0
    if not (has_mem and has_cp and len(sups) == 1):
        raise C.AcadStackException("At least one DC member, supervisor and "
                                   "the DC chairperson is required!")

    sup_id = sups[0].get("user_id")
    old_status = None if is_new else dc.status
    new_status = fd.get("status") or old_status or "DRA"
    if is_new and new_status not in ("DRA", "SUB"):
        raise C.AcadStackException("A new DC can only be saved as a draft or submitted!")
    owner_id = sup_id if is_new else _stored_supervisor_id(dc)
    _raise_on_invalid_dc_change(actor, owner_id, sup_id, dc.student_id,
                                old_status, new_status)

    from_dt = fd.get("effective_from")
    to_dt = fd.get("effective_to") or None
    if not from_dt:
        raise C.AcadStackException("Please give the date the DC is effective from!")
    _raise_on_invalid_dc_dates(dc.id or 0, dc.student_id, from_dt, to_dt)

    logging.info(f"Saving DC details: id={dc.id}, student={dc.student_id}, "
                 f"status={new_status}")
    dc.effective_from = from_dt
    dc.effective_to = to_dt
    dc.remarks = fd.get("remarks")
    dc.status = new_status

    with DB.db.atomic():
        if is_new:
            apiVC.save_entity(dc)
            apiVC.save_entity(DB.AcademicMilestone(dc=dc.id, student=dc.student_id,
                                                   milestone="DC Proposed"))
        else:
            dc.txn_no = int(fd.get("txn_no") or dc.txn_no)
            if apiVC.update_entity(DB.DcForStudent, dc) != 1:
                raise C.AcadStackException("Failed to save details. "
                                           "Please refresh and try again.")
            if new_status == "APP" and old_status != "APP":
                apiVC.save_entity(DB.AcademicMilestone(dc=dc.id, student=dc.student_id,
                                                       milestone="DC Approved"))
        _save_dcm(dcm, dc.id)


def _dc_error(ex, msg):
    if isinstance(ex, C.AcadStackException):
        logging.exception(ex)
        return apiVC.error_json(str(ex))
    logging.exception(msg)
    if isinstance(ex, DB.ORM.IntegrityError):
        msg = "Duplicate record! Please check existing DC for the student."
    return apiVC.error_json(msg)


@P.require("dc.edit")
async def dc_create():
    try:
        fd = await request.get_json(force=True)
        if fd.get("id"):
            raise C.AcadStackException("This DC exists already: open it to change it.")
        stu_id = (fd.get("student") or {}).get("user_id")
        if not stu_id:
            raise C.AcadStackException("Please select the student!")
        dc = DB.DcForStudent(student=int(stu_id))
        dc.id = None
        _write_dc(P.current_actor(), dc, fd)
        return await dc_details(dc.id)
    except Exception as ex:
        return _dc_error(ex, "Error when creating the DC.")


@P.require("dc.edit")
async def dc_update(dc_id):
    try:
        fd = await request.get_json(force=True)
        dc = DB.DcForStudent.get_or_none(DB.DcForStudent.id == dc_id)
        if dc is None:
            raise C.AcadStackException("No such DC!")
        _write_dc(P.current_actor(), dc, fd)
        return await dc_details(dc.id)
    except Exception as ex:
        return _dc_error(ex, "Error when saving DC details.")


def __user_to_dcm(user):
    return {"user_id": user.id,
    "org_id": user.person.org_id,
    "first_name": user.first_name,
    "last_name": user.last_name,
    "dept_name": user.person.dept_name}


def __to_dc_dict(dc, excl_list=None):
    dc_dict = apiVC.model_to_dict(dc, exclude=excl_list)
    dc_dict["student"] = __user_to_dcm(dc.student)
    dcm_list = []
    for m in dc.dc_members.where(DB.DcMember.is_deleted != True):
        mdic = {}
        if not m.is_external:
            mdic = __user_to_dcm(m.member)

        mdic["ext_name"] = m.ext_name
        mdic["ext_contact"] = m.ext_contact
        mdic["is_external"] = m.is_external
        mdic["expertise"] = m.expertise
        mdic["role"] = m.role
        mdic["dc_id"] = dc.id
        mdic["id"] = m.id
        mdic["txn_no"] = m.txn_no
        mdic["is_deleted"] = m.is_deleted
        dcm_list.append(mdic)

    dc_dict["members"] = dcm_list
    return dc_dict


@P.require("dc.view")
async def dc_details(dc_id):
    """The DC, with what the actor may do to it: ``can_edit`` (change its
    details) and ``actions`` (the statuses it may move the DC to)."""
    try:
        dc_qry = DB.DcForStudent.select().where(DB.DcForStudent.id == int(dc_id))
        actor = P.current_actor()
        if not actor.has("dc.view:any"):
            dc_qry = dc_qry.where(DB.DcForStudent.student == actor.id)
        dc = dc_qry.first()
        if dc is None:
            raise C.AcadStackException("No such DC, or you may not see it.")
        dcd = __to_dc_dict(dc)
        in_scope = _may_edit_dc(actor, _stored_supervisor_id(dc),
                                dc.student.person.dept_name)
        dcd["can_edit"] = in_scope and WF.dc_editable(actor, dc.status)
        dcd["actions"] = WF.dc_allowed_statuses(actor, dc.status) if in_scope else []
        return apiVC.ok_json(dcd)

    except C.AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))

    except Exception as ex:
        msg = "Error when loading Dc details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("dc.view")
async def dc_search():
    """Finds DCs; deleted ones only when the status filter asks for them."""
    try:
        fd = await request.get_json(force=True)
        stu_id = fd.get("student_id") or 0
        actor = P.current_actor()
        if not actor.has("dc.view:any"):
            stu_id = actor.id
        mem_id = fd.get("member_id") or 0
        mem_role = fd.get("member_role") or ""
        dept_name = fd.get("dept_name") or ""
        entry_year = fd.get("entry_year") or ""
        status = fd.get("status") or ""
        if not (stu_id or mem_id or mem_role or dept_name or \
                entry_year or status):
            return apiVC.error_json("At least one search criterion is required!")
        if (mem_role and not mem_id) or (not mem_role and mem_id):
            return apiVC.error_json("Member and role must be selected together!")


        dc_qry = DB.DcForStudent.select().join_from(DB.DcForStudent,
                    DB.DcMember, DB.ORM.JOIN.LEFT_OUTER).join(DB.User,
                    on=(DB.DcForStudent.student == DB.User.id)).join(DB.Person)

        if stu_id:
            dc_qry = dc_qry.where(DB.DcForStudent.student == stu_id)
        if status:
            dc_qry = dc_qry.where(DB.DcForStudent.status == status)
        else:
            dc_qry = dc_qry.where(DB.DcForStudent.status != "DEL")
        if mem_id:
            # The supervisor is a member too, with role SU
            dc_qry = dc_qry.where((DB.DcMember.member == mem_id) &
                                  (DB.DcMember.role == mem_role))
        if dept_name:
            dc_qry = dc_qry.where(DB.DcForStudent.student.person.
                                  dept_name == dept_name)
        if entry_year:
            dc_qry = dc_qry.where(DB.DcForStudent.student.person.
                                  year_of_entry == entry_year)

        dc_qry = dc_qry.order_by(-DB.DcForStudent.id)

        res = []
        added = []
        for dc in dc_qry:
            if dc.id not in added:
                added.append(dc.id)
                res.append(__to_dc_dict(dc))

        return apiVC.ok_json(res)
    except Exception as ex:
        msg = "Error when searching dc details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("ppr.edit")
async def get_dc_students():
    try:
        uid = apiVC.logged_in_user().id
        cursor = DB.db.execute_sql(C.sql_by_id("get_dc_students"),[uid])
        data = []
        for row in cursor.fetchall():
            data.append({'user_id': row[0], 'first_name': row[1],
                        'last_name': row[2], 'email': row[3],
                        'dept_name': row[4], 'year_of_entry': row[5],
                        'org_id': row[6]})
        return apiVC.ok_json(data)
    except Exception as ex:
        logging.error(ex)
        return apiVC.error_json("Failed to fetch DC students.")


def __is_dc_member(uid, student_id):
    """A member of any DC of the student that is not deleted: such a member
    may read the student's reports."""
    return DB.DcMember.select().join(DB.DcForStudent).where(
        (DB.DcMember.member == uid) & (DB.DcMember.is_deleted != True) &
        (DB.DcForStudent.student == student_id) &
        (DB.DcForStudent.status != "DEL")).exists()


def __approved_dc_membership(uid, student_id):
    """The user's membership of the student's approved DC (the latest, if
    there were several), or None. Reports are written and approved only by
    the members of that DC."""
    dc = DB.DcForStudent.select().where(
        (DB.DcForStudent.student == student_id) & (DB.DcForStudent.status == "APP")
    ).order_by(DB.DcForStudent.effective_from.desc(), DB.DcForStudent.id.desc()).first()
    if dc is None:
        return None
    return DB.DcMember.select().where(
        (DB.DcMember.dc == dc.id) & (DB.DcMember.member == uid) &
        (DB.DcMember.is_deleted != True)).first()


def __is_dc_chair(uid, student_id):
    dcm = __approved_dc_membership(uid, student_id)
    return dcm is not None and dcm.role == "CP"


def __ppr_exists(stu_id, acad_sess, member_uid):
    """Whether the member already wrote a report on the student for the
    session, through any of their DC memberships."""
    return DB.PhDProgressReport.select().join(DB.DcMember).where(
        (DB.PhDProgressReport.student == stu_id) &
        (DB.PhDProgressReport.acad_session == acad_sess) &
        (DB.DcMember.member == member_uid)).exists()


def __student_reading_own(actor, student_id):
    """The student reading the reports on themself: they see approved ones
    only."""
    return actor.id == student_id and not actor.has("ppr.view:any")


def __raise_unless_may_view_pprs_of(actor, student_id):
    """ppr.view's own scope: a DC member of the student, or the student. A
    user who may act only on their own records (a student) asking for
    another's reports is reported, which also locks the account."""
    if actor.allowed("ppr.view", own=lambda: actor.id == student_id or
                     __is_dc_member(actor.id, student_id)):
        return
    if actor.own_records_only:
        send_access_violation_alert(f"User {actor.login_id} attempted to read the "
                                    f"progress reports of user {student_id}.")
        raise C.AcadStackException("You may see only your own progress reports. "
                                   "This incident has been reported.")
    raise C.AcadStackException("You must be a DC member!")


def __ppr_roles(actor, ppr):
    """Whether the actor wrote the report, and whether it chairs the
    student's DC."""
    return (ppr.dc_member.member_id == actor.id,
            __is_dc_chair(actor.id, ppr.student_id))


def __ppr_fields_editable(actor, ppr, is_author):
    """The note and the verdict change while the author still holds the
    report (draft or returned), or by ppr.edit:any."""
    return actor.has("ppr.edit:any") or (is_author and ppr.status in ("DRA", "RET"))


def __ppr_dict(actor, ppr):
    obj = apiVC.model_to_dict(ppr, recurse=False)
    dm = ppr.dc_member
    obj["member"] = f"{dm.member.get_full_name()} ({dm.role})"
    stu = ppr.student
    obj["student_name"] = stu.get_full_name()
    obj["student_org_id"] = stu.person.org_id
    is_author, is_chair = __ppr_roles(actor, ppr)
    may_edit = actor.can("ppr.edit")
    obj["can_edit"] = may_edit and __ppr_fields_editable(actor, ppr, is_author)
    obj["can_delete"] = may_edit and is_author and ppr.status == "DRA"
    obj["actions"] = WF.ppr_allowed_statuses(actor, ppr.status, is_author, is_chair) \
        if may_edit else []
    return obj


def __get_ppr(ppr_id):
    ppr = DB.PhDProgressReport.get_or_none(DB.PhDProgressReport.id == ppr_id)
    if ppr is None:
        raise C.AcadStackException("No such progress report!")
    return ppr


@P.require("ppr.edit", alert=True)
async def ppr_create():
    """A DC member writes a report on the student for a session: saved as a
    draft or submitted to the DC chair."""
    try:
        actor = P.current_actor()
        fd = await request.get_json(force=True)
        if fd.get("id"):
            raise C.AcadStackException("This report exists already: open it to change it.")
        stu_id = int(fd.get("student") or 0)
        acad_session = fd.get("acad_session")
        status = fd.get("status") or "DRA"
        if not (stu_id and acad_session):
            raise C.AcadStackException("Please select the student and the academic session!")
        if status not in ("DRA", "SUB"):
            raise C.AcadStackException("A new report can only be saved as a draft or submitted!")
        dcm = __approved_dc_membership(actor.id, stu_id)
        if dcm is None:
            raise C.AcadStackException("You must be a member of the student's approved DC!")
        if __ppr_exists(stu_id, acad_session, actor.id):
            raise C.AcadStackException("DC member already submitted report "
                                       f"for {acad_session}.")
        ppr = DB.PhDProgressReport(student=stu_id, dc_member=dcm, status=status,
                                   acad_session=acad_session,
                                   is_satisfactory=bool(fd.get("is_satisfactory")),
                                   note=fd.get("note") or "")
        apiVC.save_entity(ppr)
        return apiVC.ok_json(__ppr_dict(actor, ppr))
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.exception(ex)
        return apiVC.error_json("Error occurred when saving progress report.")


@P.require("ppr.edit", alert=True)
async def ppr_update(ppr_id):
    """Changes a report's note, verdict and status. Its student, author and
    session never change. The author edits it while it is a draft or
    returned; the DC chair only moves its status."""
    try:
        actor = P.current_actor()
        fd = await request.get_json(force=True)
        ppr = __get_ppr(ppr_id)
        is_author, is_chair = __ppr_roles(actor, ppr)
        if not (actor.has("ppr.edit:any") or is_author or is_chair):
            raise C.AcadStackException("Only the report's author or the DC chair "
                                       "can change it!")
        new_status = fd.get("status") or ppr.status
        WF.ppr_next_status(actor, ppr.status, new_status, is_author, is_chair)
        if __ppr_fields_editable(actor, ppr, is_author):
            ppr.note = fd.get("note", ppr.note) or ""
            ppr.is_satisfactory = bool(fd.get("is_satisfactory", ppr.is_satisfactory))
        ppr.status = new_status
        ppr.txn_no = int(fd.get("txn_no") or ppr.txn_no)
        if apiVC.update_entity(DB.PhDProgressReport, ppr) != 1:
            raise C.AcadStackException("Could not save the report: it was changed "
                                       "meanwhile. Please refresh and try again.")
        return apiVC.ok_json(__ppr_dict(actor, ppr))
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.exception(ex)
        return apiVC.error_json("Error occurred when saving progress report.")


@P.require("ppr.edit", alert=True)
async def ppr_delete(ppr_id):
    """The author deletes a draft report."""
    try:
        actor = P.current_actor()
        ppr = __get_ppr(ppr_id)
        if ppr.dc_member.member_id != actor.id or ppr.status != "DRA":
            raise C.AcadStackException("Only the author can delete a draft report!")
        ppr.delete_instance()
        return apiVC.ok_json(ppr_id)
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.exception(ex)
        return apiVC.error_json("Error occurred when deleting progress report.")


@P.require("ppr.view", alert=True)
async def get_ppr(myid):
    try:
        actor = P.current_actor()
        ppr = __get_ppr(myid)
        __raise_unless_may_view_pprs_of(actor, ppr.student_id)
        if __student_reading_own(actor, ppr.student_id) and ppr.status != "APP":
            raise C.AcadStackException("No such progress report!")
        return apiVC.ok_json(__ppr_dict(actor, ppr))
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.error(ex)
        return apiVC.error_json("Error occurred when fetching progress report.")


@P.require("ppr.view", alert=True)
async def get_pprs_for_student(myid):
    try:
        actor = P.current_actor()
        __raise_unless_may_view_pprs_of(actor, myid)

        q1 = DB.PhDProgressReport.select().join(DB.User).where(
            DB.PhDProgressReport.student.id == myid)
        if __student_reading_own(actor, myid):
            q1 = q1.where(DB.PhDProgressReport.status == "APP")

        res = []
        for ppr in q1:
            obj = apiVC.model_to_dict(ppr, recurse=False)
            dm = ppr.dc_member
            obj["member"] = f"{dm.member.get_full_name()} ({dm.role})"
            res.append(obj)
        return apiVC.ok_json(res)
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.error(ex)
        return apiVC.error_json("Error occurred when fetching progress reports.")
