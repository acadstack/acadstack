"""Degree requirements: the set (curriculum) that applies to a student, how far
their record meets it, the checks on saving the degree_requirements setting
and a student's own curriculum, and the row the transcript prints."""

import pytest

import models as M
import settings
import transcript as TR
from common import AcadStackException
from conftest import enrol, json_of, make_user
from test_auth import USERS_HEADER, bulk_add_users
from test_grade_card_transcript import SAMPLE_SCHEME, _offer, _session, row


def req(name="BTE CSE", degree="BTE", dept="CSE", from_year=None, until_year=None,
        total=0, audit=0, code=None, **categories):
    """A requirement set; its code is its name unless given."""
    return {"code": code or name, "name": name, "degree": degree, "dept": dept, "from_year": from_year,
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


def test_the_students_own_set_beats_that_of_their_batch():
    reqs = [req("old", from_year="2020", until_year="2022"), req("new", from_year="2023")]
    assert TR.resolve_requirement(reqs, "BTE", "CSE", "2021", "new")["name"] == "new"
    # Also without an entry year, as for a student admitted without one
    assert TR.resolve_requirement(reqs, "BTE", "CSE", None, "old")["name"] == "old"
    assert TR.resolve_requirement(reqs, "BTE", "CSE", "2021", None)["name"] == "old"


def test_a_missing_own_set_is_an_error_not_the_batch_set():
    with pytest.raises(AcadStackException, match="set gone not found"):
        TR.resolve_requirement([req("old")], "BTE", "CSE", "2021", "gone")


def test_no_set_for_another_program_or_without_an_entry_year():
    reqs = [req()]
    assert TR.resolve_requirement(reqs, "MTE", "CSE", "2023") is None
    assert TR.resolve_requirement(reqs, "BTE", "CSE", None) is None
    assert TR.resolve_requirement(reqs, "BTE", "CSE", "20XX") is None


# ---- how far a record meets a set ----

S1, S2 = "S1", "S2"
SCHEME = dict(SAMPLE_SCHEME, grades=SAMPLE_SCHEME["grades"] + [
    {"grade": "NP", "points": None, "category": "CREDIT_NO_GPA", "allowed_for_audit": True}])
RULES = {s: TR.grade_rules(SCHEME) for s in (S1, S2)}


def typed(code, grade, credits, category=None, **kw):
    r = row(code, grade, credits, **kw)
    if category:
        r["cc_category"] = category
    return r


def status_of(requirement, courses_of):
    rec = TR.student_record([S1, S2], courses_of, {}, {S1: SCHEME, S2: SCHEME})
    return rec, TR.requirement_status(requirement, rec["courses"], courses_of, RULES)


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
    {"code": ""}, {"code": " X"}, {"code": "X" * 31}, {"code": 1},
], ids=["blank name", "short year", "year as number", "negative credits",
        "credits as text", "type twice", "unknown key", "three decimals",
        "three decimals in a type", "blank code", "code with a space", "long code",
        "code as number"])
async def test_sets_of_the_wrong_shape_are_refused(client, sup, change):
    body = await save(client, [dict(req(), **change)])
    assert body["status"] == "ERROR"
    assert settings.get("degree_requirements") == []


async def test_a_set_without_a_code_is_refused(client, sup):
    value = req()
    del value["code"]
    assert (await save(client, [value]))["status"] == "ERROR"


async def test_two_sets_may_not_share_a_code(client, sup):
    body = await save(client, [req("a", until_year="2022", code="X"),
                               req("b", from_year="2023", code="X")])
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
    assert "DEGREE REQUIREMENTS (BTE CSE) : MET</td>" in html
    assert ("<td>PROGRAM CORE</td><td>PROGRAM ELECTIVE</td> <td>AUDIT</td><td>TOTAL</td>"
            in html)
    assert _earned("8 / 8", "4 / 4", "4 / 4", "12 / 12") in html


async def test_transcript_shows_the_requirements_not_met(client, auth, record, html_of):
    settings.save("degree_requirements", [req(total=160, audit=4, PC=90, PE=4)])
    await transcript(client, auth, "aca")
    html = html_of[0]
    assert "DEGREE REQUIREMENTS (BTE CSE) : NOT MET</td>" in html
    assert _earned("8 / 90", "4 / 4", "4 / 4", "12 / 160") in html


async def test_student_transcript_counts_only_declared_results(client, auth, record, html_of):
    settings.save("degree_requirements", [req(total=12, audit=4, PC=8, PE=4)])
    await transcript(client, auth, "stu")
    html = html_of[0]
    # CS102's pass in 2024-S is not declared yet, so it does not count.
    assert "DEGREE REQUIREMENTS (BTE CSE) : NOT MET</td>" in html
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


