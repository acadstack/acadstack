"""Characterization tests for enrolment approval (``change_enroll_status``)
and the enrolment save route (``coe_save``).

Tests whose name starts with a bug code (C11, ...) pin behaviour that
looks wrong; flip them when fixing it.
"""

from datetime import date, datetime, timedelta

import pytest

import models as M
import settings
from conftest import enrol, make_offering, make_user, set_event_window

SESSION = "2026-I"


@pytest.fixture
def setup(db):
    """A BTE student with a pending enrolment in an offering whose coordinator
    is ``ins``; ``adv`` is the student's batch advisor."""
    ins = make_user("ins", role="FAC")
    adv = make_user("adv", role="FAC")
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2024")
    M.StudentAdvisor.create(student=stu, advisor=adv)
    co = make_offering(acad_session=SESSION, instructor=ins)
    ce = enrol(stu, co, enrol_status="IPEN")
    set_event_window(SESSION, "COURSE_REG")
    return {"ins": ins, "adv": adv, "stu": stu, "co": co, "ce": ce}


async def change_status(client, ids, status):
    res = await client.post("/acadstack/change_enroll_status",
                            json={"ids": ids, "status": status})
    return await res.get_json()


def status_of(ce):
    return M.CourseEnrollment.get_by_id(ce.id).enrol_status


def set_status(ce, status):
    M.CourseEnrollment.update(enrol_status=status).where(
        M.CourseEnrollment.id == ce.id).execute()


# ---- change_enroll_status ----

@pytest.mark.parametrize("role,action,expected", [
    ("ACA", "approve", "ENRO"), ("ACA", "reject", "ASREJ"),
    ("DEA", "approve", "ENRO"), ("DEA", "reject", "ASREJ"),
])
async def test_academic_section_decides_directly(client, auth, setup, role, action, expected):
    make_user("boss", role=role)
    await auth.login("boss")
    assert (await change_status(client, [setup["ce"].id], action))["status"] == "OK"
    assert status_of(setup["ce"]) == expected


async def test_instructor_approval_moves_to_advisor(client, auth, setup):
    await auth.login("ins")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "OK"
    assert status_of(setup["ce"]) == "APEN"


async def test_instructor_rejection(client, auth, setup):
    await auth.login("ins")
    await change_status(client, [setup["ce"].id], "reject")
    assert status_of(setup["ce"]) == "IREJ"


async def test_any_action_other_than_approve_rejects(client, auth, setup):
    await auth.login("ins")
    await change_status(client, [setup["ce"].id], "whatever")
    assert status_of(setup["ce"]) == "IREJ"


async def test_advisor_approval_after_instructor(client, auth, setup):
    set_status(setup["ce"], "APEN")
    await auth.login("adv")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "OK"
    assert status_of(setup["ce"]) == "ENRO"


async def test_approval_dates_the_enrolment(client, auth, setup):
    # A request made days ago is enrolled from the day it is approved
    M.CourseEnrollment.update(ins_ts=datetime.now() - timedelta(days=9)).where(
        M.CourseEnrollment.id == setup["ce"].id).execute()
    assert M.CourseEnrollment.get_by_id(setup["ce"].id).enrolled_on is None
    await auth.login("ins")
    await change_status(client, [setup["ce"].id], "approve")
    assert M.CourseEnrollment.get_by_id(setup["ce"].id).enrolled_on is None
    await auth.login("adv")
    await change_status(client, [setup["ce"].id], "approve")
    assert M.CourseEnrollment.get_by_id(setup["ce"].id).enrolled_on == date.today()


