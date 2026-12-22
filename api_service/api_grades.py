import base64
import csv
import logging
import math
import os
from pathlib import Path
import uuid
from quart import Blueprint, request
from quart.helpers import send_file
from io import BytesIO
from werkzeug.utils import secure_filename
from create_email import send_grades_submission_email

import policy as P
from api_auth import get_user_by_org_id
from api_course_enrolment import (feedback_pending_sessions, get_student_courses_perf_filtered,
                                  record_grade_change, result_holds)

import datetime
import shutil

import api_common as apiVC
import common as C
import models as DB
import settings as ST
import tasks_helper as TH
import transcript as TR
import validation_checks as VAL

# The report templates are sized for a canvas about 4/3 wider than the paper,
# so pages are laid out 4/3 larger than the paper and then zoomed out by 3/4.
_PDF_ZOOM = 0.75


def _html_to_pdf(html, target=None, size_mm=(210, 297), margin_mm=10):
    """Renders the HTML as a PDF on paper of ``size_mm`` (A4 by default):
    returns the bytes, or writes them to the file ``target``. Relative file
    paths in the HTML resolve against the working directory."""
    # Imported here so the app runs without WeasyPrint's system libraries
    # (Pango) when no PDF is rendered.
    from weasyprint import CSS, HTML

    width, height = (d / _PDF_ZOOM for d in size_mm)
    page_css = (f"@page {{ size: {width:.2f}mm {height:.2f}mm; "
                f"margin: {margin_mm / _PDF_ZOOM:.2f}mm }}")
    # presentational_hints: honour HTML layout attributes (width, align, ...)
    return HTML(string=html, base_url=os.getcwd()).write_pdf(
        target, stylesheets=[CSS(string=page_css)], zoom=_PDF_ZOOM,
        presentational_hints=True)


def _fill_report(template, data):
    """Renders a report template with the institute's name and place added to
    the data. A template of the same name in the report_templates folder of
    the upload folder is used in place of the one shipped with the app."""
    data = {"institute_name": ST.get("institute_name"),
            "institute_place": ST.get("institute_place"), **data}
    return C.fill_template("report_templates", template, data,
                           os.path.join(apiVC.get_upload_folder(), "report_templates"))


def init_routes(bp: Blueprint):
    bp.add_url_rule('/download_grade_distribution/<string:acad_session>/<string:degree>',
                       view_func=download_grade_distribution, methods=['GET'])
    bp.add_url_rule('/generate_semester_grade', view_func=generate_semester_grade, methods=['POST'])
    bp.add_url_rule('/download_sem_grade/<string:acad_session>/<string:entry_no>/<string:enrol_type>', 
                       view_func=download_sem_grade, methods=['GET'])
    bp.add_url_rule('/download_cgpa_sgpa/<string:acad_session>/<string:degree>/<string:entry_year>',
                       view_func=download_cgpa_sgpa, methods=['GET'])
    bp.add_url_rule(('/download_catwise_earned_credits/<string:acad_session>/'
                        '<string:degree>/<string:dept_name>/<string:course_type>/'
                        '<string:for_year>/<string:min_credits>/<string:max_credits>'),
                       view_func=download_catwise_earned_credits, methods=['GET'])
    bp.add_url_rule('/download_grade_status/<string:grades_st>/<string:acad_session>', 
                       view_func=download_grade_status, methods=['GET'])
    bp.add_url_rule('/bulk_download_sem_grade', view_func=bulk_download_sem_grade, 
                       methods=['POST'])
    bp.add_url_rule('/get_gradesheets/<string:job_key>', 
                       view_func=get_bulk_gradesheets, methods=['GET'])
    bp.add_url_rule('/bulk_gradesheets_status/<string:job_key>',
                       view_func=bulk_gradesheets_status, methods=['GET'])
    bp.add_url_rule('/download_degree_certifcate/<string:entry_no>',
                       view_func=download_degree_certifcate, methods=['GET'])
    bp.add_url_rule('/download_transcript/<string:entry_no>/<string:enrol_type>',
                       view_func=download_transcript, methods=['GET'])
    bp.add_url_rule('/grades_upload', view_func=grades_upload, methods=['POST'])
    bp.add_url_rule('/close_session', view_func=close_session, methods=['POST'])


