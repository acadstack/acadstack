import math
from quart import request, Blueprint
from datetime import datetime as DT
from peewee import IntegrityError
import api_common as apiVC
import settings as ST
import validation_checks as VAL
import common as C
import models as DB
import policy as P
import logging

def init_routes(bp:Blueprint):
    bp.add_url_rule('/co_save', view_func=course_offering_save, methods=['POST'])
    bp.add_url_rule('/co_view/<int:my_id>', view_func=course_offering_view, methods=['GET'])
    bp.add_url_rule('/co_find', view_func=course_offering_find, methods=['POST'])
    bp.add_url_rule('/co_lookup/<string:query_str>', view_func=course_offering_lookup, methods=['GET'])
    bp.add_url_rule('/co_lookup_all/<string:query_str>', view_func=course_offering_lookup_all, methods=['GET'])
    bp.add_url_rule('/offerings_of_course/<int:my_id>', view_func=offerings_of_course, methods=['GET'])
    bp.add_url_rule('/fetch_stats/<int:my_id>', view_func=fetch_stats, methods=['GET'])
    bp.add_url_rule('/running_courses', view_func=get_running_courses, methods=['GET'])
    bp.add_url_rule('/eval_components/<int:co_id>', view_func=eval_components, methods=['GET'])
    bp.add_url_rule('/eval_components_save', view_func=eval_components_save, methods=['POST'])

def _save_co_instructors(instructors, co_id):
    for ins in instructors:
        ci = DB.CourseInstructor()
        ci.offering = co_id
        C.update_model_skip_unknown(ci, ins)
        if ci.id and ci.id > 0:
            rc = 0
            if ci.is_deleted:
                rc = DB.CourseInstructor.delete_by_id(ci.id)
            else:
                ci = DB.CourseInstructor.get_by_id(ci.id)
                C.update_model_skip_unknown(ci, ins)
                rc = apiVC.update_entity(DB.CourseInstructor, ci)

            if rc != 1:
                raise IntegrityError("Could not update DB. Please try reloading.")
        else:
            apiVC.save_entity(ci)


def _is_instructor(co, actor):
    """The actor teaches the offering. Raises no alert, unlike
    validation_checks.validate_course_instructor."""
    return DB.CourseInstructor.select().where(
        (DB.CourseInstructor.offering == co.id) &
        (DB.CourseInstructor.instructor == actor.id)).exists()


def _save_co_categorization(cats, co_id):
    all_deleted = True
    for c in cats:
        if not c.get("is_deleted"):
            all_deleted = False
            break
    if all_deleted:
        raise C.AcadStackException("Must add at least one valid categorization!")

    for cc in cats:
        cc_obj = DB.CourseCategory()
        cc_obj.offering = co_id
        C.update_model_skip_unknown(cc_obj, cc)
        if cc_obj.is_deleted and not (cc_obj.id and cc_obj.id > 0):
            continue  # added and deleted before it was ever saved
        if not apiVC.entry_years_valid(cc_obj.for_entry_years):
            raise C.AcadStackException("Entry years invalid! Must be a "
                                  "comma separated list of years "
                                  "of 4 digits. E.g.,  2018, 2020")
        if cc_obj.id and cc_obj.id > 0:
            rc = 0
            if cc_obj.is_deleted:
                rc = DB.CourseCategory.delete_by_id(cc_obj.id)
            else:
                cc_obj = DB.CourseCategory.get_by_id(cc_obj.id)
                C.update_model_skip_unknown(cc_obj, cc)
                rc = apiVC.update_entity(DB.CourseCategory, cc_obj)

            if rc != 1:
                raise IntegrityError("Could not update DB. Please try reloading.")
        else:
            apiVC.save_entity(cc_obj)
    _check_categorization_conflicts(co_id)


def _check_categorization_conflicts(co_id):
    """Raises AcadStackException if two crediting categorizations of the
    offering are for the same program and department and share an entry year,
    so that a student of that year would match both (see
    api_common.course_category_for). One for a department and one for ALL may
    share years: the department's applies to its students."""
    rows = list(DB.CourseCategory.select().where(DB.CourseCategory.offering == co_id))
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            shared = set(apiVC.entry_years(a.for_entry_years)) & \
                set(apiVC.entry_years(b.for_entry_years))
            if (a.degree, a.dept) == (b.degree, b.dept) and shared:
                raise C.AcadStackException(
                    f"Crediting categorizations {a.category} and {b.category} are both for "
                    f"{a.degree}, {a.dept} and entry year {', '.join(sorted(shared))}: a "
                    "student counts a course under one category only. Remove the year from "
                    "one of them.")