async def test_enrolling_again_after_a_drop_dates_it_anew(client, auth, setup):
    # Re-enrolling reuses the dropped row; the new enrolment's day counts
    M.CourseEnrollment.update(enrol_status="DROP",
                              enrolled_on=date.today() - timedelta(days=20)).where(
        M.CourseEnrollment.id == setup["ce"].id).execute()
    make_user("aca", role="ACA")
    await auth.login("aca")
    ce = M.CourseEnrollment.get_by_id(setup["ce"].id)
    body = await coe_save(client, {"id": ce.id, "enrol_status": "ENRO", "txn_no": ce.txn_no})
    assert body["status"] == "OK", body
    ce = M.CourseEnrollment.get_by_id(ce.id)
    assert (ce.enrol_status, ce.enrolled_on) == ("ENRO", date.today())
    # Saving it again leaves the day alone
    M.CourseEnrollment.update(enrolled_on=date.today() - timedelta(days=1)).where(
        M.CourseEnrollment.id == ce.id).execute()
    body = await coe_save(client, {"id": ce.id, "enrol_status": "ENRO", "remarks": "ok",
                                   "txn_no": ce.txn_no})
    assert body["status"] == "OK", body
    assert M.CourseEnrollment.get_by_id(ce.id).enrolled_on == date.today() - timedelta(days=1)


async def test_advisor_rejection(client, auth, setup):
    set_status(setup["ce"], "APEN")
    await auth.login("adv")
    await change_status(client, [setup["ce"].id], "reject")
    assert status_of(setup["ce"]) == "AREJ"


async def test_c11_advisor_can_approve_ipen_straight_to_enro(client, auth, setup):
    await auth.login("adv")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "OK"
    assert status_of(setup["ce"]) == "ENRO"


async def test_advisor_from_another_department_sees_and_approves(client, auth, setup):
    M.Person.update(dept_name="MEC").where(M.Person.id == setup["adv"].person_id).execute()
    set_status(setup["ce"], "APEN")
    await auth.login("adv")
    # A faculty advisor's requests are in the advisor tab of Action Pending
    body = await (await client.get("/acadstack/get_instructor_courses_enrol")).get_json()
    assert [r["id"] for r in body["body"]["advisor_enrol"]] == [setup["ce"].id]
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "OK"
    assert status_of(setup["ce"]) == "ENRO"


async def test_instructor_who_is_also_advisor_approves_in_two_steps(client, auth, setup):
    M.StudentAdvisor.update(advisor=setup["ins"]).execute()
    await auth.login("ins")
    await change_status(client, [setup["ce"].id], "approve")
    assert status_of(setup["ce"]) == "APEN"
    await change_status(client, [setup["ce"].id], "approve")
    assert status_of(setup["ce"]) == "ENRO"


async def test_instructor_who_is_also_advisor_rejects_as_advisor(client, auth, setup):
    M.StudentAdvisor.update(advisor=setup["ins"]).execute()
    await auth.login("ins")
    await change_status(client, [setup["ce"].id], "reject")
    assert status_of(setup["ce"]) == "AREJ"


async def test_hod_of_any_department_can_decide_advisor_pending(client, auth, setup):
    set_status(setup["ce"], "APEN")
    make_user("hod", role="HOD", dept_name="MEC")
    await auth.login("hod")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "OK"
    assert status_of(setup["ce"]) == "ENRO"


async def test_hod_cannot_decide_instructor_pending(client, auth, setup):
    make_user("hod", role="HOD")
    await auth.login("hod")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


async def test_unrelated_faculty_cannot_decide(client, auth, setup):
    make_user("fac", role="FAC")
    await auth.login("fac")
    body = await change_status(client, [setup["ce"].id], "approve")
    assert body["status"] == "ERROR"
    assert "cannot approve or reject" in body["body"]
    assert status_of(setup["ce"]) == "IPEN"


async def test_c11_non_coordinator_instructor_cannot_approve(client, auth, setup):
    co_ins = make_user("coins", role="FAC")
    M.CourseInstructor.create(offering=setup["co"], instructor=co_ins, is_coordinator=False)
    await auth.login("coins")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


async def test_student_cannot_change_status(client, auth, setup):
    await auth.login("stu")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


async def test_faculty_cannot_decide_outside_add_drop_window(client, auth, setup):
    M.AcademicCalendar.delete().execute()
    set_event_window(SESSION, "COURSE_REG", open_=False)
    await auth.login("ins")
    body = await change_status(client, [setup["ce"].id], "approve")
    assert body["status"] == "ERROR"
    assert "add/drop not open" in body["body"]
    assert status_of(setup["ce"]) == "IPEN"