@P.require("grades.reports")
async def download_grade_status(grades_st, acad_session):
    try:
        if grades_st == "GS":
            sql_id = "grades_status_submitted"
        else:
            sql_id = 'grades_status_pending'

        # Submitted: a grade of the grading schemes; pending: any other
        cursor = DB.db.execute_sql(C.sql_by_id(sql_id),
                                   [str(acad_session), apiVC.scheme_grades()])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_grade_status.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when Downloading Grade Status as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _student_header(stu):
    """The student's name, roll number and program as grade cards and
    transcripts print them, and today's date."""
    person = stu.person
    degree = apiVC.label_for_static_data_item(person.degree, apiVC.static_data_item("Degrees"))
    data = {"name": f"{stu.first_name} {stu.last_name}", "entry_no": person.org_id,
            "degree": degree,
            "dept_name": apiVC.label_for_static_data_item(
                person.dept_name, apiVC.static_data_item("Departments")),
            "date_issue": datetime.datetime.now().strftime("%d/%m/%Y"),
            **apiVC.degree_print_fields(person.degree, degree)}
    if person.deg_type_spec is not None:
        data["deg_type_spec"] = apiVC.label_for_static_data_item(
            person.deg_type_spec, apiVC.static_data_item("MinorConcSpecialization")).upper()
    return data


def _not_a_semester(acad_session):
    """Why a session has no grade card, if it is an additional one."""
    acs = DB.AcademicSession.get_or_none(DB.AcademicSession.code == acad_session)
    if acs and acs.kind != "REG":
        return (f"Grade cards are issued per semester: the results of {acad_session} "
                "appear on the card of the semester each course belongs to.")
    return None


def _get_semester_grade_data(entry_no, acad_session, enrol_type, hide_undeclared=False):
    """The grade card of the semester that is the session for the student, or
    False if the student has no graded course in it. hide_undeclared: leave out
    the grades of sessions whose results are not declared yet, are withheld for
    the student, or wait for the student's feedback."""
    acad_session = acad_session.strip()
    if not apiVC.academic_session_valid(acad_session):
        raise C.AcadStackException("Unknown academic session.")
    if error := _not_a_semester(acad_session):
        raise C.AcadStackException(error)

    stu = get_user_by_org_id(entry_no)
    if not stu:
        raise C.AcadStackException(f"Student {entry_no} not found!")
    perf = get_student_courses_perf_filtered(stu, False, enrol_type,
                                             hide_undeclared=hide_undeclared)
    view = perf["record"]
    semester = view["semester_of"].get(acad_session)
    sem = next((s for s in view["semesters"] if s["semester"] == semester), None)
    if not sem:
        return False
    sess = perf["enrollments"][acad_session]
    year = math.ceil(semester / ST.get("terms_per_year"))
    return {**_student_header(stu), **sem, "last_acad_session": acad_session,
            "year": year, "year_roman": TR.roman(year),
            "withheld": sess["withheld"], "feedback_pending": sess["feedback_pending"]}


@P.require("grades.reports")
async def generate_semester_grade():
    try:
        fd = await request.get_json(force=True)
        entry_no = fd.get("entry_no")
        acad_session = fd.get("acad_session")
        enrol_type = fd.get("enrol_type")
        resp = _get_semester_grade_data(entry_no, acad_session, enrol_type)
        if resp:
            return apiVC.ok_json(resp)
        else:
            raise C.AcadStackException(f"Records not found for student {entry_no}")
    except Exception as ex:
        msg = "Error occurred when process semester grade generation request."
        logging.exception(msg)
        return apiVC.error_json(str(ex) if isinstance(ex, C.AcadStackException) else msg)


def _download_scope(entry_no, document):
    """(is_own, error) for downloading a student's grade card or transcript:
    staff with grades.reports may download any student's; a student only their
    own (is_own). error says why the user may not, else None."""
    actor = P.current_actor()
    if actor.can("grades.reports"):
        return False, None
    user = apiVC.logged_in_user()
    if actor.has("students.academics:own") and \
            entry_no.upper() == user.person.org_id.upper():
        return True, None
    return True, f"You may download only your own {document}."


def _pdf_response(html, file_name):
    return send_file(BytesIO(_html_to_pdf(html)), attachment_filename=file_name,
                     as_attachment=True)


