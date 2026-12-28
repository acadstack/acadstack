import csv
import uuid
from io import BytesIO, StringIO
from quart.helpers import send_file
from create_email import send_access_violation_alert
from validation_checks import (check_own_or_any, 
                               get_event_date, 
                               is_feedback_open)
from quart import Blueprint, request
import logging
import peewee
import api_common as apiVC
import models as DB
import common as C
import policy as P


def pending_feedback(acad_sessions, form_type, student_id=0, entry_year="", degree="",
                     dept_name=""):
    """The feedback that students owe (see feedback_pending in
    sql_statements.toml): one row per student, offering and instructor.
    student_id 0 and blank filters match any."""
    cursor = DB.db.execute_sql(C.sql_by_id("feedback_pending"),
                               [list(acad_sessions), form_type, student_id, student_id,
                                entry_year, entry_year, degree, degree, dept_name, dept_name])
    return apiVC.result_set_from_cursor(cursor)


def init_routes(bp: Blueprint):
    bp.add_url_rule('/form_save', view_func=save_feedback_form, methods=['POST'])
    bp.add_url_rule('/get_feedback_forms', view_func=get_feedback_forms, methods=['GET'])
    bp.add_url_rule('/load_feedback_form/<int:form_id>', view_func=load_feedback_form, methods=['GET'])
    bp.add_url_rule('/get_active_feedback_form/<string:form_type>', view_func=get_active_feedback_form, methods=['GET'])
    bp.add_url_rule('/student_enrolments_for_fb/<string:form_type>', view_func=student_enrolments_for_fb,
                       methods=['GET'])
    bp.add_url_rule('/save_course_instructor_feedback', view_func=save_course_instructor_feedback,
                       methods=['POST'])
    bp.add_url_rule('/get_instructor_feedback/<int:co_id>/<int:user_id>/<string:fb_type>',
                       view_func=get_instructor_feedback, methods=['GET'])
    bp.add_url_rule('/download_feedback_stats/<string:form_type>/<string:acad_session>',
                       view_func=download_feedback_stats, methods=['GET'])
    bp.add_url_rule('/download_course_wise_faculty_score/<string:form_type>/<string:acad_session>',
                       view_func=download_course_wise_faculty_score, methods=['GET'])
    bp.add_url_rule('/download_quewise_facfeedbk_score/<string:form_type>/<string:acad_session>',
                       view_func=download_quewise_facfeedbk_score, methods=['GET'])
    bp.add_url_rule('/feedback_pending', view_func=feedback_pending_report, methods=['POST'])
    bp.add_url_rule('/download_feedback_pending/<string:form_type>/<string:acad_session>/'
                    '<string:degree>/<string:dept_name>/<string:entry_year>',
                    view_func=download_feedback_pending, methods=['GET'])


def _rating_levels(levels):
    """The form's rating levels as a clean list of {label, points}. Blank
    points mean an answer that is not scored. Raises AcadStackException."""
    if levels in (None, ""):
        return []
    if not isinstance(levels, list):
        raise C.AcadStackException("The rating scale must be a list of levels.")
    res, seen = [], set()
    for lv in levels:
        lv = lv if isinstance(lv, dict) else {}
        label = str(lv.get("label") or "").strip()
        if not label:
            raise C.AcadStackException("Every rating level needs a label.")
        if label.lower() in seen:
            raise C.AcadStackException(f"Rating level '{label}' is listed twice.")
        seen.add(label.lower())
        pts = lv.get("points")
        if pts is None or str(pts).strip() == "":
            pts = None
        else:
            try:
                pts = float(pts)
            except (TypeError, ValueError):
                raise C.AcadStackException(f"Points of '{label}' must be a number or blank.")
            if abs(pts) >= 10000:
                raise C.AcadStackException(f"Points of '{label}' are too large.")
            pts = int(pts) if pts.is_integer() else pts
        res.append({"label": label, "points": pts})
    return res


def _answer_options(opts):
    """Answer options as a list: the editor sends comma-separated text."""
    if isinstance(opts, str):
        opts = opts.split(",")
    return [str(o).strip() for o in opts or [] if str(o).strip()]


