from create_email import send_access_violation_alert
import logging

from common import AcadStackException, sql_by_id, current_dt_str
import models as DB
import api_common as apiVC
import settings as ST
import policy as P


def validate_course_instructor(co_id, coordinator_only=True):
    """Checks that the current user teaches (or, with coordinator_only,
    coordinates) the offering; alerts on failure."""
    ci = DB.CourseInstructor.select().where(
        (DB.CourseInstructor.offering == co_id)
        & (DB.CourseInstructor.instructor == apiVC.logged_in_user().id))
    
    if coordinator_only:
        ci = ci.where(DB.CourseInstructor.is_coordinator == True)

    if not ci.exists():
        msg = "Detected attempt by user {0} to edit/access (other's) course offering ID {1}.".format(apiVC.current_login_id(), co_id)
        logging.error(msg)
        send_access_violation_alert(msg)
        return False
    else:
        return True


def is_offering_in_actor_dept(co, actor):
    if not isinstance(co, DB.CourseOffering):
        co = DB.CourseOffering.get_by_id(co)
    return bool(actor.dept) and co.dept_name == actor.dept


def is_course_status_valid_for_current_user(status_old):
    if status_old in ("APP", "RET") and not P.current_actor().can("courses.edit_approved"):
        return False
    else:
        return True


def validate_coff_status(co):
    """Checks the status of supplied course offering by considering the role
    of current user and the status of the supplied offering.

    Args:
        co (`DB.CourseOffering` or int): Instance of CourseOffering model or
        its Id (PK).

    Raises:
        AcadStackException: If the course is finished or canceled and the user
        lacks the offerings.edit_closed permission.
    """
    if type(co) is int:
        co = DB.CourseOffering.get_by_id(co)
 
    if co.status in ["F", "C"] and \
            not P.current_actor().can("offerings.edit_closed"):
        raise AcadStackException("Cannot change data for a course that has ended/canceled! Contact the academic section if a change is needed.")


def check_enrollment_allowed(co):
    """Checks if the current user is allowed to enrol in the supplied course
    offering: a user who may enrol only themself may do so only while the
    offering is enrolling or running.

    If the enrollment is not allowed then an email alert is sent and
    exception is raised with suitable message.

    Args:
        co (`DB.CourseOffering` or int): CourseOffering model instance
        of its Id (PK).

    Raises:
        AcadStackException: When the enrollment is not allowed.
    """
    if type(co) is int:
        co = DB.CourseOffering.get_by_id(co)
 
    if not P.current_actor().has("enrolments.enrol:any") and co.status not in ["E", "R"]:
        msg = "User {0} forcibly attempted to enrol in course {1}.".format(
            apiVC.current_login_id(), co.course.code)
        logging.error(msg)
        send_access_violation_alert(msg)
        raise AcadStackException("You are not allowed to make this change. Incident has been reported!")
 

def is_course_add_drop_open(for_acad_session):
    return is_today_between_events("COURSE_REG_S", 
                "COURSE_REG_E", for_acad_session) or \
           is_today_between_events("ADD_DROP_S", 
                "ADD_DROP_E", for_acad_session)


def is_course_withdraw_open(for_acad_session):
    return is_today_between_events("WITHDRAW_S", 
            "WITHDRAW_E", for_acad_session)


def is_request_window_open(enrol_type, for_acad_session):
    """The dates let a request of the enrolment type be approved or rejected
    now, as validate_enrolment_change checks."""
    if enrol_type == 'A':
        return is_course_withdraw_open(for_acad_session)
    return is_course_add_drop_open(for_acad_session)