@P.require("students.academics")
async def download_sem_grade(acad_session, entry_no, enrol_type):
    """The grade card of a student for the semester that is the session. A
    student may download only their own, once the session's results are
    declared and not withheld."""
    try:
        is_own, error = _download_scope(entry_no, "grade sheet")
        if error:
            return apiVC.error_json(error)
        # Checked before the card is built: it leaves out the grades a student
        # may not see yet, which would leave the card empty.
        if is_own:
            student = apiVC.logged_in_user()
            if not VAL.is_result_declared(acad_session.strip()):
                return apiVC.error_json(f"Results of {acad_session} are not declared yet.")
            if acad_session.strip() in result_holds(student):
                return apiVC.error_json(f"Your result of {acad_session} is withheld. "
                                        "Please contact the academic section.")
            if acad_session.strip() in feedback_pending_sessions(student):
                return apiVC.error_json(
                    f"Your result of {acad_session} is shown once you have submitted "
                    "the end-semester feedback for all your courses.")
        data = _get_semester_grade_data(entry_no, acad_session, enrol_type,
                                        hide_undeclared=is_own)
        if not data:
            raise C.AcadStackException(f"Records not found for student {entry_no}")
        data['enrol_type'] = enrol_type
        return await _pdf_response(_fill_report("semester_grades.html", data),
                                   f"grades_{entry_no}_{acad_session}.pdf")

    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.exception(ex)
        return apiVC.error_json("Error occurred when generating the grade "
                            "sheet PDF file for download.")


def _photo_data_uri(stu):
    """The student's photo as a data: URI, or None if they have none."""
    face = stu.known_faces.order_by(-DB.KnownFace.ins_ts).first()
    if not face:
        return None
    path = os.path.join(apiVC.get_upload_folder(), "photos", secure_filename(face.photo))
    try:
        with open(path, "rb") as f:
            return apiVC.B64_HDR + base64.b64encode(f.read()).decode()
    except FileNotFoundError:
        logging.error(f"Photo file {path} of {stu.person.org_id} is missing; "
                      "the transcript is printed without it.")
        return None


def _requirements(stu, perf):
    """How far the student's record (perf, as get_student_courses_perf_filtered
    gives it) meets the degree requirement set for their program, department
    and batch, or the set they are held to (transcript.requirement_status),
    with the set's name and each course type's label;
    if the program has sets but none applies, {"defined": False} and the
    batch; None if the program has no set, so the transcript says nothing
    about them."""
    person = stu.person
    reqs = ST.get("degree_requirements")
    if not any(r["degree"] == person.degree for r in reqs):
        return None
    req = TR.resolve_requirement(reqs, person.degree, person.dept_name, person.year_of_entry,
                                 person.curriculum)
    if req is None:
        return {"defined": False, "batch": person.year_of_entry or "-"}
    sessions = perf["acad_sessions"]
    status = TR.requirement_status(
        req, perf["record"]["courses"], {s: perf["enrollments"][s]["courses"] for s in sessions},
        apiVC.grading_rules(apiVC.degree_level(person.degree), sessions))
    types = apiVC.static_data_item("CourseTypes")
    for line in status["categories"]:
        line["label"] = apiVC.label_for_static_data_item(line["category"], types)
    return {"defined": True, "name": req["name"], **status}


@P.require("students.academics")
async def download_transcript(entry_no, enrol_type):
    """The transcript of a student: every semester's courses, each once. A
    student may download only their own, which leaves out the grades of
    results not declared yet, withheld, or waiting for their feedback."""
    try:
        is_own, error = _download_scope(entry_no, "transcript")
        if error:
            return apiVC.error_json(error)
        stu = get_user_by_org_id(entry_no)
        if not stu or "roster.student" not in P.perms_of(stu.role):
            raise C.AcadStackException(f"Student {entry_no} not found!")
        perf = get_student_courses_perf_filtered(stu, False, enrol_type,
                                                 hide_undeclared=is_own)
        semesters = perf["record"]["semesters"]
        if not semesters:
            raise C.AcadStackException(f"No results of {entry_no} to show yet.")
        last = semesters[-1]
        data = {**_student_header(stu), "enrol_type": enrol_type, "semesters": semesters,
                "cgpa": last["cgpa"], "cum_creg": last["cum_creg"], "cec": last["cec"],
                "backlogs": last["backlogs"], "photo": _photo_data_uri(stu)}
        # Degree requirements are set for the regular degree only, not for a
        # minor or concentration.
        if enrol_type == "C":
            requirements = _requirements(stu, perf)
            if requirements is not None:
                data["requirements"] = requirements
        # Passed in: the session of the last course cleared, once all are
        courses = perf["record"]["courses"]
        if all(c["cleared"] for c in courses):
            data["passed_in"] = max((c["cleared_in"] for c in courses),
                                    key=perf["acad_sessions"].index)
        return await _pdf_response(_fill_report("transcript.html", data),
                                   f"transcript_{entry_no}.pdf")

    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        logging.exception(ex)
        return apiVC.error_json("Error occurred when generating the transcript "
                                "PDF file for download.")