def _check_feedback_form(fd):
    """Validates the form being saved, and puts its rating levels and answer
    options in their stored shape. Raises AcadStackException."""
    fd["rating_levels"] = _rating_levels(fd.get("rating_levels"))
    questions = [q for q in fd.get("form_questions", []) if not q.get("is_deleted")]
    seen = set()
    for q in questions:
        text = q["question"] = str(q.get("question") or "").strip()
        if not text:
            raise C.AcadStackException("Every question needs its text.")
        if text in seen:
            raise C.AcadStackException(f"The form has this question twice: {text}")
        seen.add(text)
        if q.get("is_rated"):
            if q.get("is_text") or q.get("is_multianswer"):
                raise C.AcadStackException(
                    f"A rated question cannot be a text or multiple-answer one: {text}")
            q["ans_options"] = []
        else:
            q["ans_options"] = _answer_options(q.get("ans_options"))
            if not q.get("is_text") and not q["ans_options"]:
                raise C.AcadStackException(f"Give the answer options of: {text}")
    scored = [lv for lv in fd["rating_levels"] if lv["points"] is not None]
    if any(q.get("is_rated") for q in questions) and len(scored) < 2:
        raise C.AcadStackException("Give at least two rating levels points, "
                                   "for scoring the rated questions.")


def _save_question(ff, q):
    """Adds, changes or removes one question of form ff, as the editor sent it.
    A removed question that students have answered is retired (is_deleted)
    rather than deleted: it leaves the form, but its answers stay in the
    reports. Adding a retired question's text again brings it back."""
    qid = int(q.get("id") or 0)
    fields = {k: v for k, v in q.items() if k not in ("id", "form", "is_deleted")}
    if qid > 0:
        q_db = DB.FeedbackQuestion.get_or_none((DB.FeedbackQuestion.id == qid)
                                               & (DB.FeedbackQuestion.form == ff))
        if not q_db:
            raise C.AcadStackException("A question is not on this form. "
                                       "Please load the form again.")
        if q.get("is_deleted"):
            if q_db.instructor_feedbacks.exists():
                q_db.is_deleted = True
                apiVC.update_entity(DB.FeedbackQuestion, q_db)
            else:
                q_db.delete_instance()
            return
    elif q.get("is_deleted"):
        return
    else:
        q_db = DB.FeedbackQuestion.get_or_none(
            (DB.FeedbackQuestion.form == ff) & (DB.FeedbackQuestion.is_deleted == True)
            & (DB.FeedbackQuestion.question == fields["question"])) \
            or DB.FeedbackQuestion(form=ff)
        q_db.is_deleted = False
    C.update_model_skip_unknown(q_db, fields)
    if q_db.id:
        apiVC.update_entity(DB.FeedbackQuestion, q_db)
    else:
        apiVC.save_entity(q_db)


@P.require("feedback.manage_forms")
async def save_feedback_form():
    """Saves a form and its questions; returns the form as saved, so that the
    editor carries the new ids and a second save changes the same form."""
    try:
        fd = await request.get_json(force=True)
        logging.info("Saving feedback form details: {}".format(fd))
        _check_feedback_form(fd)
        with DB.db.atomic():
            if int(fd.get("id") or 0) > 0:
                ff = DB.FeedbackForm.get_by_id(int(fd["id"]))
                C.update_model_skip_unknown(ff, fd)
                apiVC.update_entity(DB.FeedbackForm, ff)
            else:
                ff = DB.FeedbackForm()
                C.update_model_skip_unknown(ff, fd)
                apiVC.save_entity(ff)
            for q in fd["form_questions"]:
                _save_question(ff, q)

        return apiVC.ok_json({"message": "Form saved.",
                              "form": __fetch_feedback_form("BY_FORM_ID", ff.id)})
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except peewee.IntegrityError:
        logging.exception("Feedback form clashes with existing data.")
        return apiVC.error_json("Another form of this type has the same name, "
                                "or the form already has one of these questions.")
    except Exception as ex:
        msg = "Error when saving Form."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.view_forms")
