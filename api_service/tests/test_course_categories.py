"""The course type an enrolment counts as: the one crediting categorization of
its offering that applies to the student (for their program and batch, their
department's rather than ALL's), the same in the student record, the enrolment
check and the category-wise credit reports; and the conflicting
categorizations an offering may not be saved with."""

import pytest

import models as M
import validation_checks as VAL
from conftest import enrol, json_of, make_offering, make_user

SESSION = "2024-I"


def categorize(co, *rows):
    for dept, category, years in rows:
        M.CourseCategory.create(offering=co, degree="BTE", dept=dept, category=category,
                                for_entry_years=years)


@pytest.fixture
def record(db, grading_schemes):
    """A B.Tech CSE student of the 2023 batch with an A in four 4-credit courses:
    CS201 is program core for CSE and an open elective for ALL departments;
    CS202 program core for the 2022 batch and a program elective for 2023;
    CS203 an HSS elective for ALL, listed as "2022, 2023"; CS204 has no
    categorization for the student."""
    make_user("aca", role="ACA")
    stu = make_user("stu", role="STU", org_id="2023CSB1001", degree="BTE", dept_name="CSE",
                    year_of_entry="2023")
    offerings = {code: make_offering(code, acad_session=SESSION, status="F")
                 for code in ("CS201", "CS202", "CS203", "CS204")}
    categorize(offerings["CS201"], ("ALL", "OC", "2023"), ("CSE", "PC", "2023"))
    categorize(offerings["CS202"], ("CSE", "PC", "2022"), ("CSE", "PE", "2023"))
    categorize(offerings["CS203"], ("ALL", "HE", "2022, 2023"))
    categorize(offerings["CS204"], ("CSE", "PC", "2024"))
    for co in offerings.values():
        enrol(stu, co, grade="A")
    return {"stu": stu, **offerings}


EXPECTED = {"PC": 4, "PE": 4, "HE": 4, "UnCat": 4}


async def test_student_record_counts_each_course_under_one_type(client, auth, record):
    await auth.login("aca")
    body = await json_of(await client.get(
        f"/acadstack/get_student_academics/{record['stu'].id}"))
    courses = body["body"]["enrollments"]["C"]["enrollments"][SESSION]["courses"]
    assert {c["code"]: c.get("cc_category") for c in courses} == \
        {"CS201": "PC", "CS202": "PE", "CS203": "HE", "CS204": None}


def _credits(cat_credits, sep):
    return {k: float(v) for k, v in (x.strip().split("=") for x in cat_credits.split(sep))}


@pytest.mark.parametrize("for_year", ["-", "2023"])
async def test_earned_credit_report_agrees_with_the_student_record(client, auth, record,
                                                                   for_year):
    await auth.login("aca")
    body = await json_of(await client.post("/acadstack/earned_credit_check", json={
        "acad_session": SESSION, "degree": "-", "dept_name": "-", "course_type": "-",
        "for_year": for_year}))
    assert body["status"] == "OK"
    [row] = body["body"]["data"]
    assert _credits(row["credits"], ",") == EXPECTED


async def test_earned_credit_report_filters_by_course_type(client, auth, record):
    await auth.login("aca")
    body = await json_of(await client.post("/acadstack/earned_credit_check", json={
        "acad_session": SESSION, "degree": "-", "dept_name": "-", "course_type": "OC",
        "for_year": "-"}))
    assert body["body"]["data"] == []


@pytest.mark.parametrize("for_year", ["-", "2023"])
async def test_category_credits_download_agrees_with_the_student_record(client, auth, record,
                                                                       for_year):
    await auth.login("aca")
    res = await client.get(f"/acadstack/download_catwise_earned_credits/{SESSION}"
                           f"/BTE/-/-/{for_year}/0/100")
    cat_credits, total = (await res.get_data(as_text=True)).splitlines()[1].split(",")[:2]
    assert _credits(cat_credits, "|") == EXPECTED
    assert float(total) == 16


def test_enrolment_check_uses_the_students_batch(record):
    other = make_user("other", role="STU", degree="BTE", dept_name="CSE", year_of_entry="2024")
    _, msg = VAL.validate_course_categorization(record["CS201"], record["stu"].id)
    assert msg == ""
    allowed, msg = VAL.validate_course_categorization(record["CS201"], other.id)
    assert allowed == [] and "not offered" in msg
    allowed, _ = VAL.validate_course_categorization(record["CS204"], other.id)
    assert allowed == ["CS204"]


# ---- saving conflicting categorizations ----

async def save(client, co, *rows):
    return await json_of(await client.post("/acadstack/co_save", json={
        "id": co.id, "acad_session": co.acad_session, "course": {"id": co.course.id},
        "txn_no": 1, "instructors": [], "course_categories": [
            {"degree": "BTE", "dept": dept, "category": category, "for_entry_years": years}
            for dept, category, years in rows]}))


@pytest.fixture
async def aca(client, auth, db):
    make_user("aca", role="ACA")
    await auth.login("aca")
    return make_offering("CS301", acad_session="2027-I")


async def test_two_types_for_the_same_department_and_year_are_refused(client, aca):
    body = await save(client, aca, ("CSE", "PC", "2023, 2024"), ("CSE", "PE", "2022,2023"))
    assert body["status"] == "ERROR"
    assert "PC and PE" in body["body"] and "entry year 2023" in body["body"]
    assert M.CourseCategory.select().count() == 0


async def test_department_and_all_rows_may_share_years(client, aca):
    body = await save(client, aca, ("CSE", "PC", "2023"), ("ALL", "OC", "2023"),
                      ("CSE", "PE", "2022"))
    assert body["status"] == "OK"
    assert M.CourseCategory.select().count() == 3