def _get_student_entry_no_data(degree,dept_name,year_of_entry):
    query = DB.User.select(DB.User.id, DB.Person.id, DB.Person.dept_name, 
            DB.Person.org_id, DB.User.role, DB.User.first_name, 
            DB.User.last_name).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER)
    query = query.where(DB.User.is_deleted != True)
    query = query.where(DB.User.role.in_(P.roles_with("roster.student")) & 
                (DB.Person.degree == degree) &
                (DB.Person.dept_name == dept_name) &
                (DB.Person.year_of_entry == year_of_entry))
    users = query.order_by(DB.Person.org_id)
    serialized = [r.person.org_id for r in users]
    return serialized


_BULK_GS_FIELDS = ("degree", "dept_name", "for_year", "enrol_type", "acad_session")


def _bulk_download_sem_grade(form_data, job_key):
    """Runs as a background task: writes the grade sheets of the selected
    students into a ZIP file, and returns how many were written and which
    students were left out. Raises AcadStackException, which the task records
    as its error, when there is nothing to download."""
    degree = form_data["degree"]
    dept_name = form_data["dept_name"]
    acad_session = form_data["acad_session"]
    enrol_type = form_data["enrol_type"]
    year_of_entry = str(form_data["for_year"])
    sub_dir = 'BULK_GS_PDF'
    sheets, no_results, withheld, fb_pending, errors = 0, [], [], [], []
    file_folder = os.path.join(apiVC.get_upload_folder(), sub_dir, job_key)
    zip_file = f"{os.path.join(apiVC.get_upload_folder(), sub_dir)}_{job_key}"
    Path(file_folder).mkdir(parents=True, exist_ok=True)
    entry_nos = _get_student_entry_no_data(degree, dept_name, year_of_entry)
    if not entry_nos:
        raise C.AcadStackException(f"No students of program {degree} in department "
                                   f"{dept_name} with entry year {year_of_entry}.")
    for entry_no in entry_nos:
        # One student's bad record must not cost the others their sheets
        try:
            data = _get_semester_grade_data(entry_no, acad_session, enrol_type)
        except C.AcadStackException as ae:
            errors.append(f"{entry_no}: {ae}")
            continue
        if not data:
            no_results.append(entry_no)
        # These sheets go out to the students
        elif data["withheld"]:
            withheld.append(entry_no)
        elif data["feedback_pending"]:
            fb_pending.append(entry_no)
        else:
            data['enrol_type'] = enrol_type
            html = _fill_report("semester_grades.html", data)
            _html_to_pdf(html, f"{file_folder}/grades_{entry_no}_{acad_session}.pdf")
            sheets += 1
    logging.info(f"Bulk grade sheets {job_key}: {sheets} written; no results: {no_results}; "
                 f"withheld: {withheld}; feedback pending: {fb_pending}; errors: {errors}")
    if not sheets:
        raise C.AcadStackException(
            f"No grade sheets to download: of the {len(entry_nos)} students, "
            f"{len(no_results)} have no {acad_session} results of this enrolment type, "
            f"{len(withheld)} have their results withheld, {len(fb_pending)} have not "
            f"submitted their feedback and {len(errors)} could not "
            f"be processed{' (' + '; '.join(errors) + ')' if errors else ''}.")
    shutil.make_archive(zip_file, 'zip', file_folder)
    return {"sheets": sheets, "students": len(entry_nos), "no_results": no_results,
            "withheld": withheld, "feedback_pending": fb_pending, "errors": errors}