def get_feedback_forms():
    try:
        res = DB.FeedbackForm.select()
        serialized = [apiVC.model_to_dict(r) for r in res]
        return apiVC.ok_json(serialized)
    except Exception as ex:
        msg = "Error when getting feedback forms."
        logging.exception(msg)
        return apiVC.error_json(msg)


def __fetch_feedback_form(qry_type, qry_param):
    form = None
    if qry_type == "BY_FORM_ID":
        form = DB.FeedbackForm.get_by_id(qry_param)
    elif qry_type == "BY_FORM_TYPE":
        obj = DB.FeedbackForm.select().where(
            (DB.FeedbackForm.is_active == True) &
            (DB.FeedbackForm.form_type == qry_param)
        )
        form = obj[0] if obj.exists() else None
    else:
        raise C.AcadStackException("Failed to locate feedback form. "
                              f"Invalid query type {qry_type}")

    if not form:
        raise C.AcadStackException("Requested feedback form not found!")

    # Retired questions (removed after students answered them) are left out.
    qlist = DB.FeedbackQuestion.select().where(
        (DB.FeedbackQuestion.form == form) & (DB.FeedbackQuestion.is_deleted == False)
    ).order_by(DB.FeedbackQuestion.id)
    res = apiVC.model_to_dict(form, exclude=[DB.FeedbackForm.upd_ts, DB.FeedbackForm.ins_ts,
                            DB.FeedbackForm.txn_no, DB.FeedbackForm.txn_login_id])
    res["form_questions"] = [apiVC.model_to_dict(q,
                                exclude=[DB.FeedbackQuestion.form,
                                DB.FeedbackQuestion.upd_ts,
                                DB.FeedbackQuestion.ins_ts,
                                DB.FeedbackQuestion.txn_login_id,
                                DB.FeedbackQuestion.txn_no])
                                for q in qlist]
    return res


@P.require("feedback.view_forms")
def load_feedback_form(form_id):
    try:
        return apiVC.ok_json(__fetch_feedback_form("BY_FORM_ID", form_id))
    except Exception as ex:
        msg = "Error when loading feedback form."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.view_forms")
def get_active_feedback_form(form_type):
    try:
        return apiVC.ok_json(__fetch_feedback_form("BY_FORM_TYPE", form_type))
    except C.AcadStackException as ae:
        msg = str(ae)
        logging.exception(msg)
        return apiVC.error_json(msg)
    except Exception as ex:
        msg = "Error when loading active feedback form."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.view_forms")
def student_enrolments_for_fb(form_type):
    try:
        stu = apiVC.current_login_id()
        cas = apiVC.current_acad_session_list(False)
        qry = C.sql_by_id("student_enrolments_for_fb")
        cursor = DB.db.execute_sql(qry, [stu, cas, form_type])
        res = []
        for row in cursor.fetchall():
            # id, title, code, first_name, last_name
            res.append({"enrolment_id": row[0],
                        "course_instructor_id": row[1],
                        "label": "{0} ({1}) -- {2} {3}".format(
                            row[2], row[3], row[4], row[5])})
        return apiVC.ok_json(res)
    except Exception as ex:
        msg = "Error when loading student's current enrolments."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _feedback_rows(fform, answers):
    """The response rows of one submission of fform, from answers keyed by
    question id. A rated answer must be one of the form's rating levels and
    carries that level's points. Unanswered optional questions get no row.
    Raises AcadStackException."""
    questions = list(fform.form_questions.where(DB.FeedbackQuestion.is_deleted == False)
                     .order_by(DB.FeedbackQuestion.id))
    if set(answers) - {q.id for q in questions}:
        raise C.AcadStackException("The feedback form has changed. "
                                   "Please reload the page and answer again.")
    levels = {lv["label"]: lv["points"] for lv in fform.rating_levels}
    rows = []
    for q in questions:
        ans = answers.get(q.id)
        if isinstance(ans, list):
            text = str(ans) if ans else ""
        else:
            text = "" if ans is None else str(ans).strip()
        if not text:
            if not q.is_optional:
                raise C.AcadStackException("Please answer all mandatory questions!")
            continue
        points = None
        if q.is_rated:
            if text not in levels:
                raise C.AcadStackException(f"'{text}' is not an answer on the rating scale.")
            points = levels[text]
        rows.append(DB.CourseInstructorFeedback(question=q, feedback=text, points=points))
    return rows