async def test_academic_section_decides_outside_add_drop_window(client, auth, setup):
    M.AcademicCalendar.delete().execute()
    make_user("aca", role="ACA")
    await auth.login("aca")
    await change_status(client, [setup["ce"].id], "approve")
    assert status_of(setup["ce"]) == "ENRO"


async def test_faculty_cannot_decide_on_finished_offering(client, auth, setup):
    M.CourseOffering.update(status="F").execute()
    await auth.login("ins")
    assert (await change_status(client, [setup["ce"].id], "approve"))["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


async def test_batch_is_all_or_nothing(client, auth, setup):
    other_co = make_offering("CS999", acad_session=SESSION)
    other_ce = enrol(setup["stu"], other_co, enrol_status="IPEN")
    await auth.login("ins")
    body = await change_status(client, [setup["ce"].id, other_ce.id], "approve")
    assert body["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


async def test_empty_selection(client, auth, setup):
    await auth.login("ins")
    assert (await change_status(client, [], "approve"))["status"] == "ERROR"


# ---- coe_save ----

async def coe_save(client, payload):
    return await (await client.post("/acadstack/coe_save", json=payload)).get_json()


async def test_student_cannot_insert_enrolment(client, auth, setup):
    co = make_offering("CS200", acad_session=SESSION)
    await auth.login("stu")
    body = await coe_save(client, {"course_offering": co.id, "student": setup["stu"].id,
                                   "enrol_type": "C", "enrol_status": "ENRO", "grade": "A"})
    assert body["status"] == "ERROR"
    assert not M.CourseEnrollment.select().where(
        M.CourseEnrollment.course_offering == co.id).exists()


async def test_student_cannot_approve_own_enrolment(client, auth, setup):
    await auth.login("stu")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "ENRO", "grade": "A"})
    assert body["status"] == "ERROR"
    ce = M.CourseEnrollment.get_by_id(setup["ce"].id)
    assert (ce.enrol_status, ce.grade) == ("IPEN", "NA")


async def test_student_can_drop_own_enrolment_but_not_set_grade(client, auth, setup):
    await auth.login("stu")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "DROP",
                                   "grade": "A", "student": 999})
    assert body["status"] == "OK"
    ce = M.CourseEnrollment.get_by_id(setup["ce"].id)
    assert (ce.enrol_status, ce.grade, ce.student_id) == ("DROP", "NA", setup["stu"].id)


async def test_academic_section_can_insert_enrolment(client, auth, setup):
    co = make_offering("CS200", acad_session=SESSION)
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"course_offering": co.id, "student": setup["stu"].id,
                                   "enrol_type": "C", "enrol_status": "ENRO"})
    assert body["status"] == "OK"
    ce = M.CourseEnrollment.get(M.CourseEnrollment.course_offering == co.id)
    assert (ce.student_id, ce.enrol_status, ce.enrolled_on) == (
        setup["stu"].id, "ENRO", date.today())


async def test_student_cannot_update_others_enrolment(client, auth, setup):
    make_user("stu2", role="STU")
    await auth.login("stu2")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "DROP"})
    assert body["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


@pytest.mark.parametrize("enrol_type", ["CM", "ZZ"])
async def test_staff_cannot_give_an_enrolment_a_type_not_offered(client, auth, setup, enrol_type):
    settings.save("hidden_enrol_types", ["CM"])
    make_user("aca", role="ACA")
    await auth.login("aca")
    old_type = M.CourseEnrollment.get_by_id(setup["ce"].id).enrol_type
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_type": enrol_type,
                                   "enrol_status": "IPEN"})
    assert body["status"] == "ERROR" and "not offered" in body["body"]
    assert M.CourseEnrollment.get_by_id(setup["ce"].id).enrol_type == old_type
    co = make_offering("CS200", acad_session=SESSION)
    body = await coe_save(client, {"course_offering": co.id, "student": setup["stu"].id,
                                   "enrol_type": enrol_type, "enrol_status": "ENRO"})
    assert body["status"] == "ERROR" and "not offered" in body["body"]
    assert not M.CourseEnrollment.select().where(
        M.CourseEnrollment.course_offering == co.id).exists()