def _eval_components_json(co):
    """The offering's evaluation components; until some are saved (saved is
    false), the weighted items of its course's evaluation plan."""
    saved = [{"code": ec.code, "label": ec.label,
              "weight": float(ec.weight) if ec.weight is not None else None}
             for ec in co.eval_components.order_by(DB.EvalComponent.id)]
    if saved:
        return {"components": saved, "saved": True}
    labels = {i["id"]: i["value"] for i in apiVC.static_data_item("EvalItems")}
    plan = co.course.evaluation if co.course else {}
    return {"components": [{"code": code.upper(), "label": labels.get(code, code),
                            "weight": float(w)}
                           for code, w in (plan or {}).items()
                           if str(w).replace(".", "", 1).isdigit() and float(w) > 0],
            "saved": False}


@P.require("offerings.view")
async def eval_components(co_id):
    try:
        co = DB.CourseOffering.get_or_none(co_id)
        if not co:
            return apiVC.error_json(f"Course offering not found for ID {co_id}")
        return apiVC.ok_json(_eval_components_json(co))
    except Exception:
        msg = "Error when fetching the evaluation components."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("grades.upload")
async def eval_components_save():
    """Replaces the offering's evaluation components with the supplied list
    of {code, label, weight}."""
    try:
        fd = await request.get_json(force=True)
        co_id = fd.get("course_offering")
        co = DB.CourseOffering.get_or_none(co_id) if type(co_id) is int else None
        if not co:
            return apiVC.error_json("Please select a course offering.")
        if not P.current_actor().allowed("grades.upload",
                                         own=lambda: VAL.validate_course_instructor(co.id)):
            return apiVC.error_json("Only the course coordinator can change the "
                                    "evaluation components!")
        VAL.validate_coff_status(co)

        comps = {}
        for c in fd.get("components") or []:
            code = str(c.get("code") or "").strip().upper()
            label = str(c.get("label") or "").strip()
            if not (code and len(code) <= 10 and code.replace("_", "").isalnum()
                    and code.isascii()):
                return apiVC.error_json(f"Invalid component code '{code}': use up to 10 "
                                        "letters, digits or _.")
            if code in apiVC.GRADE_CSV_COLUMNS:
                return apiVC.error_json(f"Component code {code} is a column of the grades CSV.")
            if code in comps:
                return apiVC.error_json(f"Component code {code} is repeated.")
            if not label:
                return apiVC.error_json(f"Please give a name for component {code}.")
            weight = c.get("weight")
            if weight in ("", None):
                weight = None
            else:
                try:
                    weight = float(weight)
                except (TypeError, ValueError):
                    weight = -1
                if not 0 <= weight <= 100:
                    return apiVC.error_json(f"Weight of {code} must be between 0 and 100.")
            comps[code] = (label[:100], weight)

        with DB.db.atomic():
            existing = {ec.code: ec for ec in co.eval_components}
            for code, ec in existing.items():
                if code not in comps:
                    if ec.scores.exists():
                        raise C.AcadStackException(f"Component {code} has scores and "
                                                   "cannot be removed.")
                    ec.delete_instance()
            for code, (label, weight) in comps.items():
                ec = existing.get(code)
                if ec:
                    ec.label, ec.weight = label, weight
                    apiVC.update_entity(DB.EvalComponent, ec)
                else:
                    apiVC.save_entity(DB.EvalComponent(offering=co, code=code,
                                                       label=label, weight=weight))
        return apiVC.ok_json(_eval_components_json(co))
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception:
        msg = "Error when saving the evaluation components."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("offerings.view")