@P.require("feedback.submit", alert=True)
async def save_course_instructor_feedback():
    try:
        fd = await request.get_json(force=True)
        ff_id = int(fd["form"]["id"])
        fform = DB.FeedbackForm.get_or_none(ff_id)
        if not fform:
            return apiVC.error_json("Feedback form definition not found!")

        logging.debug("Saving course instructor feedback: {}".format(fd))
        with DB.db.atomic() as txn:
            if "enrolment_id" in fd and int(fd["enrolment_id"]) > 0 \
                    and "ci_id" in fd and int(fd["ci_id"]) > 0:

                enrl_id = int(fd["enrolment_id"])
                ce = DB.CourseEnrollment.get_or_none(enrl_id)
                if not ce:
                    return apiVC.error_json("Enrollment record not found!")

                acad_sess = ce.course_offering.acad_session
                if not is_feedback_open(acad_sess, fform.form_type):
                    return apiVC.error_json("Feedback {0} not open for {1}."
                                        .format(fform.form_type, acad_sess))

                if ce and ce.student != apiVC.logged_in_user():
                    msg = "User ({0}) attempted to submit course feedback for user ({1}) in course {2}.".format(
                            apiVC.current_login_id(), ce.student.login_id,
                            ce.course_offering.course.code)
                    logging.error(msg)
                    send_access_violation_alert(msg)
                    return apiVC.error_json("Cannot submit feedback for others! Your attempt to do so has been reported!")

                qry = DB.StudentFeedbackStatus.select().where(
                    (DB.StudentFeedbackStatus.student == apiVC.logged_in_user()) &
                    (DB.StudentFeedbackStatus.feedback_form == int(fd["form"]["id"])) &
                    (DB.StudentFeedbackStatus.course_instructor == int(fd["ci_id"])) &
                    (DB.StudentFeedbackStatus.is_submitted == True)
                )

                if qry.exists():
                    return apiVC.error_json("You have already submitted feedback for this course and instructor.")
                answers = {int(q["id"]): q.get("answer")
                           for q in fd["form"].get("form_questions", [])}
                cif_list = _feedback_rows(fform, answers)
                submission_id = str(uuid.uuid4())
                for cif in cif_list:
                    cif.acad_session = acad_sess
                    cif.submission_id = submission_id
                    cif.instructor = int(fd["ci_id"])

                # Issue a bulk insert for feedback responses
                DB.CourseInstructorFeedback.bulk_create(cif_list)

                sfs = DB.StudentFeedbackStatus()
                sfs.feedback_form = int(fd["form"]["id"])
                sfs.course_instructor = int(fd["ci_id"])
                sfs.student = apiVC.logged_in_user().id
                sfs.is_submitted = True
                apiVC.save_entity(sfs)
            else:
                return apiVC.error_json("Please select a valid course instructor and enrolment.")

            txn.commit()

        return apiVC.ok_json("Feedback successfully submitted!")

    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when saving instructor feedback."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _num(x):
    """x for display: 5 rather than 5.0."""
    return int(x) if float(x).is_integer() else x