async def test_enrolment_keeps_a_type_hidden_after_it_was_made(client, auth, setup):
    ce = setup["ce"]
    M.CourseEnrollment.update(enrol_type="CM").where(M.CourseEnrollment.id == ce.id).execute()
    settings.save("hidden_enrol_types", ["CM"])
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"id": ce.id, "enrol_type": "CM", "enrol_status": "ENRO"})
    assert body["status"] == "OK", body
    assert status_of(ce) == "ENRO"


async def test_update_rejects_unknown_status(client, auth, setup):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "BOGUS"})
    assert body["status"] == "ERROR"
    assert "Unknown enrolment status" in body["body"]


async def test_update_without_status_fails_generically(client, auth, setup):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"id": setup["ce"].id, "grade": "B"})
    assert body == {"status": "ERROR", "body": "Error when saving course enrollment details."}
    assert M.CourseEnrollment.get_by_id(setup["ce"].id).grade == "NA"


async def test_unrelated_faculty_cannot_update(client, auth, setup):
    make_user("fac", role="FAC")
    await auth.login("fac")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "ENRO"})
    assert body["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


async def test_coordinator_can_update(client, auth, setup):
    await auth.login("ins")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "ENRO",
                                   "remarks": "ok"})
    assert body["status"] == "OK"
    ce = M.CourseEnrollment.get_by_id(setup["ce"].id)
    assert (ce.enrol_status, ce.remarks, ce.txn_no) == ("ENRO", "ok", 2)


async def test_stale_txn_no_is_rejected(client, auth, setup):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "ENRO",
                                   "txn_no": 7})
    assert body["status"] == "ERROR"
    assert status_of(setup["ce"]) == "IPEN"


def grade_of(ce):
    return M.CourseEnrollment.get_by_id(ce.id).grade


@pytest.mark.parametrize("enrol_type,grade,ok", [
    ("C", "A", True), ("C", "ZZ", False), ("A", "W", True), ("A", "A", False),
])
async def test_grade_must_suit_the_enrolment(client, auth, setup, enrol_type, grade, ok):
    M.CourseEnrollment.update(enrol_type=enrol_type).where(
        M.CourseEnrollment.id == setup["ce"].id).execute()
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "ENRO",
                                   "grade": grade})
    assert body["status"] == ("OK" if ok else "ERROR")
    assert grade_of(setup["ce"]) == (grade if ok else "NA")


async def test_changing_to_audit_keeps_the_grade_valid(client, auth, setup):
    M.CourseEnrollment.update(grade="A").where(
        M.CourseEnrollment.id == setup["ce"].id).execute()
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"id": setup["ce"].id, "enrol_status": "ENRO",
                                   "enrol_type": "A"})
    assert body["status"] == "ERROR"
    assert "Grade A is not allowed for an audit enrolment" in body["body"]
    assert M.CourseEnrollment.get_by_id(setup["ce"].id).enrol_type == "C"


async def test_inserted_enrolment_grade_is_checked(client, auth, setup):
    co = make_offering("CS200", acad_session=SESSION)
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await coe_save(client, {"course_offering": co.id, "student": setup["stu"].id,
                                   "enrol_type": "A", "enrol_status": "ENRO", "grade": "A"})
    assert body["status"] == "ERROR"
    assert not M.CourseEnrollment.select().where(
        M.CourseEnrollment.course_offering == co.id).exists()


# ---- drop_withdraw_course ----

