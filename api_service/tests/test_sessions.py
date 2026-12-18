"""Academic sessions: created on Academic Events, valid when they exist, and
ordered and chosen as current by their dates, whatever they are named."""

from datetime import date, timedelta

import pytest

import api_common as apiVC
import common as C
import validation_checks as VAL
import models as M
import transcript as TR
from conftest import enrol, make_offering, make_user, set_event_window


def _days(n):
    return (date.today() + timedelta(days=n)).isoformat()


async def _save_session(client, session, start, end, **extra):
    res = await client.post("/acadstack/dates_save", json={
        "session": session, "eventDates": {"SESSION_S": start, "SESSION_E": end}, **extra})
    return await res.get_json()


async def test_fall_2027_is_created_validated_and_current(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    assert not apiVC.academic_session_valid("Fall 2027")

    assert (await _save_session(client, "Fall 2027", _days(-30), _days(60)))["status"] == "OK"
    assert (await _save_session(client, "Spring 28", _days(90), _days(200)))["status"] == "OK"
    # An additional term that started earlier and overlaps Fall 2027.
    assert (await _save_session(client, "Summer 27", _days(-40), _days(10),
                                kind="ADDITIONAL"))["status"] == "OK"

    assert apiVC.academic_session_valid("Fall 2027")
    assert M.AcademicSession.get(M.AcademicSession.code == "Summer 27").kind == "ADDITIONAL"
    assert apiVC.current_acad_session() == "Fall 2027"
    assert set(apiVC.current_acad_session_list(sem_only=False)) == {"Fall 2027", "Summer 27"}

    sd = (await (await client.get("/acadstack/get_static_data")).get_json())["body"]
    assert [s["id"] for s in sd["AcademicSessions"]] == ["Fall 2027", "Spring 28"]


async def test_upcoming_sessions_include_additional_ones(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Fall 2027", _days(-30), _days(60))
    await _save_session(client, "Spring 28", _days(150), _days(250))
    await _save_session(client, "Winter 27", _days(70), _days(100), kind="ADDITIONAL")
    await _save_session(client, "Fall 2028", _days(300), _days(400))

    sessions = apiVC.static_data_dict()["AcademicSessions"]
    assert [s["id"] for s in sessions] == ["Fall 2027", "Winter 27", "Spring 28"]
    assert "(additional term)" in sessions[1]["value"]
    assert "(" not in sessions[2]["value"]


async def test_a_session_is_regular_unless_given_another_kind(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Fall 2027", _days(-30), _days(60))
    await _save_session(client, "Re-exam 27", _days(-5), _days(5), kind="SUPPLEMENTARY")
    kinds = {a.code: a.kind for a in M.AcademicSession.select()}
    assert kinds == {"Fall 2027": "REG", "Re-exam 27": "SUPPLEMENTARY"}
    # Like an additional term, a supplementary exam is never the current session
    assert apiVC.current_acad_session() == "Fall 2027"
    assert apiVC.current_acad_session_list(sem_only=False) == ["Fall 2027", "Re-exam 27"]


@pytest.mark.parametrize("kind", ["SUMMER", "", None, True, ["REG"]])
async def test_an_unknown_session_kind_is_refused(client, auth, kind):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _save_session(client, "Fall 2027", _days(-30), _days(60), kind=kind)
    assert body["status"] == "ERROR"
    assert M.AcademicSession.select().count() == 0


async def test_session_names_are_checked_for_length_and_characters(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    for name in ("", "   ", "x" * 31, "2027/28", "Fall?", "Sem#1", "50%", "a\\b", "-",
                 "Fall\t2027"):
        body = await _save_session(client, name, _days(0), _days(1))
        assert body["status"] == "ERROR", name
    assert M.AcademicSession.select().count() == 0
    assert M.AcademicCalendar.select().count() == 0


async def test_session_can_have_a_long_name_in_its_own_style(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    name = "Monsoon 2027-28 (Sem. I)"
    assert (await _save_session(client, name, _days(-1), _days(60)))["status"] == "OK"
    assert apiVC.academic_session_valid(name)
    make_offering(acad_session=name)
    assert apiVC.current_acad_session() == name


async def test_resaving_dates_keeps_the_kind(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Summer 27", _days(0), _days(30), kind="ADDITIONAL")
    await _save_session(client, "Summer 27", _days(1), _days(30))
    assert M.AcademicSession.get(M.AcademicSession.code == "Summer 27").kind == "ADDITIONAL"

    res = await client.post("/acadstack/dates_search", json={"session": "Summer 27"})
    assert (await res.get_json())["body"]["kind"] == "ADDITIONAL"


def test_sessions_sort_by_start_date():
    starts = {"Spring 28": "2028-01-10", "Fall 2027": "2027-08-01"}
    assert TR.sort_sessions(["X", "Spring 28", "Fall 2027"], starts) \
        == ["Fall 2027", "Spring 28", "X"]


async def test_transcript_sessions_follow_their_dates(client, auth, grading_schemes):
    for code, start in (("Fall 2027", "2027-08-01"), ("Spring 28", "2028-01-10")):
        M.AcademicSession.create(code=code)
        M.AcademicCalendar.create(acad_session=code, event_code="SESSION_S", event_value=start)
    stu = make_user("stu", role="STU", degree="BTE", year_of_entry="2027")
    enrol(stu, make_offering("CS102", acad_session="Spring 28", status="F"), grade="B")
    enrol(stu, make_offering("CS101", acad_session="Fall 2027", status="F"), grade="A")

    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_academics/{stu.id}")).get_json()
    perf = body["body"]["enrollments"]["C"]
    assert perf["acad_sessions"] == ["Fall 2027", "Spring 28"]
    assert perf["enrollments"]["Spring 28"]["cgpa"] == 9


async def test_new_session_needs_start_and_end_dates(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    res = await client.post("/acadstack/dates_save", json={
        "session": "Fall 2027", "eventDates": {"SESSION_S": _days(0)}})
    assert (await res.get_json())["status"] == "ERROR"
    res = await client.post("/acadstack/dates_save", json={
        "session": "Fall 2027", "eventDates": ["SESSION_S", "SESSION_E"]})
    assert (await res.get_json())["status"] == "ERROR"
    assert M.AcademicSession.select().count() == 0
    assert M.AcademicCalendar.select().count() == 0


async def test_changing_the_kind_updates_audit_fields(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Summer 27", _days(0), _days(30))
    txn_no = M.AcademicSession.get(M.AcademicSession.code == "Summer 27").txn_no
    await _save_session(client, "Summer 27", _days(0), _days(30), kind="ADDITIONAL")
    acs = M.AcademicSession.get(M.AcademicSession.code == "Summer 27")
    assert acs.kind == "ADDITIONAL" and acs.txn_no == txn_no + 1


async def test_running_sessions_are_not_listed_as_upcoming(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Fall 2027", _days(-30), _days(60))
    await _save_session(client, "T2", _days(-1), _days(40), kind="ADDITIONAL")
    await _save_session(client, "Spring 28", _days(90), _days(200))
    assert [s["id"] for s in apiVC.static_data_dict()["AcademicSessions"]] \
        == ["Fall 2027", "Spring 28"]


async def test_upcoming_sessions_are_listed_during_a_break(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Fall 2027", _days(-100), _days(-5))
    await _save_session(client, "Spring 28", _days(10), _days(120))
    await _save_session(client, "Fall 2028", _days(150), _days(250))
    await _save_session(client, "Spring 29", _days(300), _days(400))
    assert [s["id"] for s in apiVC.static_data_dict()["AcademicSessions"]] \
        == ["Spring 28", "Fall 2028"]


async def test_offering_is_saved_in_a_session_named_in_mixed_case(client, auth):
    co = make_offering(acad_session="Fall 2027")
    make_user("aca", role="ACA")
    await auth.login("aca")
    res = await client.post("/acadstack/co_save", json={
        "id": co.id, "acad_session": "Fall 2027", "course": {"id": co.course.id},
        "txn_no": 1, "instructors": [], "course_categories": [
            {"degree": "BA", "dept": "ALL", "category": "CORE", "for_entry_years": "2027"}]})
    assert (await res.get_json())["status"] == "OK"
    assert M.CourseOffering.get_by_id(co.id).acad_session == "Fall 2027"


async def test_open_events_name_the_session_as_it_is_spelt(client, auth):
    set_event_window("Fall 2027", "COURSE_REG")
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await (await client.get("/acadstack/open_events")).get_json()
    assert body["body"] == ["Fall 2027:COURSE_REG"]


async def test_no_current_session_between_sessions(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Fall 2027", _days(-90), _days(-10))
    await _save_session(client, "Spring 28", _days(10), _days(90))

    assert apiVC.current_acad_session() is None
    assert not VAL.is_today_between_events("COURSE_REG_S", "COURSE_REG_E")
    with pytest.raises(C.AcadStackException, match="not configured"):
        VAL.get_event_date("COURSE_REG_S")


async def test_closed_session_dates_cannot_change(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Fall 2027", _days(-90), _days(-10))
    M.AcademicCalendar.create(acad_session="Fall 2027", event_code="SESSION_CLOSED",
                              event_value=_days(-5))

    body = await _save_session(client, "Fall 2027", _days(-60), _days(-10))
    assert body["status"] == "ERROR" and "closed" in body["body"]
    start = M.AcademicCalendar.get((M.AcademicCalendar.acad_session == "Fall 2027") &
                                   (M.AcademicCalendar.event_code == "SESSION_S"))
    assert start.event_value == _days(-90)


# ---- events a session does not hold ----

async def _dates_of(client, session):
    res = await client.post("/acadstack/dates_search", json={"session": session})
    return (await res.get_json())["body"]


async def test_not_held_events_are_saved_returned_and_kept(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _save_session(client, "Fall 2027", _days(0), _days(90),
                               not_held=["WITHDRAW", "FEEDBACK_MID"])
    assert body["status"] == "OK"
    assert (await _dates_of(client, "Fall 2027"))["not_held"] == ["FEEDBACK_MID", "WITHDRAW"]

    # Leaving not_held out keeps it; an empty list clears it.
    await _save_session(client, "Fall 2027", _days(0), _days(91))
    assert M.AcademicSession.get(M.AcademicSession.code == "Fall 2027").not_held_events \
        == ["FEEDBACK_MID", "WITHDRAW"]
    await _save_session(client, "Fall 2027", _days(0), _days(91), not_held=[])
    assert (await _dates_of(client, "Fall 2027"))["not_held"] == []


@pytest.mark.parametrize("not_held", [["SESSION"], ["SESSION_CLOSED"], ["CONVOCATION"],
                                      ["FOO"], "WITHDRAW", [1]])
async def test_only_workflow_events_can_be_not_held(client, auth, not_held):
    M.VocabItem.create(vocab="CalendarEvents", code="CONVOCATION", label="Convocation")
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await _save_session(client, "Fall 2027", _days(0), _days(90), not_held=not_held)
    assert body["status"] == "ERROR"
    assert not M.AcademicSession.select().exists()


async def test_a_not_held_event_cannot_have_dates(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    dates = {"SESSION_S": _days(0), "SESSION_E": _days(90),
             "WITHDRAW_S": _days(10), "WITHDRAW_E": _days(20), "RESULT_DECLARATION": _days(100)}
    res = await client.post("/acadstack/dates_save", json={
        "session": "Fall 2027", "eventDates": dates, "not_held": ["WITHDRAW"]})
    body = await res.get_json()
    assert body["status"] == "ERROR" and "Course withdrawal" in body["body"]
    assert not M.AcademicCalendar.select().exists()

    # Dates saved earlier count too ...
    await client.post("/acadstack/dates_save", json={"session": "Fall 2027", "eventDates": dates})
    body = await _save_session(client, "Fall 2027", _days(0), _days(90),
                               not_held=["RESULT_DECLARATION"])
    assert body["status"] == "ERROR" and "Result declaration" in body["body"]

    # ... unless the same save clears them.
    res = await client.post("/acadstack/dates_save", json={
        "session": "Fall 2027", "eventDates": {"WITHDRAW_S": "", "WITHDRAW_E": ""},
        "not_held": ["WITHDRAW"]})
    assert (await res.get_json())["status"] == "OK"
    assert not VAL.is_course_withdraw_open("Fall 2027")
    assert {r.event_code for r in M.AcademicCalendar.select()} == \
        {"SESSION_S", "SESSION_E", "RESULT_DECLARATION"}


def test_static_data_has_the_date_order_rules_and_event_groups(db):
    sd = apiVC.static_data_dict()
    assert sd["CalendarDateOrder"] == apiVC.CALENDAR_DATE_ORDER
    assert all(e.get("group") for e in sd["WorkflowEvents"])


# ---- the session list of Academic Events ----

async def test_sessions_list_has_every_session_newest_first_with_status(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Old 2026", _days(-300), _days(-200))
    await _save_session(client, "Fall 2027", _days(-30), _days(60))
    await _save_session(client, "Spring 28", _days(90), _days(200))
    await _save_session(client, "Summer 27", _days(-10), _days(20), kind="ADDITIONAL")
    await _save_session(client, "Shut 2026", _days(-500), _days(-400))
    M.AcademicCalendar.create(acad_session="Shut 2026", event_code="SESSION_CLOSED",
                              event_value=_days(-390))
    M.AcademicSession.create(code="Empty 29")

    res = await client.get("/acadstack/sessions_list")
    rows = (await res.get_json())["body"]
    assert [r["session"] for r in rows] == [
        "Spring 28", "Summer 27", "Fall 2027", "Old 2026", "Shut 2026", "Empty 29"]
    by_name = {r["session"]: r for r in rows}
    assert {n: r["status"] for n, r in by_name.items()} == {
        "Spring 28": "Upcoming", "Fall 2027": "Current", "Summer 27": "Current",
        "Old 2026": "Past", "Shut 2026": "Closed", "Empty 29": ""}
    assert by_name["Summer 27"]["kind"] == "ADDITIONAL" and by_name["Fall 2027"]["kind"] == "REG"
    assert by_name["Shut 2026"]["closed"] == _days(-390)
    assert by_name["Fall 2027"]["start"] == _days(-30) and by_name["Fall 2027"]["end"] == _days(60)


async def test_sessions_list_needs_a_login(client):
    res = await client.get("/acadstack/sessions_list")
    assert (await res.get_json())["status"] == "ERROR"


async def test_a_session_without_dates_opens_with_an_empty_form(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    M.AcademicSession.create(code="Empty 29", kind="ADDITIONAL")
    res = await client.post("/acadstack/dates_search", json={"session": "Empty 29"})
    body = await res.get_json()
    assert body["status"] == "OK"
    assert body["body"] == {"session": "Empty 29", "eventDates": {},
                            "kind": "ADDITIONAL", "not_held": []}
    res = await client.post("/acadstack/dates_search", json={"session": "Nothing"})
    assert (await res.get_json())["status"] == "ERROR"


async def test_creating_a_session_that_exists_changes_nothing(client, auth):
    make_user("aca", role="ACA")
    await auth.login("aca")
    await _save_session(client, "Summer 27", _days(0), _days(30), kind="ADDITIONAL")
    body = await _save_session(client, "Summer 27", _days(5), _days(40), kind="REG", create=True)
    assert body["status"] == "ERROR" and "already exists" in body["body"]
    assert M.AcademicSession.get(M.AcademicSession.code == "Summer 27").kind == "ADDITIONAL"
    assert M.AcademicCalendar.get(acad_session="Summer 27", event_code="SESSION_S").event_value == _days(0)
    # A session with dates but no session row exists as well
    M.AcademicCalendar.create(acad_session="Old 26", event_code="SESSION_S", event_value=_days(-400))
    body = await _save_session(client, "Old 26", _days(-400), _days(-300), create=True)
    assert body["status"] == "ERROR" and not M.AcademicSession.get_or_none(code="Old 26")
    # A new name is created as before
    assert (await _save_session(client, "Fall 2027", _days(50), _days(150), create=True))["status"] == "OK"
