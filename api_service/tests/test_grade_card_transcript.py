"""Grade cards and transcripts: the record by semester, each course once
(transcript.semester_view), and the routes that print it."""

from datetime import date, timedelta

import pytest

import models as M
import transcript as TR
from conftest import enrol, json_of, make_offering, make_user


def _g(grade, points=None, earns=False, cgpa=False, excl=False):
    return {"grade": grade, "points": points, "earns_credit": earns, "in_cgpa": cgpa,
            "credit_without_gpa": False, "excluded_from_gpa": excl}


# The scale behind the institute's sample grade card and transcript, which do
# not show grade points: A=9, B=8, C=7, D=6, P=5, with SA earning no credit and
# left out of the SGPA, reproduces every semester's SGPA and the CGPA they print.
SAMPLE_RULES = {g["grade"]: g for g in (
    _g("A", 9, True, True), _g("B", 8, True, True), _g("C", 7, True, True),
    _g("D", 6, True, True), _g("P", 5, True, True), _g("F", 0), _g("SA", excl=True))}

S1, S2, SUMMER, S3 = ("2022-2023 (I REG)", "2022-2023 (II REG)", "SUMMER TERM S2 2023",
                      "2023-2024 (I REG)")


def row(code, grade, credits, enrol_type="C", enrol_status="ENRO"):
    return {"code": code, "title": f"{code} title", "grade": grade, "credits": credits,
            "ltp": None, "enrol_type": enrol_type, "enrol_status": enrol_status}


def sample_view(**courses_of):
    """The view of a student like the sample one: semester I with four backlogs, cleared
    in a summer term and in semester III."""
    courses = {
        S1: [row("CY150", "D", 3), row("CY151", "D", 2), row("ME151", "C", 2),
             row("PE150", "SA", 1), row("PH150", "D", 3), row("EE151", "F", 3),
             row("ME150", "F", 2), row("MA100", "F", 4), row("EE152", "F", 2)],
        S2: [row("CS100", "D", 4)],
        SUMMER: [row("EE151", "D", 3), row("ME150", "D", 2)],
        S3: [row("MA100", "P", 4), row("EE152", "P", 2), row("EC202", "D", 4)],
        **courses_of}
    sessions = [S1, S2, SUMMER, S3]
    return TR.semester_view(sessions, courses, {SUMMER}, {s: SAMPLE_RULES for s in sessions})


def test_sample_grade_card_figures():
    view = sample_view()
    assert view["semester_of"] == {S1: 1, S2: 2, S3: 3}
    sem1 = view["semesters"][0]
    assert (sem1["semester"], sem1["roman"]) == (1, "I")
    assert (sem1["creg"], sem1["ec"], sem1["pts"], sem1["sgpa"]) == (22, 21, 122, 5.81)
    assert (sem1["cec"], sem1["cum_pts"], sem1["cgpa"]) == (21, 122, 5.81)


def test_backlogs_stay_in_their_semester_with_the_passing_attempt():
    sem1, sem2, sem3 = sample_view()["semesters"]
    by_code = {c["code"]: c for c in sem1["courses"]}
    assert list(by_code) == sorted(by_code)
    assert {c: (r["grade"], r["passed_in"]) for c, r in by_code.items() if r["starred"]} == {
        "EE151": ("D", SUMMER), "ME150": ("D", SUMMER), "MA100": ("P", S3), "EE152": ("P", S3)}
    assert by_code["CY150"]["passed_in"] == S1 and not by_code["CY150"]["starred"]
    assert [c["code"] for c in sem3["courses"]] == ["EC202"]
    assert (sem3["cec"], sem3["cgpa"]) == (21 + 4 + 4, round((122 + 24 + 24) / 29, 2))


def test_an_unpassed_course_keeps_its_last_attempt():
    view = sample_view(**{SUMMER: [row("EE151", "F", 3)]})
    ee151 = next(c for c in view["semesters"][0]["courses"] if c["code"] == "EE151")
    assert (ee151["grade"], ee151["passed_in"], ee151["starred"], ee151["cleared"]) == \
        ("F", SUMMER, True, False)


def test_a_hidden_later_attempt_leaves_the_visible_one():
    view = sample_view(**{SUMMER: [row("EE151", "NA", 3), row("ME150", "NA", 2)]})
    by_code = {c["code"]: c for c in view["semesters"][0]["courses"]}
    assert (by_code["EE151"]["grade"], by_code["EE151"]["starred"]) == ("F", False)


def test_ungraded_audit_and_unconfirmed_rows_are_left_out():
    view = TR.semester_view([S1], {S1: [
        row("CY150", "D", 3), row("HS100", "A", 2, enrol_type="A"),
        row("HS101", "D", 2, enrol_status="DROP"), row("HS102", "NA", 3)]},
        set(), {S1: SAMPLE_RULES})
    assert [c["code"] for c in view["semesters"][0]["courses"]] == ["CY150"]
    assert view["semesters"][0]["creg"] == 3


def test_additional_sessions_are_not_semesters():
    # A course first taken in a summer term belongs to the semester before it,
    # or to the first if there is none.
    sessions = [SUMMER, S1, "SUMMER 2", S2]
    view = TR.semester_view(sessions, {
        SUMMER: [row("HS100", "A", 2)], S1: [row("CY150", "D", 3)],
        "SUMMER 2": [row("HS200", "B", 2)], S2: [row("CS100", "D", 4)]},
        {SUMMER, "SUMMER 2"}, {s: SAMPLE_RULES for s in sessions})
    assert view["semester_of"] == {S1: 1, S2: 2}
    assert [[c["code"] for c in s["courses"]] for s in view["semesters"]] == \
        [["CY150", "HS100", "HS200"], ["CS100"]]