def _question_scores(rows, levels):
    """The non-text questions' answer counts and scores, from the rows of
    get_instructor_feedback, in form order. A rated question's score is the
    mean points of its scored answers; unscored answers (such as "Not
    applicable") are counted apart and left out of the mean. levels orders the
    answers in each question's chart."""
    order = list(dict.fromkeys(lv["label"] for lv in levels))
    questions = {}
    for ques, answer, is_rated, responses, scored, points in rows:
        q = questions.setdefault(ques, {"question": ques, "is_rated": False,
                                        "answers": {}, "scored": 0, "points": 0.0})
        q["is_rated"] = q["is_rated"] or is_rated
        q["answers"][answer] = q["answers"].get(answer, 0) + responses
        q["scored"] += scored
        q["points"] += float(points or 0)
    res = []
    for q in questions.values():
        labels = sorted(q["answers"], key=lambda a: order.index(a) if a in order else len(order))
        votes = [q["answers"][a] for a in labels]
        total = sum(votes)
        res.append({"question": q["question"], "is_rated": q["is_rated"],
                    "labels": labels, "votes": votes, "responses": total,
                    "scored": q["scored"], "not_scored": total - q["scored"],
                    "score": q["points"] / q["scored"] if q["is_rated"] and q["scored"] else None})
    return res


@P.require("feedback.view_instructor")
async def get_instructor_feedback(co_id, user_id, fb_type):
    try:
        check_own_or_any("feedback.view_instructor", "user_id", user_id, "Instructor attempted to access other's feedback.")

        co = DB.CourseOffering.get_or_none(int(co_id))
        if not co:
            return apiVC.error_json("Course offering not found!")

        fb_open_dt = None
        if fb_type == "MID_SEM_FB":
            fb_open_dt = get_event_date("SHOW_MIDSEM_FB_S", co.acad_session)
        elif fb_type == "END_SEM_FB":
            fb_open_dt = get_event_date("SHOW_ENDSEM_FB_S", co.acad_session)

        if not fb_open_dt:
            return apiVC.error_json("Feedback viewing date not setup for {}!".format(co.acad_session))

        if fb_open_dt > C.current_dt_str():
            return apiVC.error_json("Feedback viewing is not yet opened!")

        ci = co.instructors.where(DB.CourseInstructor.instructor == user_id)
        if not ci.exists():
            if not P.current_actor().has("feedback.view_instructor:any"):
                return apiVC.error_json("Cannot access other course's feedback! This incident will be reported.")
            else:
                return apiVC.error_json("Course instructor not found!")

        cif_qry = ci[0].instructor_feedbacks.join(DB.FeedbackQuestion) \
            .join(DB.FeedbackForm).where(
            (DB.CourseInstructorFeedback.question.form.form_type
             == fb_type))

        if not cif_qry.exists():
            return apiVC.error_json("No feedback found for the instructor.")

        cursor = DB.db.execute_sql(C.sql_by_id("get_instructor_feedback"), [ci[0].id, fb_type])
        rows = cursor.fetchall()
        # The forms answered: usually one, more if the form changed mid-session.
        forms = DB.FeedbackForm.select().where(DB.FeedbackForm.id.in_(
            {fid for r in rows for fid in r[-1]})).order_by(DB.FeedbackForm.id)
        levels = [lv for f in forms for lv in f.rating_levels]
        out_of = max((lv["points"] for lv in levels if lv["points"] is not None), default=None)
        questions_data = []
        scores = []
        for q in _question_scores([r[:-1] for r in rows], levels):
            if q["score"] is not None:
                scores.append(q["score"])
            questions_data.append({
                "question": q["question"],
                "is_rated": q["is_rated"],
                "score": None if q["score"] is None else round(q["score"], 2),
                "scored": q["scored"],
                "not_scored": q["not_scored"],
                "chartdata": {
                    "labels": q["labels"],
                    "datasets": [
                        {
                            "label": "Responses in %",
                            "data": [round(100 * v / q["responses"], 2) for v in q["votes"]]
                        }
                    ]
                }
            })

        txtQuesData = cif_qry.where(DB.CourseInstructorFeedback.question.is_text == True)
        text_data = {}
        for obj in txtQuesData:
            if obj.feedback.strip():
                fq = obj.question.question
                if fq not in text_data:
                    text_data[fq] = []

                text_data[fq].append(obj.feedback)

        if scores:
            avg_score = round(sum(scores) / len(scores), 2)
            score_exp = "Avg({0}) = {1}".format(
                " + ".join(str(round(x, 2)) for x in scores), avg_score)
            if out_of is not None:
                score_exp += f" (out of {_num(out_of)})"
        else:
            score_exp = "No scored answers to rated questions."
        res = {"course": co.course.title,
               "acad_session": co.acad_session,
               "questions_data": questions_data,
               "text_data": text_data,
               "score": score_exp}

        return apiVC.ok_json(res)
    except C.AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when fetching instructor feedback data."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.reports")