async def test_transcript_uses_the_students_own_set(client, auth, record, html_of):
    # The 2023 batch's set asks for far more than the record has; the student
    # is moved to the newer set, which it meets.
    settings.save("degree_requirements", [
        req("Old", until_year="2023", total=160, PC=90, code="OLD"),
        req("New", from_year="2024", total=12, audit=4, PC=8, PE=4, code="NEW")])
    M.Person.update(curriculum="NEW").where(M.Person.id == record.person_id).execute()
    await transcript(client, auth, "aca")
    html = html_of[0]
    assert "DEGREE REQUIREMENTS (NEW) : MET</td>" in html
    assert _earned("8 / 8", "4 / 4", "4 / 4", "12 / 12") in html


# ---- a student's own curriculum ----

SETS = [req("Old", until_year="2022", code="OLD"), req("New", from_year="2023", code="NEW")]


@pytest.fixture
async def aca(client, auth, lists):
    M.VocabItem.create(vocab="Departments", code="EE", label="Electrical")
    settings.save("degree_requirements", SETS)
    make_user("aca", role="ACA")
    await auth.login("aca")


def student(curriculum=None, **fields):
    return make_user("s1", role="STU", org_id="S1", degree="BTE", year_of_entry="2021",
                     curriculum=curriculum, **fields)


async def save_person(client, stu, **person):
    # Read again: each save moves the records' txn_no on.
    stu = M.User.get_by_id(stu.id)
    per = M.Person.get_by_id(stu.person_id)
    return await json_of(await client.post("/acadstack/user_save", json={
        "id": stu.id, "txn_no": stu.txn_no,
        "person": {"id": per.id, "txn_no": per.txn_no, **person}}))


def curriculum_of(stu):
    return M.Person.get_by_id(stu.person_id).curriculum


async def test_a_student_is_moved_to_another_set_and_back(client, aca):
    stu = student()
    body = await save_person(client, stu, curriculum="NEW")
    assert body["status"] == "OK", body
    assert body["body"]["person"]["curriculum"] == "NEW"
    assert curriculum_of(stu) == "NEW"
    # Blank: back to the set of the batch
    body = await save_person(client, stu, curriculum="")
    assert body["status"] == "OK", body
    assert curriculum_of(stu) is None


@pytest.mark.parametrize("person, error", [
    ({"curriculum": "GONE"}, "there is no degree requirement set GONE"),
    ({"curriculum": "MT", "degree": "BTE"}, "set MT is for MTE, ALL, not for BTE, CSE"),
    ({"curriculum": "NEW", "dept_name": "EE"}, "set NEW is for BTE, CSE, not for BTE, EE"),
], ids=["unknown set", "another program", "another department"])
async def test_a_set_that_does_not_fit_the_student_is_refused(client, aca, person, error):
    settings.save("degree_requirements", SETS + [req("MT", degree="MTE", dept="ALL")])
    stu = student()
    body = await save_person(client, stu, **person)
    assert body["status"] == "ERROR" and error in body["body"], body
    assert curriculum_of(stu) is None


async def test_a_move_to_another_department_that_unfits_the_set_is_refused(client, aca):
    stu = student(curriculum="NEW")
    body = await save_person(client, stu, dept_name="EE")
    assert body["status"] == "ERROR" and "set NEW is for BTE, CSE" in body["body"], body
    assert M.Person.get_by_id(stu.person_id).dept_name == "CSE"


async def test_upload_sets_keeps_and_checks_the_students_set(client, aca):
    held = student(curriculum="NEW")
    header = USERS_HEADER + ",curriculum"
    body = await bulk_add_users(client, f"{header}\n"
        "S1,s1,A,B,STU,CSE,BTE,2021,s1@example.com,OLD\n"
        "S2,s2,C,D,STU,CSE,BTE,2021,s2@example.com,NEW\n"
        "S3,s3,E,F,STU,CSE,BTE,2021,s3@example.com,\n"
        "S4,s4,G,H,STU,CSE,BTE,2021,s4@example.com,GONE\n")
    assert "Created 2 new users" in body["body"] and "Failed 1 records" in body["body"], body
    assert "line 5: Curriculum of S4: there is no degree requirement set GONE" in body["body"]
    assert curriculum_of(held) == "OLD"
    assert [curriculum_of(M.User.get(M.User.login_id == l)) for l in ("s2", "s3")] == ["NEW", None]
    assert not M.User.select().where(M.User.login_id == "s4").exists()


