"""Degree requirements: the set that applies to a student, how far their record
meets it, the checks on saving the degree_requirements setting, and the row
the transcript prints."""

import pytest

import models as M
import settings
import transcript as TR
from conftest import enrol, json_of, make_user
from test_grade_card_transcript import SAMPLE_RULES, _offer, _session, row


def req(name="BTE CSE", degree="BTE", dept="CSE", from_year=None, until_year=None,
        total=0, audit=0, **categories):
    return {"name": name, "degree": degree, "dept": dept, "from_year": from_year,
            "until_year": until_year, "min_total_credits": total, "min_audit_credits": audit,
            "categories": [{"category": c, "min_credits": n} for c, n in categories.items()]}


# ---- which set applies ----

def test_a_set_for_the_department_beats_one_for_all():
    reqs = [req("all", dept="ALL"), req("cse", dept="CSE"), req("other", degree="MTE")]
    assert TR.resolve_requirement(reqs, "BTE", "CSE", "2023")["name"] == "cse"
    assert TR.resolve_requirement(reqs, "BTE", "EE", "2023")["name"] == "all"


@pytest.mark.parametrize("year, name", [("2019", None), ("2020", "old"), ("2022", "old"),
                                        ("2023", "new"), ("2040", "new")])
def test_the_batch_range_holds_the_entry_year(year, name):
    reqs = [req("old", from_year="2020", until_year="2022"), req("new", from_year="2023")]
    found = TR.resolve_requirement(reqs, "BTE", "CSE", year)
    assert (found and found["name"]) == name


def test_no_set_for_another_program_or_without_an_entry_year():
    reqs = [req()]
    assert TR.resolve_requirement(reqs, "MTE", "CSE", "2023") is None
    assert TR.resolve_requirement(reqs, "BTE", "CSE", None) is None
    assert TR.resolve_requirement(reqs, "BTE", "CSE", "20XX") is None


# ---- how far a record meets a set ----

S1, S2 = "S1", "S2"
RULES = {s: dict(SAMPLE_RULES, NP={"grade": "NP", "points": None, "earns_credit": True,
                                   "in_cgpa": False, "credit_without_gpa": False,
                                   "excluded_from_gpa": False})
         for s in (S1, S2)}


def typed(code, grade, credits, category=None, **kw):
    r = row(code, grade, credits, **kw)
    if category:
        r["cc_category"] = category
    return r


def status_of(requirement, courses_of):
    view = TR.semester_view([S1, S2], courses_of, set(), RULES)
    rows = [c for s in view["semesters"] for c in s["courses"]]
    return view, TR.requirement_status(requirement, rows, courses_of, RULES)


COURSES = {
    S1: [typed("CS101", "A", 4, "PC"), typed("CS102", "F", 4, "PC"),
         typed("HS100", "NP", 2, enrol_type="A"), typed("HS101", "F", 2, enrol_type="A"),
         typed("MA101", "B", 3)],
    S2: [typed("CS102", "B", 4, "PC"), typed("CS201", "C", 3, "PE"),
         typed("HS100", "NP", 2, enrol_type="A"), typed("CS301", "A", 3, "PE",
                                                        enrol_status="DROP")]}


def test_credits_are_counted_by_type_each_course_once():
    view, status = status_of(req(total=14, audit=2, PC=8, PE=3), COURSES)
    # CS102 counts once though taken twice; MA101 has no type, so only the
    # total; the audit HS100 counts once, the failed HS101 not at all.
    assert status["total"] == {"required": 14, "earned": 14, "met": True}
    assert status["total"]["earned"] == view["semesters"][-1]["cec"]
    assert status["audit"] == {"required": 2, "earned": 2, "met": True}
    assert status["categories"] == [
        {"category": "PC", "required": 8, "earned": 8, "met": True},
        {"category": "PE", "required": 3, "earned": 3, "met": True}]
    assert status["met"]


@pytest.mark.parametrize("short", [{"total": 15}, {"audit": 3}, {"PE": 4}, {"OE": 1}])
def test_one_short_line_leaves_the_requirements_unmet(short):
    requirement = req(**{"total": 14, "audit": 2, "PC": 8, "PE": 3, **short})
    _, status = status_of(requirement, COURSES)
    assert not status["met"]
    lines = [status["total"], status["audit"], *status["categories"]]
    assert [l["met"] for l in lines].count(False) == 1


def test_fractional_credits_that_add_up_meet_the_minimum():
    _, status = status_of(req(total=0.3), {S1: [typed("CS101", "A", 0.1), typed("CS102", "A", 0.2)],
                                           S2: []})
    assert status["total"] == {"required": 0.3, "earned": 0.3, "met": True}


def test_a_failed_course_earns_nothing_in_its_type():
    _, status = status_of(req(PC=4), {S1: [typed("CS102", "F", 4, "PC")], S2: []})
    assert status["categories"][0]["earned"] == 0 and status["total"]["earned"] == 0