@pytest.mark.parametrize("n, numeral", [(1, "I"), (4, "IV"), (8, "VIII"), (9, "IX"),
                                        (14, "XIV")])
def test_roman(n, numeral):
    assert TR.roman(n) == numeral


# ---- Routes ----

def _days(n):
    return (date.today() + timedelta(days=n)).isoformat()


def _session(code, start, additional=False):
    M.AcademicSession.create(code=code, is_additional=additional)
    M.AcademicCalendar.create(acad_session=code, event_code="SESSION_S", event_value=start)


def _offer(code, acad_session):
    course = M.Course.get_or_none(M.Course.code == code)
    if course is None:
        return make_offering(code=code, acad_session=acad_session, status="F")
    return M.CourseOffering.create(course=course, acad_session=acad_session, status="F")


@pytest.fixture
def record(db, grading_schemes):
    """A student who failed CS102 in 2024-I and passed it in the summer term
    2024-S, whose results are declared on a future date."""
    _session("2024-I", "2024-01-01")
    _session("2024-S", "2024-06-01", additional=True)
    _session("2024-II", "2024-08-01")
    stu = make_user("stu", role="STU", org_id="2023CSB1001", degree="BTE",
                    year_of_entry="2023")
    make_user("other", role="STU", org_id="2023CSB1002", degree="BTE")
    make_user("aca", role="ACA")
    enrol(stu, _offer("CS101", "2024-I"), grade="A")
    enrol(stu, _offer("CS102", "2024-I"), grade="F")
    enrol(stu, _offer("CS102", "2024-S"), grade="B")
    enrol(stu, _offer("CS201", "2024-II"), grade="B")
    M.AcademicCalendar.create(acad_session="2024-S", event_code="RESULT_DECLARATION",
                              event_value=_days(10))
    return stu


@pytest.fixture
def html_of(monkeypatch):
    """The HTML the PDF routes would turn into a PDF."""
    import api_grades
    pages = []
    monkeypatch.setattr(api_grades, "_html_to_pdf",
                        lambda html, *a, **k: pages.append(html) or b"%PDF")
    return pages


async def test_staff_transcript_shows_every_semester(client, auth, record, html_of):
    await auth.login("aca")
    res = await client.get("/acadstack/download_transcript/2023CSB1001/C")
    assert (await res.get_data()).startswith(b"%PDF")
    html = html_of[0]
    assert "CS102*</td>" in html and "2024-S</td>" in html
    assert "Student Name : <b>STU USER</b>" in html
    # CS101 A, CS102 B in I; CS201 B in II: CGPA (40 + 32 + 32) / 12
    assert "CGPA : 8.67" in html and "Passed in : 2024-II" in html


async def test_student_transcript_leaves_out_undeclared_results(client, auth, record, html_of):
    await auth.login("stu")
    await client.get("/acadstack/download_transcript/2023CSB1001/C")
    html = html_of[0]
    assert "CS102</td>" in html and "CS102*" not in html and "2024-S" not in html
    assert "Passed in :" not in html  # CS102 is not cleared yet, as far as shown


async def test_student_may_download_only_their_own_transcript(client, auth, record, html_of):
    await auth.login("stu")
    body = await json_of(await client.get("/acadstack/download_transcript/2023CSB1002/C"))
    assert body["status"] == "ERROR" and "only your own transcript" in body["body"]
    assert html_of == []


async def test_transcript_prints_the_photo(client, auth, record, html_of, tmp_path):
    (tmp_path / "photos").mkdir()
    (tmp_path / "photos" / "f1").write_bytes(b"jpeg")
    M.KnownFace.create(user=record, face_enc="[]", photo="f1")
    await auth.login("aca")
    await client.get("/acadstack/download_transcript/2023CSB1001/C")
    assert 'src="data:image/jpeg;base64,anBlZw=="' in html_of[0]


async def test_grade_card_shows_the_semester_with_its_backlog(client, auth, record, html_of):
    await auth.login("aca")
    await client.get("/acadstack/download_sem_grade/2024-I/2023CSB1001/C")
    html = html_of[0]
    assert "CS102 title*</td>" in html and "<td>B</td>" in html
    # Semester I, year I: CS101 A (40 points) and CS102 B (32), 8 credits
    assert "<td>I</td>\n            <td>I</td>" in html
    assert "<td>8</td><td>72</td><td>9.00</td>" in html


async def test_grade_card_of_an_additional_session_is_refused(client, auth, record, html_of):
    await auth.login("aca")
    body = await json_of(await client.get("/acadstack/download_sem_grade/2024-S/2023CSB1001/C"))
    assert body["status"] == "ERROR" and "issued per semester" in body["body"]
    body = await json_of(await client.post("/acadstack/bulk_download_sem_grade", json={
        "degree": "BTE", "dept_name": "CSE", "for_year": "2023", "enrol_type": "C",
        "acad_session": "2024-S"}))
    assert body["status"] == "ERROR" and "issued per semester" in body["body"]
    assert html_of == []


async def test_student_academics_flag_additional_sessions(client, auth, record):
    await auth.login("aca")
    body = await json_of(await client.get(f"/acadstack/get_student_academics/{record.id}"))
    sessions = body["body"]["enrollments"]["C"]["enrollments"]
    assert {s: v["is_additional"] for s, v in sessions.items()} == \
        {"2024-I": False, "2024-S": True, "2024-II": False}