@P.require("grades.reports")
async def bulk_download_sem_grade():
    try:
        form_data = await request.get_json(force=True)
        form_data = {k: str(form_data.get(k) or "").strip() for k in _BULK_GS_FIELDS}
        if not all(form_data.values()):
            return apiVC.error_json("Select the degree, department, entry year, enrolment "
                                    "type and academic session.")
        if not apiVC.academic_session_valid(form_data["acad_session"]):
            return apiVC.error_json("Unknown academic session.")
        if error := _not_a_semester(form_data["acad_session"]):
            return apiVC.error_json(error)
        job_key = str(uuid.uuid4())
        TH.create_task(_bulk_download_sem_grade, form_data, job_key, task_id=job_key)
        logging.info(f"Submitted background task (bulk grade download) with key {job_key}")
        return apiVC.ok_json({"job_key": job_key, "message": "Request successfully submitted."})
    except Exception as ex:
        msg = "Failed to generate the bulk grade sheets."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("grades.reports")
async def bulk_gradesheets_status(job_key):
    """The status of the logged-in user's bulk grade sheet task."""
    task_status = TH.own_task_status(job_key)
    if not task_status:
        return apiVC.error_json("This bulk download request is no longer known to the "
                                "server. Please submit it again.")
    return apiVC.ok_json(task_status)


@P.require("grades.reports")
async def get_bulk_gradesheets(job_key):
    try:
        task_status = TH.own_task_status(job_key)
        if not task_status:
            return apiVC.error_json(f"Job info not found for {job_key}")
        if task_status["status"] != "done" or task_status["error"]:
            return apiVC.error_json("These grade sheets are not ready for download.")
        zip_file = os.path.join(apiVC.get_upload_folder(), f"BULK_GS_PDF_{job_key}.zip")
        return await send_file(zip_file)

    except Exception as ex:
        msg = "Error when loading bulk grade sheets ZIP file."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("grades.distribution")
async def download_grade_distribution(acad_session, degree):
    try:
        if degree == "-":
            degree = ""
        if acad_session == "-":
            acad_session = ""

        cursor = DB.db.execute_sql(C.sql_by_id("generate_grade_distribution"),
                                [str(acad_session),
                                 str(degree)])
        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename="download_grade_distribution.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when loading enrolment data as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("grades.cgpa_report")
async def download_cgpa_sgpa(acad_session, degree, entry_year):
    try:
        if acad_session == "-":
            acad_session = ""
        if degree == "-":
            degree = ""
        if entry_year == "-":
            entry_year = ""

        cursor = DB.db.execute_sql(C.sql_by_id("generate_cgpa_sgpa"),
                                [str(acad_session), degree, degree,
                                 entry_year, entry_year])
        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp, attachment_filename="download_cgpa_sgpa.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when loading enrolment data as CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("grades.reports")
async def download_degree_certifcate(entry_no):
        try:
            # Free text, printed as typed; a blank field prints blank
            hi_name, thesis_title, doc_sr_no, convocation_date = (
                (request.args.get(k) or "").strip() for k in
                ("hi_name", "thesis_title", "doc_sr_no", "convocation_date"))
            report_data = {}
            if not convocation_date:
                report_data["convocation_date"] = ""
            else:
                try:
                    d = datetime.date.fromisoformat(convocation_date)
                    report_data["convocation_date"] = f"{d.day} {d:%B %Y}"
                except ValueError:
                    raise C.AcadStackException("The convocation date is not a valid date.")
            stu = get_user_by_org_id(entry_no)
            if not stu:
                raise C.AcadStackException(f"Student {entry_no} not found!")
            # Fill the sudents personal info
            report_data["name"] = f"{stu.first_name} {stu.last_name}"
            report_data["entry_no"] = stu.person.org_id
            report_data["hi_name"] = hi_name
            report_data["thesis_title"] = thesis_title

            degree = stu.person.degree
            degreetypes = apiVC.static_data_item("Degrees")
            degree = apiVC.label_for_static_data_item(degree, degreetypes)

            report_data["degree"] = degree
            report_data.update(apiVC.degree_print_fields(stu.person.degree, degree))

            dept_name = stu.person.dept_name
            depttypes = apiVC.static_data_item("Departments")
            dept_name = apiVC.label_for_static_data_item(dept_name, depttypes)

            report_data["dept_name"] = dept_name
            report_data["doc_sr_no"] = doc_sr_no


            min_con_specialization = stu.person.deg_type_spec
            if min_con_specialization:
                minconspecialization = apiVC.static_data_item("MinorConcSpecialization")
                min_con_specialization = apiVC.label_for_static_data_item(min_con_specialization, 
                                            minconspecialization)

                report_data["min_con_specialization"] = min_con_specialization
            else:
                min_con_specialization = ''

            static_file_dir = 'assets-degree'
            file_folder = os.path.join(apiVC.get_upload_folder(), static_file_dir)
            report_data["static_file_path"] = file_folder

            html = _fill_report("degree.html", report_data)
            pdf_str = _html_to_pdf(html)
            fp = BytesIO()
            fp.write(pdf_str)
            fp.flush()
            fp.seek(0)
            return await send_file(fp, attachment_filename=f"grades_{entry_no}.pdf",
                            as_attachment=True)

        except C.AcadStackException as ae:
            return apiVC.error_json(str(ae))
        except Exception as ex:
            logging.error(ex)
            return apiVC.error_json("Error occurred when generating the degree "
                                "certificate PDF file for download.")