async def course_offering_view(my_id):
    try:

        co = DB.CourseOffering.get_or_none(my_id)
        if co:
            obj = apiVC.model_to_dict(co, recurse=False,
                    exclude=[DB.CourseOffering.course.author])
            obj["course"] = {"id": co.course.id, "title": co.course.title,
                            "code": co.course.code, "ltp": co.course.ltp}
            obj["instructors"] = [{"id": ins.id, "user_id": ins.instructor.id,
                                   "first_name": ins.instructor.first_name,
                                   "last_name": ins.instructor.last_name,
                                   "is_coordinator": ins.is_coordinator}
                                  for ins in co.instructors]
            obj["course_categories"] = [{"id": cc.id,
                                         "degree": cc.degree,
                                         "dept": cc.dept,
                                         "category": cc.category,
                                         "for_entry_years": cc.for_entry_years,
                                         }
                                        for cc in co.course_categories]

            return apiVC.ok_json(obj)
        else:
            return apiVC.error_json("Course offering not found.")
    except Exception as ex:
        msg = "Error when fetching CourseOffering details."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _is_course_approved(cour_dict):
    try:
        if not cour_dict or not cour_dict.get("id"):
            return False
        cid = cour_dict.get("id")
        cq = DB.Course.select().where((DB.Course.id == cid) & (DB.Course.status == "APP"))
        return cq.exists()
    except Exception as ex:
        logging.exception("Error when checking approved course.")
        return False


@P.require("offerings.edit")
async def course_offering_save():
    try:
        fd = await request.get_json(force=True)
        logging.info(f"Saving course offering details: id={fd.get('id')}, "
                     f"session={fd.get('acad_session')!r}, status={fd.get('status')!r}")
        cid = int(fd.get("id") or 0)
        actor = P.current_actor()

        if cid:
            if not actor.allowed("offerings.edit",
                                 own=lambda: VAL.validate_course_instructor(cid),
                                 dept=lambda: VAL.is_offering_in_actor_dept(cid, actor)):
                if actor.has("offerings.edit:dept"):
                    return apiVC.error_json("Only the HoD of the offering department can make changes to the course offering.")
                return apiVC.error_json("Only the course coordinator can edit this offering. Ask the coordinator or your HoD to make the change.")

        acad_session = (fd.get("acad_session") or "").strip()
        fd["acad_session"] = acad_session
        # Set below only; the request has the value the form was opened with
        fd.pop("decided_at", None)

        if not apiVC.academic_session_valid(acad_session):
            return apiVC.error_json(f"'{acad_session}' is not a valid academic session. Choose a session from the list.")

        if not _is_course_approved(fd["course"]):
            return apiVC.error_json("The course must be approved before it can be offered. Ask the Dean's office to approve the course first.")

        co = DB.CourseOffering()
        with DB.db.atomic() as txn:
            if cid:
                co = DB.CourseOffering.get_by_id(cid)
                old_status = co.status
                VAL.validate_coff_status(co)

                def counts_where():
                    return co.status.strip() not in ("C", "D"), co.acad_session, co.course_id

                counted_before = counts_where()
                C.update_model_skip_unknown(co, fd)
                if co.status != old_status:
                    co.decided_at = None if _is_instructor(co, actor) else DT.now()
                if apiVC.update_entity(DB.CourseOffering, co) != 1:  # if rc != 1:
                    return apiVC.error_json("This offering was changed by someone else after you opened it. Reload the page to see their changes, then make your changes again.")
                if counts_where() != counted_before:
                    # Cancelling or moving an offering changes the figures of
                    # its students: their saved credits data goes
                    apiVC.delete_credits_data(DB.StudentCredits.student << (
                        DB.CourseEnrollment.select(DB.CourseEnrollment.student)
                        .where(DB.CourseEnrollment.course_offering == co.id)))
                logging.debug("Updated DB.CourseOffering details: {}".format(co))
                _save_co_instructors(fd.get("instructors"), co.id)
                _save_co_categorization(fd.get("course_categories"), co.id)
            else:
                C.update_model_skip_unknown(co, fd)
                qry = C.sql_by_id("same_offering_exists")
                cursor = DB.db.execute_sql(qry, [co.acad_session, co.course.id,
                                        apiVC.current_login_id()])
                res_rows = cursor.fetchall()
                if res_rows:
                    old_co_status = res_rows[0][0]
                    cos_map = apiVC.static_data_item("OfferingStatuses")
                    cos_label = apiVC.label_for_static_data_item(old_co_status, cos_map)
                    return apiVC.error_json(
                        f"An offering of the course already exists in status {cos_label} "
                        f"for {co.acad_session}. Edit that offering (or ask your HoD to) "
                        "instead of creating a new one.")

                apiVC.save_entity(co)
                logging.debug(f"Inserted DB.CourseOffering: {co}")
                _save_co_instructors(fd.get("instructors"), co.id)
                if not _is_instructor(co, actor):
                    co.decided_at = DT.now()
                    co.save()
                _save_co_categorization(fd.get("course_categories"), co.id)

            txn.commit()

        return await course_offering_view(co.id)

    except C.AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))

    except IntegrityError as iex:
        logging.exception("Course offering details conflict with existing records.")
        if str(iex).startswith("Could not update DB"):
            return apiVC.error_json("Some instructor or categorization entries were changed "
                                    "by someone else after you opened this offering. Reload "
                                    "the page, then make your changes again.")
        return apiVC.error_json("An offering with the same course, session, section and "
                                "department already exists. Edit that offering instead.")
    except Exception as ex:
        logging.exception("Error when saving course offering details.")
        return apiVC.error_json("The offering could not be saved because of an unexpected "
                                "error. Please try again; if it keeps failing, contact "
                                "the administrator.")