async def download_feedback_stats(form_type, acad_session):
    try:
        if form_type == "-":
            form_type = ""
        if acad_session == "-":
            acad_session = ""

        cursor = DB.db.execute_sql(C.sql_by_id("generate_feedback_stats"),
                                [str(acad_session), str(acad_session), str(form_type)])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="feedback_stats.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when loading fetching Feedback as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.reports")
async def download_course_wise_faculty_score(form_type, acad_session):
    try:
        if form_type == "-":
            form_type = ""
        if acad_session == "-":
            acad_session = ""

        cursor = DB.db.execute_sql(C.sql_by_id("course_wise_faculty_score"),
                                [str(form_type), str(acad_session)])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_course_wise_faculty_score.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when Downloading Department Wise Feedback as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.reports")
async def download_quewise_facfeedbk_score(form_type, acad_session):
    try:
        if form_type == "-":
            form_type = ""
        if acad_session == "-":
            acad_session = ""

        cursor = DB.db.execute_sql(C.sql_by_id("que_wise_facfeedbk_score"),
                                [str(form_type), str(acad_session)])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_quewise_faculty_feedbk_score.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when Downloading Questions Wise Faculty Feedback as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _pending_feedback_rows(form_type, acad_session, degree, dept_name, entry_year):
    """The feedback owed in a session, for the report; "-" or blank filters
    match any. Raises AcadStackException for an unknown form type or session."""
    if form_type not in {f["id"] for f in apiVC.static_data_item("FormTypes")}:
        raise C.AcadStackException("Select a feedback type.")
    if not apiVC.academic_session_valid(acad_session):
        raise C.AcadStackException("Select an academic session.")
    any_ = lambda v: "" if v in (None, "-") else str(v).strip()
    return pending_feedback([acad_session], form_type, entry_year=any_(entry_year),
                            degree=any_(degree), dept_name=any_(dept_name))


@P.require("feedback.reports")
async def feedback_pending_report():
    """The students who have not submitted feedback in a session, each with
    the courses and instructors they owe it for."""
    try:
        fd = await request.get_json(force=True)
        rows = _pending_feedback_rows(fd.get("form_type"), fd.get("acad_session"),
                                      fd.get("degree"), fd.get("dept_name"),
                                      fd.get("entry_year"))
        students = {}
        for r in rows:
            stu = students.setdefault(r["org_id"], {
                k: r[k] for k in ("org_id", "first_name", "last_name", "email", "degree",
                                  "dept_name", "year_of_entry")} | {"pending": []})
            stu["pending"].append(f"{r['code']} {r['title']} ({r['instructor']})")
        return apiVC.ok_json(list(students.values()))
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception:
        msg = "Error when fetching the students with pending feedback."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("feedback.reports")
async def download_feedback_pending(form_type, acad_session, degree, dept_name, entry_year):
    """feedback_pending_report as a CSV file, one row per course and instructor."""
    try:
        rows = _pending_feedback_rows(form_type, acad_session, degree, dept_name, entry_year)
        text = StringIO()
        out = csv.writer(text)
        cols = ["org_id", "first_name", "last_name", "email", "degree", "dept_name",
                "year_of_entry", "acad_session", "code", "title", "instructor"]
        out.writerow(cols)
        out.writerows([r[c] for c in cols] for r in rows)
        fp = BytesIO(text.getvalue().encode("utf-8"))
        return await send_file(fp, attachment_filename="feedback_pending.csv",
                               as_attachment=True)
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception:
        msg = "Error when downloading the students with pending feedback."
        logging.exception(msg)
        return apiVC.error_json(msg)