def validate_enrolment_change(enrl, status, actor):
    """Checks if the supplied status can be assigned to the given enrollment
    record. The checks take into consideration the permissions of the current
    user, the status of the course offerring (i.e., whether the course has finished
    etc.), type of enrollment (credit/audit etc.), the current date and the
    relevant academic calendar dates.

    The change is always allowed to a user holding enrolments.edit:any.

    Args:
        enrl (`DB.CourseEnrollment`): Model object for CourseEnrollment.
        status (str): New status to be assigned.
        actor (`P.Actor`): The user making the change.

    Raises:
        AcadStackException: When the assignment is not possible/allowed.

    Returns:
        bool: True is the change of status is allowed, else False.
    """
    if not any(s[0] == status for s in DB.CourseEnrollment.ENROL_STATUSES):
        raise AcadStackException("Unknown enrolment status: "+status)
    
    if actor.has("enrolments.edit:any"):
        return True

    if isinstance(enrl, int):
        ce = DB.CourseEnrollment.get_by_id(enrl)
    else:
        ce = enrl
    
    # Enrollment change allowed only for running
    # or enrolling offerings
    if ce.course_offering.status not in ["E", "R"]:
        raise AcadStackException("Enrollment in only running/enrolling courses can be changed!")

    acad_sess = ce.course_offering.acad_session
    if ce.enrol_type == 'A': # Course is being audited only
        if not is_course_withdraw_open(acad_sess):
            raise AcadStackException(f"Course withdrawals not open for {acad_sess}.")
        # Student can drop/withdraw only their own enrollment
        if (not actor.has("enrolments.change:any") and ce.student.id != actor.id):
            
            logging.error(f"User {actor.login_id} attempted changing"
                          f" enrolment of user {ce.student.login_id}.")
            raise AcadStackException("Cannot change others' enrolment. Your attempt to do so has been reported.")

    else: # Everything other than an audited course
        if "WDRAW" == status and not is_course_withdraw_open(acad_sess):
            raise AcadStackException(f"Course withdrawals not open for {acad_sess}")
        elif "DROP" == status and not is_course_add_drop_open(acad_sess):
            raise AcadStackException(f"Course add/drop not open for {acad_sess}")
        elif "WDRAW" != status and not is_course_add_drop_open(acad_sess):
            raise AcadStackException(f"Course add/drop not open for {acad_sess}")
        # Student can drop/withdraw only their own enrollment
        if (not actor.has("enrolments.change:any") and ce.student.id != actor.id):
            logging.error(f"User {actor.login_id} attempted to drop"
                          f" courses of user {ce.student.login_id}")
            raise AcadStackException("Cannot change others' enrolment. Your "
                                "attempt to do so has been reported.")


def is_today_between_events(event1, event2, for_acad_session=None):
    acad_session = for_acad_session or apiVC.current_acad_session()
    if not acad_session:
        return False

    res1 = DB.AcademicCalendar.select(DB.AcademicCalendar.event_value).where(
        (DB.AcademicCalendar.acad_session == acad_session) & 
        (DB.AcademicCalendar.event_code == event1))
    res2 = DB.AcademicCalendar.select(DB.AcademicCalendar.event_value).where(
        (DB.AcademicCalendar.acad_session == acad_session) & 
        (DB.AcademicCalendar.event_code == event2))

    now_str = current_dt_str()
    if res1.exists() and res2.exists():
        if res1[0].event_value <= now_str <= res2[0].event_value:
            return True
    return False


def is_session_closed(acad_session):
    """The session has been closed: its credits are frozen on the enrolments."""
    return DB.AcademicCalendar.select().where(
        (DB.AcademicCalendar.acad_session == acad_session) &
        (DB.AcademicCalendar.event_code == "SESSION_CLOSED")).exists()


def get_event_date(event_code, for_acad_session=None):
    acad_session = for_acad_session or apiVC.current_acad_session()
    if not acad_session:
        raise AcadStackException("Current academic session not configured.")

    res1 = DB.AcademicCalendar.select(DB.AcademicCalendar.event_value).where(
        (DB.AcademicCalendar.acad_session == acad_session) & 
        (DB.AcademicCalendar.event_code == event_code))

    if res1.exists():
        return res1[0].event_value
    else:
        raise AcadStackException("Event {0} not configured in {1}."\
                            .format(event_code, acad_session))


def is_result_declared(acad_session):
    """The session's results are declared: its result declaration date has
    come, or it has none."""
    ev = DB.AcademicCalendar.get_or_none(
        (DB.AcademicCalendar.acad_session == acad_session) &
        (DB.AcademicCalendar.event_code == "RESULT_DECLARATION"))
    return ev is None or ev.event_value <= current_dt_str()


def pending_declarations():
    """The result declaration date of each session whose results are not
    declared yet (is_result_declared), as {session: date}."""
    today = current_dt_str()
    return {ev.acad_session: ev.event_value for ev in DB.AcademicCalendar.select().where(
        DB.AcademicCalendar.event_code == "RESULT_DECLARATION") if ev.event_value > today}


def is_enrollment_owner_valid(coe):
    """Checks whether the current user may view and change the supplied
    enrollment: through enrolments.edit (as coordinator of the offering, as a
    user of its department, or for any enrolment), or through
    enrolments.change:own when it is their own enrolment.
    An alert email is triggered if the check fails (i.e., when we return False).

    Args:
        coe (DB.CourseEnrollment): Enrollment object respresenting the
        corresponding row in database table.

    Returns:
        str or bool: "edit" or "own", naming the permission that allows it,
        else False.
    """
    actor = P.current_actor()
    if actor.allowed("enrolments.edit",
                     own=lambda: validate_course_instructor(coe.course_offering),
                     dept=lambda: is_offering_in_actor_dept(coe.course_offering, actor)):
        valid = "edit"
    elif actor.has("enrolments.change:own") and coe.student.id == actor.id:
        valid = "own"
    else:
        valid = False
    
    if not valid:
        msg = "DB.User {0} attempted to access enrollment ID {1}." \
            .format(apiVC.current_login_id(), coe.id)
        logging.error(msg)
        send_access_violation_alert(msg)
    return valid