@P.require("credits.reports")
async def download_catwise_earned_credits(acad_session,degree,dept_name,course_type,
    for_year,min_credits,max_credits):
    try:
        if dept_name == "ALL" or dept_name == "-":
           dept_name = ""
        if degree == "-":
            degree = ""
        if for_year == "-":
            for_year = ""
        if acad_session == "-":
            acad_session = ""
        if course_type == "-":
            course_type = ""
        if min_credits == "-":
            min_credits = 0
        if max_credits == "-":
            max_credits = 9999
        cursor = DB.db.execute_sql(C.sql_by_id("download_filtered_categorized_credits_enrolled"),
                            [str(for_year), str(for_year),
                            str(degree), str(degree),
                            str(dept_name), str(dept_name),
                            str(acad_session), str(acad_session),
                            *apiVC.credit_earning_rows(),
                            str(course_type), str(course_type),
                            int(min_credits), int(max_credits)])

        fp = apiVC.db_result_to_excel(cursor)
        return await send_file(fp,
                         attachment_filename=f"course_enrolments_{for_year}.csv",
                         as_attachment=True)
    except Exception as ex:
        msg = "Error when download_filtered categorized credits enrolled CSV."
        logging.exception(msg)
        return apiVC.error_json(msg)

def _score(text):
    """The evaluation component score in a grades CSV cell: None when blank.
    Raises ValueError unless it is a number from 0 to 100."""
    text = (text or "").strip()
    if not text:
        return None
    score = float(text)
    if not 0 <= score <= 100:
        raise ValueError(text)
    return round(score, 2)


def _changed_meanwhile(roll_no):
    """The error of an upload in which a row changed after it was read."""
    return (f"The enrolment of {roll_no} was changed by someone else while the file "
            "was processed. Please upload the file again.")


