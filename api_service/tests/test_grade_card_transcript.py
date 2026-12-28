"""Grade cards and transcripts: the rows and figures of the record by semester
(transcript.student_record), and the routes that print it."""

from datetime import date, timedelta

import pytest

import models as M
import settings
import transcript as TR
from conftest import enrol, json_of, make_offering, make_user


def _g(grade, category, points=None):
    return {"grade": grade, "points": points, "category": category,
            "allowed_for_audit": False}


# The scale behind the institute's sample grade card and transcript, which do
# not show grade points: A=9, B=8, C=7, D=6, P=5, with SA earning no credit and
# left out of the SGPA, reproduces every semester's SGPA and the CGPA they print.
# The institute's SGPA lock is off: a later pass replaces the F in its semester.
SAMPLE_SCHEME = dict(settings.DEFAULT_POLICY, name="Sample", level="UG", from_session=None,
                     until_session=None, sgpa_lock=False, grades=[
                         _g("A", "PASS", 9), _g("B", "PASS", 8), _g("C", "PASS", 7),
                         _g("D", "PASS", 6), _g("P", "PASS", 5), _g("F", "FAIL", 0),
                         _g("SA", "EXCLUDED")])

S1, S2, SUMMER, S3 = ("2022-2023 (I REG)", "2022-2023 (II REG)", "SUMMER TERM S2 2023",
                      "2023-2024 (I REG)")


def row(code, grade, credits, enrol_type="C", enrol_status="ENRO"):
    return {"code": code, "title": f"{code} title", "grade": grade, "credits": credits,
            "ltp": None, "enrol_type": enrol_type, "enrol_status": enrol_status}


def view(courses_of, extra=(), **policy):
    """The record of these {session: rows}, in the order given; extra: the
    ADDITIONAL sessions among them."""
    sessions = list(courses_of)
    return TR.student_record(sessions, courses_of, {s: "ADDITIONAL" for s in extra},
                             {s: dict(SAMPLE_SCHEME, **policy) for s in sessions})


def sample_view(courses_of=None, **policy):
    """The view of a student like the sample one: semester I with four backlogs, cleared
    in a summer term and in semester III."""
    courses = {
        S1: [row("CY150", "D", 3), row("CY151", "D", 2), row("ME151", "C", 2),
             row("PE150", "SA", 1), row("PH150", "D", 3), row("EE151", "F", 3),
             row("ME150", "F", 2), row("MA100", "F", 4), row("EE152", "F", 2)],
        S2: [row("CS100", "D", 4)],
        SUMMER: [row("EE151", "D", 3), row("ME150", "D", 2)],
        S3: [row("MA100", "P", 4), row("EE152", "P", 2), row("EC202", "D", 4)],
        **(courses_of or {})}
    return view(courses, [SUMMER], **policy)


def test_sample_grade_card_figures():
    rec = sample_view()
    assert rec["semester_of"] == {S1: 1, S2: 2, S3: 3}
    sem1 = rec["semesters"][0]
    assert (sem1["semester"], sem1["roman"]) == (1, "I")
    # SA counts in no GPA, so its credit is not registered for the SGPA
    assert (sem1["creg"], sem1["ec"], sem1["pts"], sem1["sgpa"]) == (21, 21, 122, 5.81)
    assert (sem1["cum_creg"], sem1["cec"], sem1["cum_pts"], sem1["cgpa"]) == (21, 21, 122, 5.81)
    assert sem1["backlogs"] == []


def test_backlogs_stay_in_their_semester_with_the_passing_attempt():
    sem1, sem2, sem3 = sample_view(show_all_attempts=False)["semesters"]
    by_code = {c["code"]: c for c in sem1["courses"]}
    assert list(by_code) == sorted(by_code)
    assert {c: (r["grade"], r["passed_in"]) for c, r in by_code.items() if r["starred"]} == {
        "EE151": ("D", SUMMER), "ME150": ("D", SUMMER), "MA100": ("P", S3), "EE152": ("P", S3)}
    assert by_code["CY150"]["passed_in"] == S1 and not by_code["CY150"]["starred"]
    assert [c["code"] for c in sem3["courses"]] == ["EC202"]
    assert (sem3["cec"], sem3["cgpa"]) == (21 + 4 + 4, round((122 + 24 + 24) / 29, 2))


