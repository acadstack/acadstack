"""Roll numbers, course codes and L-T-P-S-C values are not tied to one
university's format."""

import pytest

import api_common as apiVC
import common as C
import models as M
import settings
from conftest import enrol, make_offering, make_user
from test_levels import _post, _upload_courses


def test_entry_years_are_any_comma_separated_four_digit_years():
    assert all(apiVC.entry_years_valid(y) for y in ("2024", "2024, 2025", "1999,2031"))
    assert not any(apiVC.entry_years_valid(y) for y in ("", None, "24", "A,B"))


async def test_student_lookup_takes_any_prefix(client, auth):
    make_user("aca", role="ACA")
    make_user("s1", role="STU", org_id="B-77-1", current_status="REG")
    make_user("s2", role="STU", org_id="B-78-1", current_status="REG")
    await auth.login("aca")
    res = await (await client.get("/acadstack/student_lookup/B-77")).get_json()
    assert [r["org_id"] for r in res["body"]] == ["B-77-1"]


async def test_bulk_enrol_takes_any_prefix(client, auth):
    make_user("aca", role="ACA")
    s1 = make_user("s1", role="STU", org_id="B-77-1", current_status="REG")
    make_user("s2", role="STU", org_id="B-78-1", current_status="REG")
    make_user("s3", role="STU", org_id="B-77-2", current_status="GRD")
    co = make_offering()
    await auth.login("aca")
    res = await (await client.get(f"/acadstack/co_bulkenrol/B-77/{co.id}")).get_json()
    assert res["status"] == "OK", res
    assert [e.student_id for e in M.CourseEnrollment.select()] == [s1.id]


async def test_bulk_enrol_skips_students_already_in_the_offering(client, auth):
    make_user("aca", role="ACA")
    s1 = make_user("s1", role="STU", org_id="B-77-1", current_status="REG")
    s2 = make_user("s2", role="STU", org_id="B-77-2", current_status="REG")
    co = make_offering()
    M.CourseEnrollment.create(course_offering=co, student=s1, enrol_type="C",
                              enrol_status="DROP")
    await auth.login("aca")
    res = await (await client.get(f"/acadstack/co_bulkenrol/B-77/{co.id}")).get_json()
    assert res["status"] == "OK", res
    assert "Enrolled 1 students" in res["body"] and "1 already" in res["body"], res
    rows = {e.student_id: e.enrol_status for e in M.CourseEnrollment.select()}
    assert rows == {s1.id: "DROP", s2.id: "ENRO"}


async def test_prefix_may_contain_a_slash(client, auth):
    make_user("aca", role="ACA")
    s1 = make_user("s1", role="STU", org_id="B/77/1", current_status="REG")
    make_user("s2", role="STU", org_id="B/78/1", current_status="REG")
    co = make_offering()
    await auth.login("aca")
    res = await (await client.get("/acadstack/student_lookup/B%2F77")).get_json()
    assert [r["org_id"] for r in res["body"]] == ["B/77/1"], res
    res = await (await client.get(f"/acadstack/co_bulkenrol/B%2F77/{co.id}")).get_json()
    assert res["status"] == "OK", res
    assert [e.student_id for e in M.CourseEnrollment.select()] == [s1.id]