@P.require("grades.upload")
async def grades_upload():
    try:
        form = await request.form
        co_id = form.get('course_offering')
        if not (co_id and co_id.isdigit()):
            return apiVC.error_json("It seems you have not selected the course for which you want to upload grades. Please retry after selecting the course.")
        co_id = int(co_id)
        co_obj = DB.CourseOffering.get_or_none(co_id)
        if not co_obj:
            return apiVC.error_json("DB.Course offering not found. Please make sure that you have selected a course when uploading grades.")

        if not VAL.is_today_between_events("GRADE_SUB_S", "GRADE_SUB_E",
                co_obj.acad_session):
            return apiVC.error_json("Grades upload is not open!")
        # Only the course instructor OR dean may upload the course grades            
        if not P.current_actor().allowed("grades.upload",
                                         own=lambda: VAL.validate_course_instructor(co_id)):
            return apiVC.error_json("Only the course coordinator can upload grades for the course!")

        # Raises exception when change not allowed
        VAL.validate_coff_status(co_id)

        # The evaluation components whose scores are in the CSV, as its columns
        codes = [c.strip().upper() for c in (form.get('components') or '').split(',')
                 if c.strip()]
        comps = {ec.code: ec for ec in co_obj.eval_components}
        unknown = [c for c in codes if c not in comps]
        if unknown:
            return apiVC.error_json(f"Not evaluation components of this course: {unknown}")
        if len(set(codes)) != len(codes):
            return apiVC.error_json("An evaluation component is selected more than once.")

        grades_file = (await request.files)['grades_file']
        if grades_file.filename == '':
            return apiVC.error_json("No grades .csv file supplied!")
        filename = secure_filename(grades_file.filename)
        file_path = os.path.join(apiVC.get_upload_folder_for_user(), filename)
        await grades_file.save(file_path)

        # Convert all text to uppercase in the grades file
        with open(file_path, 'r') as inp:
            y = inp.read().upper().strip()
            rows = [r for r in csv.reader(y.splitlines()) if r]
            if len(rows) < 2:
                return apiVC.error_json("No grades found in the CSV file you uploaded. Please upload a non-empty CSV file!")

            header = [h.strip() for h in rows[0]]
            if header[:4] != ["FIRST_NAME", "LAST_NAME", "ROLL_NO", "GRADE"]:
                return apiVC.error_json("Invalid header row in CSV. The first four columns "
                                        "must be FIRST_NAME, LAST_NAME, ROLL_NO, GRADE "
                                        "(download the enrolled students list and fill it in).")
            absent = [c for c in codes if c not in header]
            if absent:
                return apiVC.error_json("The header row in CSV has no columns for the "
                                        f"selected evaluation components: {absent}")

            invalid_rows = []
            short_rows = []
            valid_grades = apiVC.valid_grades()
            for n, cells in enumerate(rows[1:], start=2):  # n: row number in the file
                if len(cells) < 4:
                    short_rows.append(n)
                elif cells[3].strip() not in valid_grades:
                    invalid_rows.append(",".join(cells))

            if short_rows:
                return apiVC.error_json(f"Rows {short_rows} of the CSV have fewer than 4 "
                                        "columns. Each row needs first name, last name, "
                                        "roll number and grade.")
            if invalid_rows:
                return apiVC.error_json(f"Found invalid grades in rows: {invalid_rows}. "
                                     f"Allowed grades values are: {valid_grades}")


        with open(file_path, 'w') as out:
            out.write(y)

        # Check the uploaded roll numbers against what we have in the DB
        rolls = []
        bad_scores = []
        with open(file_path, newline='') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                rolls.append(row["ROLL_NO"].upper().strip())
                vals = {(k or "").strip(): v for k, v in row.items()}
                for c in codes:
                    try:
                        _score(vals.get(c))
                    except ValueError:
                        bad_scores.append(f"{rolls[-1]} {c}: {vals.get(c)}")
        if bad_scores:
            return apiVC.error_json(f"Found invalid scores: {bad_scores}. Scores must "
                                    "be numbers from 0 to 100, or blank.")

        coe = DB.CourseEnrollment.select().where(
            (DB.CourseEnrollment.course_offering == co_id) &
            (DB.CourseEnrollment.enrol_status == "ENRO"))
        rolls_indb = [x.student.person.org_id.upper().strip() for x in coe]
        missing = set(rolls_indb) - set(rolls)
        if bool(missing):
            return apiVC.error_json(
                "Grades can be submitted only for enrolled students in "
                "this course. Following roll numbers are missing in the "
                f"uploaded .csv file: {missing}")
        extra = set(rolls) - set(rolls_indb)
        if bool(extra):
            return apiVC.error_json(
                "Grades can be submitted only for enrolled students in this "
                "course. Following roll numbers are supplied, but not "
                f"enrolled: {extra}")

        # If all is OK, then update the grades in DB
        upd_count = 0
        # The grade rules of each program level in the offering's session
        level_rules = {}
        with DB.db.atomic() as txn:
            with open(file_path, newline='') as csvfile:
                reader = csv.DictReader(csvfile)
                for row in reader:
                    roll_no = row["ROLL_NO"].upper().strip()
                    grade = row["GRADE"].upper().strip()
                    stu = DB.User.select(DB.User, DB.Person).join(DB.Person)\
                        .where(DB.ORM.fn.UPPER(DB.Person.org_id) == roll_no)[0]
                    coe = DB.CourseEnrollment.select().where(
                        (DB.CourseEnrollment.course_offering == co_id) &
                        (DB.CourseEnrollment.student == stu.id)
                    )[0]

                    level = apiVC.degree_level(stu.person.degree) or "PG"
                    if level not in level_rules:
                        level_rules[level] = apiVC.grading_rules(
                            level, [co_obj.acad_session])[co_obj.acad_session]
                    allowed = apiVC.allowed_grades(level_rules[level], coe.enrol_type)
                    if grade not in allowed:
                        kind = "audited course" if coe.enrol_type == "A" else f"{level} student"
                        raise C.AcadStackException(f"Invalid grade {grade} assigned "
                                f"to {roll_no} ({kind}). Allowed grades are: {allowed}")

                    changed = coe.grade != grade
                    if changed:
                        old_grade = coe.grade
                        coe.grade = grade
                        if apiVC.update_entity(DB.CourseEnrollment, coe) != 1:
                            raise C.AcadStackException(_changed_meanwhile(roll_no))
                        record_grade_change(coe, old_grade, P.current_actor())

                    # A blank score leaves the stored one as is
                    vals = {(k or "").strip(): v for k, v in row.items()}
                    stored = {es.component_id: es for es in coe.eval_scores}
                    for c in codes:
                        score = _score(vals.get(c))
                        es = stored.get(comps[c].id)
                        if score is None or (es and float(es.score) == score):
                            continue
                        if es:
                            es.score = score
                            if apiVC.update_entity(DB.EvalScore, es) != 1:
                                raise C.AcadStackException(_changed_meanwhile(roll_no))
                        else:
                            apiVC.save_entity(DB.EvalScore(enrolment=coe, component=comps[c],
                                                           score=score))
                        changed = True
                    if changed:
                        upd_count += 1

            txn.commit()
        if not P.current_actor().has("roster.acad_section"):
            send_grades_submission_email(co_id, upd_count)
        if upd_count == 0:
            return apiVC.ok_json("No changes were made: the grades in the file are the same "
                                 "as the ones already saved.")
        return apiVC.ok_json(f"Grades processed successfully! Added/updated {
            upd_count} records.")

    except C.AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when handling grades upload request."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("sessions.close")