def test_a_repeat_in_an_uncategorised_offering_keeps_the_earlier_type():
    # Failed as program core, passed in an offering not categorised for the student
    _, status = status_of(req(PC=4), {S1: [typed("CS102", "F", 4, "PC")],
                                      S2: [typed("CS102", "B", 4)]})
    assert status["categories"][0] == {"category": "PC", "required": 4, "earned": 4,
                                       "met": True}


def test_an_audited_course_without_credits_counts_nothing():
    _, status = status_of(req(audit=2), {S1: [typed("CS101", "A", 4),
                                              typed("NCC100", "NP", None, enrol_type="A")],
                                         S2: []})
    assert status["audit"] == {"required": 2, "earned": 0, "met": False}
    assert status["total"]["earned"] == 4


# ---- saving the setting ----

@pytest.fixture
def lists(db):
    M.VocabItem.create(vocab="Degrees", code="BTE", label="B.Tech", attrs={"level": "UG"})
    M.VocabItem.create(vocab="Departments", code="CSE", label="Computer Science")
    for code, label in (("PC", "Program Core"), ("PE", "Program Elective")):
        M.VocabItem.create(vocab="CourseTypes", code=code, label=label)


@pytest.fixture
async def sup(client, auth, lists):
    make_user("sup", role="SUP")
    await auth.login("sup")


async def save(client, value):
    res = await client.post("/acadstack/setting_save",
                            json={"key": "degree_requirements", "value": value})
    return await res.get_json()


async def test_valid_sets_are_saved(client, sup):
    value = [req("old", until_year="2022", total=160, PC=90.5),
             req("new", from_year="2023", total=150, audit=4, PC=80, PE=20),
             req("all depts", dept="ALL", from_year="2020", total=150)]
    body = await save(client, value)
    assert body["status"] == "OK"
    assert settings.get("degree_requirements") == value


@pytest.mark.parametrize("value, error", [
    ([req(degree="XYZ")], "unknown program XYZ"),
    ([req(dept="ME")], "unknown department ME"),
    ([req(OE=10)], "unknown course type OE"),
    ([req(from_year="2024", until_year="2023")], "ends before it starts"),
    ([req("a", until_year="2023"), req("b", from_year="2023")], "overlap"),
    ([req("a"), req("b", from_year="2030")], "overlap"),
], ids=["program", "department", "course type", "reversed range", "shared year",
        "open range"])
async def test_sets_that_do_not_fit_are_refused(client, sup, value, error):
    body = await save(client, value)
    assert body["status"] == "ERROR" and error in body["body"]
    assert settings.get("degree_requirements") == []


@pytest.mark.parametrize("change", [
    {"name": " "}, {"from_year": "23"}, {"until_year": 2023}, {"min_total_credits": -1},
    {"min_audit_credits": "4"}, {"categories": [{"category": "PC", "min_credits": 1}] * 2},
    {"extra": 1}, {"min_total_credits": 0.125},
    {"categories": [{"category": "PC", "min_credits": 1.005}]},
], ids=["blank name", "short year", "year as number", "negative credits",
        "credits as text", "type twice", "unknown key", "three decimals",
        "three decimals in a type"])
async def test_sets_of_the_wrong_shape_are_refused(client, sup, change):
    body = await save(client, [dict(req(), **change)])
    assert body["status"] == "ERROR"
    assert settings.get("degree_requirements") == []


async def test_a_hidden_item_a_stored_set_uses_still_saves(client, sup):
    M.VocabItem.create(vocab="Degrees", code="BTE_MC", label="B.Tech (M&C)",
                       attrs={"level": "UG"})
    stored = [req("mc", degree="BTE_MC", dept="ALL", PC=80), req("cse", total=150)]
    assert (await save(client, stored))["status"] == "OK"
    for code in ("BTE_MC", "PC"):
        M.VocabItem.update(is_deleted=True).where(M.VocabItem.code == code).execute()
    changed = [stored[0], req("cse", total=155)]
    body = await save(client, changed)
    assert body["status"] == "OK"
    assert settings.get("degree_requirements") == changed


async def test_a_new_set_may_not_use_a_hidden_item(client, sup):
    M.VocabItem.create(vocab="Degrees", code="BTE_MC", label="B.Tech (M&C)",
                       attrs={"level": "UG"}, is_deleted=True)
    body = await save(client, [req("mc", degree="BTE_MC")])
    assert body["status"] == "ERROR" and "unknown program BTE_MC" in body["body"]


async def test_sets_for_different_departments_may_share_batches(client, sup):
    M.VocabItem.create(vocab="Departments", code="EE", label="Electrical")
    body = await save(client, [req("cse"), req("ee", dept="EE"), req("all", dept="ALL")])
    assert body["status"] == "OK"