def __fill_co_search_result(row, enrol_count):
    obj = apiVC.model_to_dict(row, recurse=False)
    obj["EnrollmentsCount"] = enrol_count or 0
    obj["course"] = apiVC.model_to_dict(row.course, recurse=False)
    obj["credits"] = row.course.ltp.split("-")[-1]
    obj["instructors"] = ", ".join([x.instructor.get_full_name()
                                    for x in row.instructors])
    obj["instructors_info"] = [{"id":x.instructor.id, "name": 
                                x.instructor.get_full_name()} 
                                for x in row.instructors]
    return obj


@P.require("offerings.view")
async def course_offering_find():
    try:
        fd = await request.get_json(force=True)
        code, title, ltp, instructor, status, \
        instructor_id, dept, acad_session = \
            fd.get("code"), fd.get("title"), fd.get("ltp"), \
            fd.get("instructor"), fd.get("status"), \
            fd.get("instructor_id"), fd.get("dept"), \
            fd.get("acad_session")

        pg_no = int(fd.get('pg_no', 1))
        enroll_count = ((DB.CourseOffering.select(DB.CourseOffering.id,
                        DB.ORM.fn.Count(DB.CourseEnrollment.id)
                        .alias('EnrollmentsCount'))
                        .join(DB.CourseEnrollment, DB.ORM.JOIN.LEFT_OUTER))
                        .where(DB.CourseEnrollment.enrol_status == 'ENRO')
                        .group_by(DB.CourseOffering.id))

        pred = (DB.CourseOffering.id == enroll_count.c.id)

        query = DB.CourseOffering.select(DB.CourseOffering, enroll_count.c.EnrollmentsCount) \
            .join_from(DB.CourseOffering, enroll_count, DB.ORM.JOIN.LEFT_OUTER, on=pred) \
            .join_from(DB.CourseOffering, DB.Course) \
            .join_from(DB.CourseOffering, DB.CourseInstructor) \
            .join_from(DB.CourseInstructor, DB.User)

        if status:
            query = query.where(DB.CourseOffering.status == status)
        if code:
            query = query.where(DB.CourseOffering.course.code.contains(code))
        for cond in apiVC.credits_conditions(DB.Course.ltp, ltp or ""):
            query = query.where(cond)
        if title:
            query = query.where(DB.CourseOffering.course.title.contains(title))
        if instructor:
            query = query.where(
                (DB.CourseInstructor.instructor.first_name.contains(instructor))
                | (DB.CourseInstructor.instructor.last_name.contains(instructor)))
        if instructor_id:
            query = query.where(DB.CourseInstructor.instructor.id == instructor_id)

        if dept:
            query = query.where(DB.CourseOffering.dept_name == dept)

        if acad_session:
            query = query.where(DB.CourseOffering.acad_session == acad_session)

        courses = query.order_by(-DB.CourseOffering.id).distinct() \
            .paginate(pg_no, ST.get("page_size"))
        serialized = []
        for crs, co_dict in zip(courses, courses.dicts()):
            obj = __fill_co_search_result(crs, co_dict["EnrollmentsCount"])
            serialized.append(obj)

        has_next = len(courses) >= ST.get("page_size")
        res = {"courses": serialized, "pg_no": pg_no, "pg_size": ST.get("page_size"),
               "has_next": has_next}
        return apiVC.ok_json(res)

    except Exception as ex:
        msg = "Error when finding course offerings."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _do_course_offering_lookup(query_str, all_statuses):
    try:
        query = DB.CourseOffering.select().join(
            DB.Course).where(
            (DB.CourseOffering.course.code.contains(query_str) |
             DB.CourseOffering.course.title.contains(query_str)))

        if not all_statuses:
            query  = query.where(DB.CourseOffering.status.in_(["R", "E"]))

        courses = query.order_by(-DB.CourseOffering.id).distinct().limit(15)
        serialized = [{"id": r.id, "acad_session": r.acad_session,
                        "course": {"code": r.course.code,
                                        "title": r.course.title,
                                        "section": r.section,
                                        "dept_name": r.dept_name}}
                      for r in courses]
        return apiVC.ok_json(serialized)

    except Exception as ex:
        msg = "Error when looking up course offerings."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("offerings.view")