async def test_course_csv_rejects_non_ascii_digits(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _upload_courses(client, "code,title,ltp,level\nAB1,One,٣-0-0-6-3,UG\n")
    assert body["status"] == "ERROR" and "L-T-P-S-C" in body["body"], body
    assert M.Course.select().count() == 0


async def test_course_csv_requires_the_full_ltpsc(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _upload_courses(client, "code,title,ltp,level\nAB1,One,3-0-0-6-3,UG\n"
                                         "AB2,Two,3-0-0,UG\n")
    assert body["status"] == "ERROR"
    assert "L-T-P-S-C" in body["body"] and "AB2" in body["body"], body
    assert M.Course.select().count() == 0


async def test_course_csv_keeps_the_given_ltpsc(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _upload_courses(client, "code,title,ltp,level\nAB1,One,3-0-0-5-4,UG\n")
    assert body["status"] == "OK", body
    assert M.Course.get(M.Course.code == "AB1").ltp == "3-0-0-5-4"


async def test_slot_times_must_be_hhmm(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    for start, end in [(975, 1030), (900, 2575), (-100, 1000), ("9am", 1000)]:
        res = await client.post("/acadstack/save_slot", json={
            "slot": "A", "week_day": 1, "start_time": start, "end_time": end})
        body = await res.get_json()
        assert body["status"] == "ERROR" and "HHMM" in body["body"], (start, end, body)
    assert M.CourseSlotTiming.select().count() == 0
    res = await client.post("/acadstack/save_slot", json={
        "slot": "A", "week_day": 1, "start_time": 0, "end_time": 2359})
    assert (await res.get_json())["status"] == "OK"


async def test_course_edit_stores_the_new_ltpsc(client, auth):
    aca = make_user("aca", role="ACA")
    crs = M.Course.create(code="AB1", title="T", ltp="3-0-2-7-4", status="DRA", author=aca)
    await auth.login("aca")
    body = await _post(client, "cour_save", {"id": crs.id, "ltp": "1.5-0-2-4-2.5",
                                             "txn_no": crs.txn_no})
    assert body["status"] == "OK", body
    assert M.Course.get_by_id(crs.id).ltp == "1.5-0-2-4-2.5"


async def test_course_ltp_follows_the_credit_structure_setting(client, auth):
    settings.save("credit_structure", "L-T-P-C")
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _post(client, "cour_save", {"code": "AB1", "title": "T",
                                             "ltp": "3-0-2-7-4", "level": "UG"})
    assert body["status"] == "ERROR" and "L-T-P-C" in body["body"], body
    body = await _post(client, "cour_save", {"code": "AB1", "title": "T",
                                             "ltp": "3-0-2-4", "level": "UG"})
    assert body["status"] == "OK", body
    body = await _upload_courses(client, "code,title,ltp,level\nAB2,Two,3-1-0-3.5,UG\n")
    assert body["status"] == "OK", body
    assert apiVC.static_data_dict()["CreditStructure"] == ["L", "T", "P", "C"]


def test_credit_structure_setting_needs_non_empty_labels(db):
    for bad in ("", "L--C", "L-T P", 5, None):
        with pytest.raises(ValueError):
            settings.save("credit_structure", bad)
    settings.save("credit_structure", "LEC-CR")
    assert settings.get("credit_structure") == "LEC-CR"


def test_frozen_credits_are_the_last_ltp_part(db):
    stu = make_user("s1", role="STU")
    ce = enrol(stu, make_offering(code="CS901", ltp="3-0-2-4.5", acad_session="2026-I"))
    C.db.execute_sql(C.sql_by_id("freeze_session_credits"), ["2026-I"])
    assert float(M.CourseEnrollment.get_by_id(ce.id).credits) == 4.5


@pytest.mark.parametrize("pattern,found", [
    ("3-1-0", ["AB1"]), ("3-1-0-5-3", ["AB1"]), ("3", ["AB1"]),
    ("----3", ["AB1", "AB2"]), ("-0", ["AB2", "AB3"]), ("3-1-0-5-30", []),
])
async def test_course_and_offering_search_match_credits_part_by_part(client, auth, pattern, found):
    aca = make_user("aca", role="ACA")
    for code, ltp in (("AB1", "3-1-0-5-3"), ("AB2", "2-0-2-5-3"), ("AB3", "30-0-0-0-4")):
        co = make_offering(code, ltp=ltp, instructor=aca)
        M.Course.update(author=aca).where(M.Course.id == co.course_id).execute()
    await auth.login("aca")
    body = await _post(client, "cour_find", {"ltp": pattern})
    assert sorted(r["code"] for r in body["body"]["courses"]) == found, body
    body = await _post(client, "co_find", {"ltp": pattern})
    assert sorted(r["course"]["code"] for r in body["body"]["courses"]) == found, body


@pytest.mark.parametrize("pattern,found", [
    ("----4", ["AB4", "AB5"]), ("----4.5", ["AB6"]), ("3-0-2-6-4", ["AB4"]),
    ("03", ["AB4", "AB6"]), ("x", []),
])
async def test_credits_search_compares_numbers_and_reads_credits_from_the_last_part(client, auth, pattern, found):
    aca = make_user("aca", role="ACA")
    # AB5 and AB6 were saved under an older L-T-P-C structure.
    for code, ltp in (("AB4", "3-0-2-6-4.0"), ("AB5", "2-0-2-4"), ("AB6", "3-0-2-4.5")):
        co = make_offering(code, ltp=ltp, instructor=aca)
        M.Course.update(author=aca).where(M.Course.id == co.course_id).execute()
    await auth.login("aca")
    body = await _post(client, "cour_find", {"ltp": pattern})
    assert sorted(r["code"] for r in body["body"]["courses"]) == found, body
    body = await _post(client, "co_find", {"ltp": pattern})
    assert sorted(r["course"]["code"] for r in body["body"]["courses"]) == found, body