@pytest.mark.parametrize("who, role, dept, allowed", [
    ("stu", None, None, True), ("ins", None, None, True),
    ("other", "HOD", "CSE", True), ("other", "HOD", "EE", False),
    ("adv", None, None, False), ("other", "FAC", "CSE", False),
    ("other", "GUE", "CSE", False), ("other", "PLA", "CSE", False),
    ("other", "RES", "CSE", False), ("other", "SUP", "CSE", False),
    ("other", "STU", "CSE", False),
])
async def test_only_those_who_may_edit_an_enrolment_can_drop_it(
        client, auth, setup, who, role, dept, allowed):
    M.CourseOffering.update(dept_name="CSE").execute()
    set_status(setup["ce"], "ENRO")
    if role:
        make_user(who, role=role, dept_name=dept)
    await auth.login(who)
    res = await client.post(f"/acadstack/drop_withdraw_course/{setup['ce'].id}/DROP")
    assert (await res.get_json())["status"] == ("OK" if allowed else "ERROR")
    assert status_of(setup["ce"]) == ("DROP" if allowed else "ENRO")


# ---- enroll_in_courses ----

import api_course_enrolment as apiCE


@pytest.fixture
def no_fees_check(db):
    settings.save("fees_check_enabled", False)


def enrollable(code, slot, day=0, start=9, end=11, acad_session=SESSION):
    """An offering the setup student may enrol in, in a slot with one timing."""
    co = make_offering(code, acad_session=acad_session, slot=slot)
    M.CourseCategory.create(offering=co, degree="BTE", dept="CSE", category="PC",
                            for_entry_years="2024")
    M.CourseSlotTiming.create(slot=slot, week_day=day, start_time=start, end_time=end)
    return co


async def enroll(client, stu, cos, enrol_type="C"):
    res = await client.post("/acadstack/enroll_in_courses",
                            json={"user_id": stu.id, "co_ids": [co.id for co in cos],
                                  "enrol_type": enrol_type})
    return await res.get_json()


def enrolments_in(*cos):
    return M.CourseEnrollment.select().where(
        M.CourseEnrollment.course_offering.in_([co.id for co in cos])).count()


async def test_student_requests_an_enrolment(client, auth, setup, no_fees_check):
    co = enrollable("CS301", "A")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co])
    assert body["status"] == "OK"
    assert "Requested enrolment in CS301." in body["body"]
    ce = M.CourseEnrollment.get(M.CourseEnrollment.course_offering == co.id)
    assert (ce.enrol_status, ce.enrol_type) == ("IPEN", "C")


@pytest.mark.parametrize("enrol_type", ["CM", "ZZ"])
async def test_hidden_or_unknown_enrolment_type_is_refused(client, auth, setup, no_fees_check, enrol_type):
    settings.save("hidden_enrol_types", ["CM"])
    co = enrollable("CS301", "A")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co], enrol_type)
    assert body["status"] == "ERROR" and "not offered" in body["body"]
    assert enrolments_in(co) == 0
    assert (await enroll(client, setup["stu"], [co], "CC"))["status"] == "OK"


async def test_malformed_enrolment_type_is_refused_as_not_offered(client, auth, setup, no_fees_check):
    co = enrollable("CS301", "A")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co], ["CC"])
    assert body["status"] == "ERROR" and "not offered" in body["body"]


async def test_c5_slot_clash_rolls_back_the_whole_request(client, auth, setup, no_fees_check):
    co1 = enrollable("CS301", "A", start=9, end=11)
    co2 = enrollable("CS302", "B", start=10, end=12)
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co1, co2])
    assert body["status"] == "ERROR"
    assert isinstance(body["body"], str) and "clashes with" in body["body"]
    assert enrolments_in(co1, co2) == 0


def not_offered(code, slot, day=0):
    """An offering whose categorization does not include the setup student."""
    co = make_offering(code, acad_session=SESSION, slot=slot)
    M.CourseCategory.create(offering=co, degree="MTE", dept="CSE", category="PC",
                            for_entry_years="2024")
    M.CourseSlotTiming.create(slot=slot, week_day=day, start_time=9, end_time=11)
    return co


async def test_request_for_a_course_not_offered_to_the_student_is_an_error(client, auth, setup, no_fees_check):
    co = not_offered("CS303", "A")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co])
    assert body["status"] == "ERROR"
    assert "CS303 is not offered" in body["body"] and "No enrolment request was made" in body["body"]
    assert enrolments_in(co) == 0