# ---- the transcript row ----

@pytest.fixture
def record(db, lists, grading_schemes):
    """A B.Tech CSE student of the 2023 batch: CS101 (A) and CS102 (failed in
    2024-I, B in the summer term 2024-S) are program core, CS201 (B) a program
    elective, each of 4 credits; HS100 is audited with NP. The results of 2024-S
    are declared on a future date."""
    _session("2024-I", "2024-01-01")
    _session("2024-S", "2024-06-01", additional=True)
    _session("2024-II", "2024-08-01")
    stu = make_user("stu", role="STU", org_id="2023CSB1001", degree="BTE",
                    year_of_entry="2023")
    make_user("aca", role="ACA")
    for code, sess, grade, category, enrol_type in (
            ("CS101", "2024-I", "A", "PC", "C"), ("CS102", "2024-I", "F", "PC", "C"),
            ("CS102", "2024-S", "B", "PC", "C"), ("CS201", "2024-II", "B", "PE", "C"),
            ("HS100", "2024-II", "NP", None, "A"), ("MI101", "2024-II", "A", None, "CM")):
        co = _offer(code, sess)
        if category:
            M.CourseCategory.create(offering=co, degree="BTE", dept="CSE",
                                    category=category, for_entry_years="2023")
        enrol(stu, co, grade=grade, enrol_type=enrol_type)
    M.AcademicCalendar.create(acad_session="2024-S", event_code="RESULT_DECLARATION",
                              event_value="2999-01-01")
    return stu


@pytest.fixture
def html_of(monkeypatch):
    """The HTML the PDF routes would turn into a PDF, with whitespace collapsed."""
    import api_grades
    pages = []
    monkeypatch.setattr(api_grades, "_html_to_pdf",
                        lambda html, *a, **k: pages.append(" ".join(html.split())) or b"%PDF")
    return pages


def _earned(*cells):
    """The earned / required cells of the transcript's requirements row."""
    return "".join(f'<td class="earned">{c}</td>' for c in cells)


async def transcript(client, auth, login, enrol_type="C"):
    await auth.login(login)
    res = await client.get(f"/acadstack/download_transcript/2023CSB1001/{enrol_type}")
    assert (await res.get_data()).startswith(b"%PDF")


async def test_transcript_shows_the_requirements_met(client, auth, record, html_of):
    settings.save("degree_requirements", [req(total=12, audit=4, PC=8, PE=4)])
    await transcript(client, auth, "aca")
    html = html_of[0]
    assert "DEGREE REQUIREMENTS : MET</td>" in html
    assert ("<td>PROGRAM CORE</td><td>PROGRAM ELECTIVE</td> <td>AUDIT</td><td>TOTAL</td>"
            in html)
    assert _earned("8 / 8", "4 / 4", "4 / 4", "12 / 12") in html


async def test_transcript_shows_the_requirements_not_met(client, auth, record, html_of):
    settings.save("degree_requirements", [req(total=160, audit=4, PC=90, PE=4)])
    await transcript(client, auth, "aca")
    html = html_of[0]
    assert "DEGREE REQUIREMENTS : NOT MET</td>" in html
    assert _earned("8 / 90", "4 / 4", "4 / 4", "12 / 160") in html


async def test_student_transcript_counts_only_declared_results(client, auth, record, html_of):
    settings.save("degree_requirements", [req(total=12, audit=4, PC=8, PE=4)])
    await transcript(client, auth, "stu")
    html = html_of[0]
    # CS102's pass in 2024-S is not declared yet, so it does not count.
    assert "DEGREE REQUIREMENTS : NOT MET</td>" in html
    assert _earned("4 / 8", "4 / 4", "4 / 4", "8 / 12") in html


async def test_transcript_says_when_no_set_applies(client, auth, record, html_of):
    settings.save("degree_requirements", [req(from_year="2024", total=12)])
    await transcript(client, auth, "aca")
    assert ("DEGREE REQUIREMENTS : not defined for B.TECH / COMPUTER SCIENCE / batch 2023"
            in html_of[0])


@pytest.mark.parametrize("value", [[], [req(degree="MTE", total=12)]],
                         ids=["no sets", "sets of another program only"])
async def test_transcript_has_no_requirements_row_without_a_set_for_the_program(
        client, auth, record, html_of, value):
    settings.save("degree_requirements", value)
    await transcript(client, auth, "aca")
    assert "CS101" in html_of[0] and "DEGREE REQUIREMENTS" not in html_of[0]


async def test_minor_transcript_has_no_requirements_row(client, auth, record, html_of):
    settings.save("degree_requirements", [req(total=12)])
    await transcript(client, auth, "aca", enrol_type="CM")
    assert "MI101" in html_of[0] and "DEGREE REQUIREMENTS" not in html_of[0]