def test_every_attempt_is_printed_with_the_replaced_fails():
    sem1 = sample_view()["semesters"][0]
    assert [(c["code"], c["grade"], c["passed_in"], c["mark"]) for c in sem1["courses"]
            if c["starred"]] == [
        ("EE151", "F", S1, "REPLACED"), ("EE151", "D", SUMMER, None),
        ("EE152", "F", S1, "REPLACED"), ("EE152", "P", S3, None),
        ("MA100", "F", S1, "REPLACED"), ("MA100", "P", S3, None),
        ("ME150", "F", S1, "REPLACED"), ("ME150", "D", SUMMER, None)]


def test_with_the_lock_the_backlogs_stay_in_the_sgpa():
    sem1, sem2, sem3 = sample_view(sgpa_lock=True)["semesters"]
    # Semester I: 62 points over 21 credits, all four backlogs
    assert (sem1["sgpa"], sem1["ec"], sem1["backlogs"]) == \
        (2.95, 10, ["EE151", "EE152", "MA100", "ME150"])
    # The summer term belongs to semester II: its passes earn credit there and
    # count in the CGPA only
    assert (sem2["sgpa"], sem2["ec"], sem2["backlogs"]) == (6, 4 + 3 + 2, ["EE152", "MA100"])
    assert (sem3["sgpa"], sem3["cgpa"], sem3["backlogs"]) == \
        (round((20 + 10 + 24) / 10, 2), round(170 / 29, 2), [])


def test_an_unpassed_course_keeps_its_last_attempt():
    rec = sample_view({SUMMER: [row("EE151", "F", 3)]}, show_all_attempts=False)
    ee151 = next(c for c in rec["semesters"][0]["courses"] if c["code"] == "EE151")
    assert (ee151["grade"], ee151["passed_in"], ee151["starred"], ee151["cleared"]) == \
        ("F", SUMMER, True, False)


def test_a_hidden_later_attempt_leaves_the_visible_one():
    rec = sample_view({SUMMER: [row("EE151", "NA", 3), row("ME150", "NA", 2)]})
    rows = [c for c in rec["semesters"][0]["courses"] if c["code"] == "EE151"]
    assert [(r["grade"], r["starred"], r["mark"]) for r in rows] == [("F", False, None)]


def test_ungraded_audit_and_unconfirmed_rows_are_left_out():
    rec = view({S1: [row("CY150", "D", 3), row("HS100", "A", 2, enrol_type="A"),
                     row("HS101", "D", 2, enrol_status="DROP"), row("HS102", "NA", 3)]})
    assert [c["code"] for c in rec["semesters"][0]["courses"]] == ["CY150"]
    assert rec["semesters"][0]["creg"] == 3


def test_additional_sessions_are_not_semesters():
    # A course first taken in a summer term belongs to the semester before it,
    # or to the first if there is none.
    rec = view({SUMMER: [row("HS100", "A", 2)], S1: [row("CY150", "D", 3)],
                "SUMMER 2": [row("HS200", "B", 2)], S2: [row("CS100", "D", 4)]},
               [SUMMER, "SUMMER 2"])
    assert rec["semester_of"] == {S1: 1, S2: 2}
    assert [[c["code"] for c in s["courses"]] for s in rec["semesters"]] == \
        [["CY150", "HS100", "HS200"], ["CS100"]]


@pytest.mark.parametrize("n, numeral", [(1, "I"), (4, "IV"), (8, "VIII"), (9, "IX"),
                                        (14, "XIV")])
def test_roman(n, numeral):
    assert TR.roman(n) == numeral


# ---- Routes ----

def _days(n):
    return (date.today() + timedelta(days=n)).isoformat()


def _session(code, start, additional=False):
    M.AcademicSession.create(code=code, kind="ADDITIONAL" if additional else "REG")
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
    assert f'src="{(tmp_path / "photos" / "f1").as_uri()}"' in html_of[0]


async def test_grade_card_shows_the_semester_with_its_backlog(client, auth, record, html_of):
    await auth.login("aca")
    await client.get("/acadstack/download_sem_grade/2024-I/2023CSB1001/C")
    html = html_of[0]
    # The F and, under the SGPA lock, the summer B that counts in the CGPA only
    assert "CS102 title*</td>" in html and "CS102 title* (not in SGPA)</td>" in html
    assert "<td>F</td>" in html and "<td>B</td>" in html
    assert "<td>I</td>\n            <td>I</td>" in html  # semester I, year I
    # SGPA: CS101 A (40 points) and CS102 F over 8 credits; earned CS101 and the summer
    # CS102. CGPA: A and B over 8 credits.
    assert "<td>8</td><td>40</td><td>5.00</td>" in html
    assert "<td>8</td><td>8</td><td>72</td><td>9.00</td>" in html
    assert "BACKLOGS" not in html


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