def is_feedback_open(acad_session, fb_form_type):
    """Checks whether the feedback submission is open for the given academic
    session.

    Args:
        acad_session (str): Academic session. E.g. 2025-II etc.
        fb_form_type (str): Type of feedback for. E.g. mid-semester or
        end-semester feedback.

    Raises:
        AcadStackException: When fb_form_type is not END_SEM_FB or MID_SEM_FB

    Returns:
        bool: True if the supplied feedback type is open for the
        given academic session.
    """
    if fb_form_type == "END_SEM_FB":
        return is_today_between_events("FEEDBACK_S", "FEEDBACK_E", 
                                       acad_session)
    elif fb_form_type == "MID_SEM_FB":
        return is_today_between_events("FEEDBACK_MID_S", "FEEDBACK_MID_E",
                                       acad_session)
    else:
        raise AcadStackException("Unsupported feedback form type: {}".format(
            fb_form_type))


def check_own_or_any(perm, get_by, arg_for_get_by, error_msg):
    """Checks that the current user holds the permission for any record, or
    holds it for their own records and the supplied identity is their own.

    Args:
        perm (str): Permission to check, e.g. "students.academics".
        get_by (str): Identity type. Can be: user_id, login_id or org_id.
        arg_for_get_by (any): Value of identity to check.
        error_msg (str): Error message to throw when validation fails

    Raises:
        AcadStackException: When the check fails.
    """
    def own():
        if get_by == "user_id":
            key = apiVC.logged_in_user().id
        elif get_by == "login_id":
            key = apiVC.logged_in_user().login_id
        elif get_by == "org_id":
            key = apiVC.logged_in_user().person.org_id
        else:
            raise AcadStackException(f"Invalid query type {get_by} for check.")
        return key == arg_for_get_by

    if not P.current_actor().allowed(perm, own=own):
        msg = "Illegal access! {0} Logged-in user {1}. Target user {2}." \
            .format(error_msg, apiVC.current_login_id(), arg_for_get_by)
        logging.error(msg)
        send_access_violation_alert(msg)
        raise AcadStackException(msg)


def validate_course_categorization(co,stu_id):
        user = DB.User.get_by_id(stu_id)
        stu = DB.Person.get_by_id(user.person_id)
        course = DB.Course.get_by_id(co.course_id)
        status = False
        msg = ""
        allowed_courses = []
        depttypes = apiVC.static_data_item("Departments")
        degreetypes = apiVC.static_data_item("Degrees")
        if apiVC.course_category_for(co.id, stu) is not None:
            allowed_courses.append(course.code)
            status = True
        if status == False:
            degree = apiVC.label_for_static_data_item(stu.degree, degreetypes)
            dept = apiVC.label_for_static_data_item(stu.dept_name, depttypes)
            msg = f"Course {course.code} is not offered for {degree}-{stu.year_of_entry}, {dept}. "
            # A student repeating a course (e.g. after failing it) is usually of
            # an older batch than the one the new offering is categorized for.
            earlier = {e.course_offering.acad_session for e in DB.CourseEnrollment
                       .select(DB.CourseEnrollment, DB.CourseOffering)
                       .join(DB.CourseOffering)
                       .where((DB.CourseEnrollment.student == stu_id) &
                              (DB.CourseEnrollment.enrol_status == "ENRO") &
                              (DB.CourseOffering.course == course.id) &
                              (DB.CourseOffering.id != co.id))}
            order = apiVC.session_order()
            earlier = sorted(earlier, key=lambda s: (order.get(s, len(order)), s))
            if earlier:
                msg += (f"You took it before (in {', '.join(earlier)}). To take it again, "
                        f"entry year {stu.year_of_entry} of {degree}, {dept} must be added to "
                        "the Crediting Categorization of this offering; please ask the "
                        "academic section or the course coordinator.")
            else:
                msg += f"Kindly check the Crediting Categorization of the {course.code}."

        return allowed_courses, msg
        

def check_enrolled_credits(user_id,acad_session):
    sql_qry = sql_by_id("credits_enrolled_by_student")
    cursor = DB.db.execute_sql(sql_qry, [user_id,acad_session])
    res = cursor.fetchall()
    # SUM is NULL when the student has no credit enrolments (e.g. audit only).
    total_credits = res[0][0] or 0
    max_credits = ST.get("max_credits")
    if total_credits > max_credits:
        raise AcadStackException(f"Max. {max_credits} credits allowed! Please remove course enrolments.")