async def test_request_names_the_courses_requested_and_those_skipped(client, auth, setup, no_fees_check):
    ok = enrollable("CS301", "A")
    other = not_offered("CS303", "B", day=2)
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [ok, other])
    assert body["status"] == "OK"
    assert "Requested enrolment in CS301." in body["body"]
    assert "Not requested: Course CS303 is not offered" in body["body"]


def failed_and_reoffered(stu, entry_years):
    """CS301 failed by the student in an earlier session, and a new offering of
    it in SESSION categorized for the given entry years."""
    old = make_offering("CS301", acad_session="2025-II", status="F", slot="A")
    enrol(stu, old, grade="F")
    new = M.CourseOffering.create(course=old.course, acad_session=SESSION, status="E",
                                  slot="A")
    M.CourseCategory.create(offering=new, degree="BTE", dept="CSE", category="PC",
                            for_entry_years=entry_years)
    M.CourseSlotTiming.create(slot="A", week_day=0, start_time=9, end_time=11)
    return new


async def test_student_can_repeat_a_failed_course(client, auth, setup, no_fees_check):
    new = failed_and_reoffered(setup["stu"], "2024,2025")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [new])
    assert body["status"] == "OK"
    assert M.CourseEnrollment.get(M.CourseEnrollment.course_offering == new.id
                                  ).enrol_status == "IPEN"


async def test_repeater_outside_the_categorization_is_told_what_to_ask_for(
        client, auth, setup, no_fees_check):
    new = failed_and_reoffered(setup["stu"], "2025")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [new])
    assert body["status"] == "ERROR"
    assert "You took it before (in 2025-II)" in body["body"]
    assert "entry year 2024" in body["body"]
    assert enrolments_in(new) == 0


async def test_c6_audit_only_student_can_enrol(client, auth, setup, no_fees_check):
    # The setup enrolment is the student's only one; make it an audit too, so
    # the student has no credit enrolments and the credit sum is NULL.
    M.CourseEnrollment.update(enrol_type="A").execute()
    set_event_window(SESSION, "WITHDRAW")
    co = enrollable("CS301", "A")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co], enrol_type="A")
    assert body["status"] == "OK"
    assert M.CourseEnrollment.get(M.CourseEnrollment.course_offering == co.id).enrol_type == "A"


async def test_c19_student_on_trimester_session_passes_fee_check(client, auth, setup):
    tri = "2026-T1"
    set_event_window(tri, "SESSION")
    set_event_window(tri, "COURSE_REG")
    M.FeesTransaction.create(student=setup["stu"], acad_session=tri, fees_txn_amt=100,
                             fees_txn_no="T1", fees_txn_dt="2026-01-01",
                             fees_txn_bank="B", doc_file_name="f")
    co = enrollable("CS301", "A", acad_session=tri)
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co])
    assert body["status"] == "OK"
    assert enrolments_in(co) == 1


async def test_student_without_fee_record_is_blocked(client, auth, setup):
    set_event_window(SESSION, "SESSION")
    co = enrollable("CS301", "A")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co])
    assert body["status"] == "ERROR"
    assert "fees" in body["body"]


async def test_c23_approvals_are_saved_all_or_none(client, auth, setup):
    other_co = make_offering("CS999", acad_session=SESSION)
    other_ce = enrol(setup["stu"], other_co, enrol_status="IPEN")
    await auth.login("ins")
    await change_status(client, [setup["ce"].id, other_ce.id], "approve")
    assert status_of(setup["ce"]) == "IPEN"


async def test_c7_coordinator_downloads_enrolments_for_grades(client, auth, setup):
    set_status(setup["ce"], "ENRO")
    await auth.login("ins")
    res = await client.get(f"/acadstack/download_enrollments_for_grades/{setup['co'].id}")
    assert res.status_code == 200
    lines = (await res.get_data(as_text=True)).splitlines()
    assert lines[0] == "FIRST_NAME,LAST_NAME,ROLL_NO,GRADE"
    assert lines[1] == "STU,USER,STU,NA"


# ---- slot conflicts ----

from types import SimpleNamespace


def timing(day, start, end, slot="X"):
    return SimpleNamespace(week_day=day, start_time=start, end_time=end, slot=slot)