async def course_offering_lookup(query_str):
    return _do_course_offering_lookup(query_str, False)


@P.require("offerings.view")
async def course_offering_lookup_all(query_str):
    return _do_course_offering_lookup(query_str, True)


@P.require("offerings.view")
async def offerings_of_course(my_id):
    try:
        c = DB.Course.get_by_id(my_id)
        serialized = [{"co_id": r.id,
                       "acad_session": r.acad_session,
                       "class_size": len(r.enrollments),
                       "coordinator": [x.instructor.login_id
                                       for x in r.instructors if x.is_coordinator]}
                      for r in c.offerings]
        return apiVC.ok_json(serialized)

    except Exception as ex:
        msg = "Error when getting offerings of a course."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("offerings.view_stats")
async def fetch_stats(my_id):
    try:
        res = {"data_att": [], "Weeks": [], "grades": [], "data": []}

        cursor = DB.db.execute_sql(C.sql_by_id("course_grades"), [int(my_id)])
        grades = []
        data = []
        for row in sorted(cursor.fetchall()):
            grades.append(row[0])
            data.append(row[1])
        res["grades"] = grades
        res["data"] = data

        # Get attendance stats
        start_dt_rs = DB.db.execute_sql(
            C.sql_by_id("session_start_week"), [int(my_id)]).fetchall()

        if len(start_dt_rs) > 0:
            start_dt = DT.strptime(start_dt_rs[0][0], "%Y-%m-%d")
            session_start_week_number = start_dt.isocalendar()[1]
            cursor_att = DB.db.execute_sql(C.sql_by_id("course_attendance"),
                                        [int(my_id)])
            weeks_sorted = sorted(cursor_att.fetchall())
            if weeks_sorted:
                try:
                    total_weeks = int(weeks_sorted[- 1][0] - session_start_week_number)
                    data_att = total_weeks * [0]
                    for row in weeks_sorted:
                        data_att[row[0] - session_start_week_number] = math.ceil(row[1])
                    weeks = []
                    for i in range(1, total_weeks + 1):
                        weeks.append('Week-' + str(i))

                    res["data_att"] = data_att
                    res["Weeks"] = weeks
                except Exception as ex2:
                    logging.error(f"Error when populating attendance stats. {ex2}")
                    res["data_att"] = []
                    res["Weeks"] = []

        return apiVC.ok_json(res)
    except Exception as ex:
        msg = "Error when fetching stats details."
        logging.exception(msg)
        return apiVC.error_json(msg)


def schedule_course_status(config=None):
    try:
        # Runs on a scheduler thread, with its own connection to the DB
        # that the app initialised.
        with DB.db.connection_context():
            cur = DB.db.execute_sql(C.sql_by_id("move_running_co_to_finish"))
            rc = DB.db.rows_affected(cur)
            logging.info(f"Changed {rc} Running course offerings to Completed.")

            cur = DB.db.execute_sql(C.sql_by_id("move_enrolling_co_to_running"))
            rc = DB.db.rows_affected(cur)
            logging.info(f"Changed {rc} Enrolling course offerings to Running.")

    except Exception as ex:
        msg = "Error when updating course status."
        logging.exception(msg)


@P.require("offerings.view_running")
async def get_running_courses():
    try:
        cu = apiVC.logged_in_user()
        coq = DB.CourseOffering.select().join(DB.CourseInstructor)
        coq = coq.where(DB.CourseOffering.status=="R")
        if not P.current_actor().has("offerings.view_running:any"):
            coq = coq.where(DB.CourseInstructor.instructor==cu.id)
        data = []
        for x in coq:
            c, item = x.course, {"id": x.id}
            item["value"] = "{0} ({1}). {2}. Dept. {3}".format(c.title,\
                        c.code, x.acad_session, x.dept_name)
            data.append(item)
        return apiVC.ok_json(data)
    except Exception as ex:
        msg = "Error occurred when fetching running courses."
        logging.exception(msg)
        return apiVC.error_json(msg)