async def close_session():
    """Closes an academic session: copies each enrolment's credits onto the
    enrolment, so later changes to courses don't change transcripts. Grades
    of the session's (finished) offerings stay locked to offerings.edit_closed,
    and changing one needs a reason from then on."""
    try:
        fd = await request.get_json(force=True)
        acad_session = fd.get("acad_session")
        if not (acad_session and apiVC.academic_session_valid(acad_session)):
            return apiVC.error_json("Please supply a valid academic session!")
        if VAL.is_session_closed(acad_session):
            return apiVC.error_json(f"Session {acad_session} is already closed.")

        offerings = DB.CourseOffering.select(DB.CourseOffering, DB.Course)\
            .join(DB.Course).where(DB.CourseOffering.acad_session == acad_session)
        running = sorted({co.course.code for co in offerings if co.status in ("E", "R")})
        if running:
            return apiVC.error_json("These courses are still enrolling or running: "
                                    f"{', '.join(running)}")
        pending = DB.CourseEnrollment.select(DB.CourseEnrollment, DB.CourseOffering, DB.Course)\
            .join(DB.CourseOffering).join(DB.Course).where(
                (DB.CourseOffering.acad_session == acad_session) &
                (DB.CourseOffering.status.not_in(["C", "D"])) &
                (DB.CourseEnrollment.enrol_status == "ENRO") &
                (DB.CourseEnrollment.grade.not_in(apiVC.scheme_grades())))
        pending = sorted({ce.course_offering.course.code for ce in pending})
        if pending:
            return apiVC.error_json("Grades are pending in these courses: "
                                    f"{', '.join(pending)}")

        with DB.db.atomic():
            cursor = DB.db.execute_sql(C.sql_by_id("freeze_session_credits"), [acad_session])
            frozen = cursor.rowcount
            apiVC.save_entity(DB.AcademicCalendar(acad_session=acad_session,
                                                  event_code="SESSION_CLOSED",
                                                  event_value=C.current_dt_str()))
        return apiVC.ok_json(f"Closed session {acad_session}: froze the credits "
                             f"of {frozen} enrolments.")
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception:
        msg = "Error when closing the session."
        logging.exception(msg)
        return apiVC.error_json(msg)