async def test_upload_without_the_column_keeps_the_set_but_checks_it(client, aca):
    held = student(curriculum="NEW")
    body = await bulk_add_users(client, f"{USERS_HEADER}\n"
                                "S1,s1,A,B,STU,CSE,BTE,2021,s1@example.com\n")
    assert "Updated 1 users" in body["body"], body
    assert curriculum_of(held) == "NEW"
    body = await bulk_add_users(client, f"{USERS_HEADER}\n"
                                "S1,s1,A,B,STU,EE,BTE,2021,s1@example.com\n")
    assert "line 2: Curriculum of S1: set NEW is for BTE, CSE" in body["body"], body
    assert M.Person.get_by_id(held.person_id).dept_name == "CSE"


@pytest.mark.parametrize("value", [
    [SETS[0]], [SETS[0], dict(SETS[1], dept="EE")], [SETS[0], dict(SETS[1], degree="MTE")]],
    ids=["dropped", "another department", "another program"])
async def test_a_set_students_are_held_to_cannot_be_dropped_or_moved(client, sup, value):
    M.VocabItem.create(vocab="Departments", code="EE", label="Electrical")
    M.VocabItem.create(vocab="Degrees", code="MTE", label="M.Tech", attrs={"level": "PG"})
    settings.save("degree_requirements", SETS)
    student(curriculum="NEW")
    body = await save(client, value)
    assert body["status"] == "ERROR", body
    assert "1 student(s) of BTE, CSE are held to set NEW" in body["body"]
    assert settings.get("degree_requirements") == SETS


@pytest.mark.parametrize("held", [{"role": "FAC"}, {"is_deleted": True}],
                         ids=["not a student", "deleted"])
async def test_a_set_only_others_are_held_to_can_be_dropped(client, sup, held):
    # Their Curriculum field is out of reach, so they cannot hold the set
    settings.save("degree_requirements", SETS)
    stu = student(curriculum="NEW")
    M.User.update(**held).where(M.User.id == stu.id).execute()
    assert (await save(client, [SETS[0]]))["status"] == "OK"


async def test_deleting_a_student_clears_their_set(client, sup):
    settings.save("degree_requirements", SETS)
    stu, other = student(curriculum="NEW"), make_user("s2", org_id="S2", curriculum="NEW")
    body = await json_of(await client.post("/acadstack/user_delete", json={"ids": [stu.id]}))
    assert body["status"] == "OK", body
    assert (curriculum_of(stu), curriculum_of(other)) == (None, "NEW")


async def test_a_role_change_away_from_student_clears_the_set(client, aca):
    stu = student(curriculum="NEW")
    body = await save_person(client, stu, curriculum="NEW", degree=None)
    assert body["status"] == "ERROR", body  # still a student: the set must fit
    stu = M.User.get_by_id(stu.id)
    per = M.Person.get_by_id(stu.person_id)
    body = await json_of(await client.post("/acadstack/user_save", json={
        "id": stu.id, "txn_no": stu.txn_no, "role": "FAC",
        "person": {"id": per.id, "txn_no": per.txn_no, "curriculum": "NEW", "degree": None}}))
    assert body["status"] == "OK", body
    assert curriculum_of(stu) is None


async def test_a_role_change_without_the_person_record_clears_the_set(client, aca):
    stu = student(curriculum="NEW")
    body = await json_of(await client.post("/acadstack/user_save", json={
        "id": stu.id, "txn_no": stu.txn_no, "role": "FAC"}))
    assert body["status"] == "OK", body
    assert curriculum_of(stu) is None


async def test_upload_holds_no_one_but_students_to_a_set(client, aca):
    held = student(curriculum="NEW")
    body = await bulk_add_users(client, f"{USERS_HEADER},curriculum\n"
                                "S1,s1,A,B,FAC,CSE,,,s1@example.com,NEW\n")
    assert "Updated 1 users" in body["body"] and "Failed 0 records" in body["body"], body
    assert curriculum_of(held) is None


async def test_a_set_students_are_held_to_can_be_renamed_and_changed(client, sup):
    settings.save("degree_requirements", SETS)
    student(curriculum="NEW")
    value = [SETS[0], dict(SETS[1], name="New 2023", dept="ALL", min_total_credits=150)]
    assert (await save(client, value))["status"] == "OK"
    assert settings.get("degree_requirements") == value


async def test_the_academic_section_lists_the_sets_to_choose_from(client, aca):
    body = await json_of(await client.get("/acadstack/curricula"))
    assert body["status"] == "OK", body
    assert [(c["code"], c["name"], c["degree"], c["dept"]) for c in body["body"]] == \
        [("OLD", "Old", "BTE", "CSE"), ("NEW", "New", "BTE", "CSE")]


async def test_a_student_cannot_list_the_sets(client, auth, lists):
    student()
    await auth.login("s1")
    body = await json_of(await client.get("/acadstack/curricula"))
    assert body["status"] == "ERROR"