@pytest.mark.parametrize("new,existing,clash", [
    ((0, 9, 11), (0, 9, 11), True),     # identical times (same slot)
    ((0, 9, 12), (0, 10, 11), True),    # new range encloses existing
    ((0, 10, 11), (0, 9, 12), True),    # existing encloses new
    ((0, 10, 12), (0, 9, 11), True),    # partial overlap
    ((0, 9, 11), (0, 11, 12), False),   # touching
    ((0, 9, 11), (1, 9, 11), False),    # other day
])
def test_slot_conflicts(new, existing, clash):
    assert bool(apiCE.slot_conflicts([timing(*new)], [timing(*existing)])) == clash


def test_slot_conflicts_checks_every_day_of_the_new_slot():
    new = [timing(0, 9, 10), timing(2, 9, 10)]
    assert apiCE.slot_conflicts(new, [timing(2, 9, 10)]) != []


async def test_same_slot_in_same_session_clashes(client, auth, setup, no_fees_check):
    co1 = enrollable("CS301", "A")
    co2 = make_offering("CS302", acad_session=SESSION, slot="A")
    M.CourseCategory.create(offering=co2, degree="BTE", dept="CSE", category="PC",
                            for_entry_years="2024")
    enrol(setup["stu"], co1, enrol_status="ENRO")
    await auth.login("stu")
    body = await enroll(client, setup["stu"], [co2])
    assert body["status"] == "ERROR"
    assert enrolments_in(co2) == 0


async def test_same_slot_in_an_earlier_session_does_not_clash(client, auth, setup, no_fees_check):
    old = enrollable("CS301", "A", acad_session="2025-II")
    enrol(setup["stu"], old, enrol_status="ENRO")
    co = make_offering("CS302", acad_session=SESSION, slot="A")
    M.CourseCategory.create(offering=co, degree="BTE", dept="CSE", category="PC",
                            for_entry_years="2024")
    await auth.login("stu")
    assert (await enroll(client, setup["stu"], [co]))["status"] == "OK"


async def test_re_requesting_a_pending_enrolment_does_not_clash_with_itself(client, auth, setup, no_fees_check):
    co = enrollable("CS301", "A")
    enrol(setup["stu"], co, enrol_status="IPEN")
    await auth.login("stu")
    assert (await enroll(client, setup["stu"], [co]))["status"] == "OK"


async def test_passed_courses_match_whole_grades(client, auth, setup, grading_schemes):
    enrol(setup["stu"], make_offering("CS301"), grade="B")
    enrol(setup["stu"], make_offering("CS302"), grade="")
    await auth.login("stu")
    res = await client.get(f"/acadstack/get_passed_courses/{setup['stu'].id}")
    assert (await res.get_json())["body"] == {"codes": ["CS301"]}


@pytest.mark.parametrize("degree, level, grade, enrol_type, passed", [
    ("BTE", "UG", "NP", "A", False),   # an audit pass leaves the course open for credit
    ("BTE", "UG", "NP", "C", True),    # NP earns a UG student credit
    ("MTE", "PG", "NP", "C", False),   # ... but not a PG student
    ("BTE", "UG", "S", "C", True),
    ("PHD", "PHD", "S", "C", False),   # a PhD student earns no credit for S
    ("BTE", "UG", "B", "CM", True),
])
async def test_a_course_is_passed_when_a_credit_enrolment_earns_credit(
        client, auth, db, grading_schemes, degree, level, grade, enrol_type, passed):
    M.VocabItem.get_or_create(vocab="Degrees", code=degree,
                              defaults={"label": degree, "attrs": {"level": level}})
    stu = make_user("stu", role="STU", degree=degree, year_of_entry="2024")
    enrol(stu, make_offering("CS301"), enrol_type=enrol_type, grade=grade)
    enrol(stu, make_offering("CS302"), enrol_status="DROP", grade="A")
    await auth.login("stu")
    res = await client.get(f"/acadstack/get_passed_courses/{stu.id}")
    assert (await res.get_json())["body"] == {"codes": ["CS301"] if passed else []}
